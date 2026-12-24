from __future__ import annotations

import json
import re
import unicodedata
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from ..config import BoothConfig
from ..models import Candidate, PopularityEvidence, PriceType, Scenario
from .base import SourceError
from .itch import USER_AGENT


def identify_booth_system(evidence: str) -> str | None:
    evidence = unicodedata.normalize("NFKC", evidence)
    patterns = {
        "CoC": r"(?<![a-z])CoC(?![a-z])|クトゥルフ神話\s*TRPG",
        "D&D": r"D&D|Dungeons\s*(?:&|and)\s*Dragons|ダンジョンズ&ドラゴンズ",
        "DX3": r"(?<![a-z0-9])DX3(?:rd)?(?![a-z0-9])|ダブルクロス",
        "Cyberpunk": r"(?:Cyberpunk|サイバーパンク)\s*(?:RED|2020)",
        "NC": r"ネクロニカ",
        "Warhammer 40K": r"(?:Warhammer|ウォーハンマー)\s*(?:40K|40,?000)",
    }
    matches = [system for system, pattern in patterns.items() if re.search(pattern, evidence, re.IGNORECASE)]
    return matches[0] if len(matches) == 1 else None


class BoothSource:
    """Public product pages only; never downloads scenario files or calls X APIs."""

    name = "booth"

    def __init__(self, config: BoothConfig, client: httpx.Client | None = None):
        self.config = config
        self.client = client or httpx.Client(
            timeout=config.timeout_seconds, follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        )

    def discover(self, limit: int) -> list[Candidate]:
        candidates = []
        seen = set()
        errors = []
        for url in self.config.search_urls:
            if urlparse(url).hostname != "booth.pm" or not urlparse(url).path.startswith("/ja/search/"):
                raise SourceError("BOOTH 僅接受公開搜尋頁 URL")
            try:
                response = self.client.get(url)
                response.raise_for_status()
            except httpx.HTTPError as exc:
                errors.append(f"BOOTH 搜尋無法讀取：{type(exc).__name__}")
                continue
            cards = BeautifulSoup(response.text, "html.parser").select("li.item-card[data-product-id]")
            now = datetime.now(UTC)
            for rank, card in enumerate(cards, 1):
                item_id = card.get("data-product-id", "")
                title = card.get("data-product-name", "")
                if not str(item_id).isdigit() or not title or item_id in seen:
                    continue
                seen.add(item_id)
                candidates.append(Candidate(
                    source=self.name, source_id=item_id,
                    canonical_url=f"https://booth.pm/ja/items/{item_id}",
                    title_original=title,
                    popularity_evidence=PopularityEvidence(
                        ranking="BOOTH 公開搜尋順序（不是 X 人氣）", rank=rank,
                        total=len(cards), list_url=url, fetched_at=now, confidence="low",
                    ),
                ))
                if len(candidates) >= limit:
                    return candidates
        if not candidates and errors:
            raise SourceError("；".join(errors))
        return candidates

    def enrich(self, candidate: Candidate) -> Scenario | None:
        try:
            response = self.client.get(str(candidate.canonical_url))
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise SourceError("BOOTH 作品頁無法讀取") from exc
        soup = BeautifulSoup(response.text, "html.parser")
        product = None
        for script in soup.select('script[type="application/ld+json"]'):
            try:
                data = json.loads(script.get_text())
            except (ValueError, TypeError):
                continue
            if isinstance(data, dict) and data.get("@type") == "Product":
                product = data
                break
        if not product:
            return None
        title = product.get("name", "")
        description = product.get("description", "")
        if not isinstance(title, str) or not isinstance(description, str):
            return None
        evidence = title + " " + description
        system = identify_booth_system(evidence)
        if not system:
            return None
        if "シナリオ" not in evidence:
            return None
        sample_pattern = r"(?<![A-Za-z])(?:sample|demo|trial|preview)(?![A-Za-z])"
        if re.search(r"(?:素材|立ち絵|部屋|トレーラー|サンプル|体験版)", title) or re.search(
            sample_pattern, title, re.IGNORECASE
        ):
            return None
        # A zero-price add-on, locked bonus or trial must never imply a free full scenario.
        # Mixed variants are deliberately excluded until they can be verified individually.
        variants = soup.select("#variations .variation-item")
        if len(variants) != 1:
            return None
        variation = variants[0].get_text(" ", strip=True)
        if "ダウンロード商品" not in variation or re.search(
            r"(?:購入者|パスワード|サンプル|体験版|素材のみ|本文なし)", variation
        ) or re.search(sample_pattern, variation, re.IGNORECASE):
            return None
        offers = product.get("offers")
        if not isinstance(offers, dict) or offers.get("priceCurrency") != "JPY":
            return None
        if offers.get("availability") != "https://schema.org/InStock":
            return None
        try:
            price = Decimal(str(offers["price"]))
        except (KeyError, InvalidOperation):
            return None
        if not price.is_finite() or price < 0:
            return None
        if price == 0 and "無料ダウンロード" not in variation:
            return None
        image = product.get("image")
        if not isinstance(image, str) or urlparse(image).hostname != "booth.pximg.net":
            return None
        meta = soup.select_one('meta[property="og:description"]')
        summary = meta.get("content", "") if meta else ""
        heading = re.search(
            r"(?m)^[ \t■▼◆◇●○【〖#]*(?:あらすじ|トレーラー|シナリオ詳細|シナリオ概要|概要|導入)[ \t】〗:：]*\r?$",
            description,
        )
        if heading:
            summary = description[heading.start():heading.start() + 1600].strip()
        elif re.search(r"改訂内容|【改訂|【更新", summary[:350]):
            return None
        useful = re.search(r"あらすじ|トレーラー|概要|舞台|人数|時間|探索者|物語|導入", summary)
        if not useful and re.search(r"copyright|二次創作物|規約|改訂|誤字", summary, re.IGNORECASE):
            return None
        if not summary:
            return None
        social = list(dict.fromkeys(re.findall(
            r"https://(?:twitter\.com|x\.com)/[A-Za-z0-9_]+(?:/status/\d+)?", description
        )))
        brand = product.get("brand") or {}
        now = datetime.now(UTC)
        return Scenario(
            source=self.name, source_id=candidate.source_id,
            canonical_url=str(candidate.canonical_url), title_original=title,
            publisher_original=brand.get("name") if isinstance(brand, dict) else None,
            author_social_urls=social, system=system, language="ja",
            description_original=summary,
            price_type=PriceType.FREE if price == 0 else PriceType.PAID,
            price_amount=price, currency="JPY", price_verified_at=now,
            image_urls=[image], popularity_evidence=candidate.popularity_evidence,
            fetched_at=now,
        )
