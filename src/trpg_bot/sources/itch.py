from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from html import unescape

import feedparser
import httpx
from bs4 import BeautifulSoup

from ..config import ItchConfig
from ..models import Candidate, PopularityEvidence, PriceType, Scenario
from ..systems import identify_system
from .base import SourceError

USER_AGENT = "trpg-mode-bot/0.1 (+private non-commercial feed reader)"
SCENARIO_PATTERNS = (
    r"\bscenario\b",
    r"\bmodule\b",
    r"\bone[- ]shot\s+for\b",
    r"\bone[- ]shot(?:\s+\w+){0,3}\s+(?:adventure|scenario|module)\b",
    r"\b(?:adventure|dungeon|heist|mystery)\s+(?:for|compatible with|using)\b",
    r"\b(?:short|introductory|standalone|ready[- ]to[- ]play)\s+adventure\b",
    r"(?:劇本|模組|シナリオ)",
)
EXCLUDED_TERMS = {
    "asset pack",
    "character sheet",
    "core rulebook",
    "core rules",
    "community edition",
    "generator",
    "game system",
    "oracle",
    "one shot game",
    "one-shot game",
    "soundtrack",
    "solo rpg toolkit",
    "quick start",
    "quickstart",
    "素材",
    "角色卡",
    "規則書",
}


def _plain_text(value: str | None) -> str:
    decoded = unescape(value or "")
    if "<" not in decoded:
        return re.sub(r"\s+", " ", decoded).strip()
    return BeautifulSoup(decoded, "html.parser").get_text(" ", strip=True)


def _entry_id(entry: object, link: str) -> str:
    raw = getattr(entry, "id", None) or link
    return hashlib.sha256(str(raw).encode("utf-8")).hexdigest()[:24]


def looks_like_scenario(title: str, description: str, tags: list[str] | None = None) -> bool:
    if re.search(r"\b(?:handouts? pack|pre-gen characters? pack)\b", title, re.IGNORECASE):
        return False
    content = " ".join([title, description]).casefold()
    all_text = " ".join([content, *(tags or [])]).casefold()
    if any(term in all_text for term in EXCLUDED_TERMS):
        return False
    # itch 標籤由作者自由填寫；one-shot/module 也常被完整規則遊戲誤用。
    # 因此標籤只能協助排除，不能單獨作為「可直接跑的劇本」證據。
    return any(re.search(pattern, content) for pattern in SCENARIO_PATTERNS)


def _strip_store_badges(title: str) -> str:
    badge = r"\s*\[(?:Free|\d+% Off|[$£€¥]\s?\d+(?:[.,]\d+)?)\]"
    previous = title
    while True:
        cleaned = re.sub(badge + r"\s*$", "", previous, flags=re.IGNORECASE).strip()
        if cleaned == previous:
            return cleaned
        previous = cleaned


class ItchSource:
    name = "itch"

    def __init__(self, config: ItchConfig, client: httpx.Client | None = None) -> None:
        self.config = config
        self.client = client or httpx.Client(
            timeout=config.timeout_seconds,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        )

    def discover(self, limit: int) -> list[Candidate]:
        candidates: list[Candidate] = []
        errors: list[str] = []
        per_feed = max(1, limit // max(1, len(self.config.feeds)))
        for feed_config in self.config.feeds:
            try:
                response = self.client.get(feed_config.url)
                response.raise_for_status()
                parsed = feedparser.parse(response.content)
                if parsed.bozo and not parsed.entries:
                    raise SourceError(f"RSS 解析失敗：{parsed.bozo_exception}")
            except (httpx.HTTPError, SourceError) as exc:
                errors.append(f"{feed_config.url}: {exc}")
                continue

            total = len(parsed.entries)
            fetched_at = datetime.now(UTC)
            for rank, entry in enumerate(parsed.entries[:per_feed], start=1):
                link = getattr(entry, "link", "")
                title = _plain_text(getattr(entry, "title", ""))
                description = _plain_text(
                    getattr(entry, "summary", "") or getattr(entry, "description", "")
                )
                if not link or not title:
                    continue
                media = getattr(entry, "media_content", []) or []
                image_urls = [item.get("url") for item in media if item.get("url")]
                author = _plain_text(getattr(entry, "author", "")) or None
                try:
                    price_type = PriceType(feed_config.price_type)
                except ValueError:
                    price_type = PriceType.UNKNOWN
                candidates.append(
                    Candidate(
                        source=self.name,
                        source_id=_entry_id(entry, link),
                        canonical_url=link,
                        title_original=title,
                        author_original=author,
                        description_original=description,
                        image_urls=image_urls,
                        price_type=price_type,
                        popularity_evidence=PopularityEvidence(
                            ranking=feed_config.ranking,
                            rank=rank,
                            total=max(total, 1),
                            list_url=feed_config.url.removesuffix(".xml"),
                            fetched_at=fetched_at,
                            confidence="medium",
                        ),
                    )
                )
        if not candidates and errors:
            raise SourceError("；".join(errors))
        return candidates[:limit]

    def enrich(self, candidate: Candidate) -> Scenario | None:
        try:
            response = self.client.get(str(candidate.canonical_url))
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise SourceError(f"無法取得作品頁 {candidate.canonical_url}: {exc}") from exc

        soup = BeautifulSoup(response.text, "html.parser")
        title = _strip_store_badges(_meta(soup, "og:title") or candidate.title_original)
        description = _meta(soup, "og:description") or candidate.description_original or ""
        image = _meta(soup, "og:image")
        tags = [
            node.get_text(" ", strip=True)
            for node in soup.select("a.tag, a.game_tag, .game_info_panel_widget a[href*='/tag-']")
        ]
        if not looks_like_scenario(title, description, tags):
            return None

        author = candidate.author_original
        if not author:
            author_node = soup.select_one(".game_info_panel_widget a.user_link, .byline a")
            author = author_node.get_text(" ", strip=True) if author_node else None

        image_urls = [str(item) for item in candidate.image_urls]
        if image and image not in image_urls:
            image_urls.insert(0, image)
        if not image_urls:
            return None

        now = datetime.now(UTC)
        price_amount = None
        currency = None
        publisher = None
        price_type = candidate.price_type
        for node in soup.select('script[type="application/ld+json"]'):
            try:
                product = json.loads(node.get_text())
                if not isinstance(product, dict) or product.get("@type") != "Product":
                    continue
                offer = product.get("offers", {})
                amount = Decimal(str(offer.get("price")))
                if not amount.is_finite() or amount < 0 or not offer.get("priceCurrency"):
                    continue
                price_amount = amount
                currency = offer["priceCurrency"]
                price_type = PriceType.FREE if amount == 0 else PriceType.PAID
                publisher = (offer.get("seller") or {}).get("name")
                break
            except (ValueError, TypeError, InvalidOperation, AttributeError):
                continue
        return Scenario(
            source=candidate.source,
            source_id=candidate.source_id,
            canonical_url=candidate.canonical_url,
            title_original=title,
            author_original=author,
            publisher_original=publisher,
            system=identify_system(
                description + " " + " ".join(
                    node.get_text(" ", strip=True) for node in soup.select(".formatted_description")
                ), tags,
            ),
            description_original=description,
            tags=tags,
            price_type=price_type,
            price_amount=price_amount,
            currency=currency,
            price_verified_at=now,
            image_urls=image_urls,
            image_permission="remote_embed",
            popularity_evidence=candidate.popularity_evidence,
            fetched_at=now,
        )


def _meta(soup: BeautifulSoup, property_name: str) -> str | None:
    node = soup.find("meta", attrs={"property": property_name})
    if not node:
        return None
    content = node.get("content")
    if not isinstance(content, str):
        return None
    return re.sub(r"\s+", " ", unescape(content)).strip() or None
