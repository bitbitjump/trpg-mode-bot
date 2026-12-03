from __future__ import annotations

import json
import re
import time
from datetime import UTC, datetime

import httpx
from bs4 import BeautifulSoup

from ..config import DicechoConfig
from ..models import Candidate, PopularityEvidence, PriceType, Scenario
from .base import SourceError
from .itch import USER_AGENT


BASE = "https://www.dicecho.com/zh-Hant"
SYSTEMS = {
    "克苏鲁的呼唤": "CoC", "克蘇魯的呼喚": "CoC", "Call of Cthulhu": "CoC",
    "龙与地下城": "D&D", "龍與地下城": "D&D", "Dungeons & Dragons": "D&D",
    "双重十字": "DX3", "雙重十字": "DX3", "Double Cross": "DX3",
    "赛博朋克": "Cyberpunk", "賽博龐克": "Cyberpunk", "Cyberpunk": "Cyberpunk",
    "永夜后日谈": "NC", "永夜後日談": "NC", "Nechronica": "NC",
    "战锤40K": "Warhammer 40K", "戰錘40K": "Warhammer 40K",
}


def public_scenario_data(html: str, item_id: str) -> dict:
    """Read this work's public SSR record, never the recommendation records."""
    for script in re.finditer(r'self\.__next_f\.push\((\[1,"(?:\\.|[^"\\])*"\])\)', html):
        try:
            payload = json.loads(script[1])[1]
            for start in re.finditer(r'\{"_id"\s*:\s*"' + re.escape(item_id) + '"', payload):
                data, _ = json.JSONDecoder().raw_decode(payload, start.start())
                if isinstance(data, dict) and "moduleRule" in data:
                    return data
        except (ValueError, TypeError, IndexError):
            continue
    return {}


class DicechoSource:
    name = "dicecho"

    def __init__(self, config: DicechoConfig, client: httpx.Client | None = None):
        self.config = config
        self.client = client or httpx.Client(
            timeout=config.timeout_seconds, follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        )
        self.last_request = 0.0

    def get(self, url: str) -> httpx.Response:
        # The site's robots.txt specifies Crawl-delay: 5 for general-purpose clients.
        remaining = 5 - (time.monotonic() - self.last_request)
        if remaining > 0:
            time.sleep(remaining)
        self.last_request = time.monotonic()
        try:
            response = self.client.get(url)
            response.raise_for_status()
            return response
        except httpx.HTTPError as exc:
            raise SourceError("骰聲迴響公開頁無法讀取") from exc

    def discover(self, limit: int) -> list[Candidate]:
        soup = BeautifulSoup(self.get(BASE).text, "html.parser")
        found = {}
        for link in soup.select('a[href]'):
            match = re.fullmatch(r"/zh-Hant/scenario/([a-f0-9]{24})", link.get("href", ""))
            if match:
                found.setdefault(match[1], link.get_text(" ", strip=True) or match[1])
        now = datetime.now(UTC)
        return [Candidate(
            source=self.name, source_id=item_id, canonical_url=f"{BASE}/scenario/{item_id}",
            title_original=title,
            popularity_evidence=PopularityEvidence(
                ranking="骰聲迴響首頁清單順序（非評分排名）", rank=rank,
                total=len(found), list_url=BASE, fetched_at=now, confidence="low",
            ),
        ) for rank, (item_id, title) in enumerate(list(found.items())[:min(limit, self.config.max_items)], 1)]

    def enrich(self, candidate: Candidate) -> Scenario | None:
        response = self.get(str(candidate.canonical_url))
        soup = BeautifulSoup(response.text, "html.parser")
        game = None
        for node in soup.select('script[type="application/ld+json"]'):
            try:
                data = json.loads(node.get_text())
            except (ValueError, TypeError):
                continue
            if isinstance(data, dict) and data.get("@type") == "Game":
                game = data
                break
        if not game or not game.get("name") or not game.get("description"):
            return None
        image = game.get("image", "")
        if not isinstance(image, str) or not image.startswith("https://file.dicecho.com/"):
            return None
        if "95AB141E8F2D6985E038CB3D97DB2BBF" in image:
            return None  # Generic site placeholder is not a scenario cover.
        author = None
        label = soup.find(string=lambda value: value and value.strip() == "作者")
        if label:
            value = label.parent.find_next_sibling()
            if value:
                author = value.get_text(" ", strip=True) or None
        # Public SSR fields identify the original work; no file/download API is queried.
        public = public_scenario_data(response.text, candidate.source_id)
        if public.get("isNSFW"):
            return None
        aliases = []
        booth_id = public.get("boothAliaseId")
        if isinstance(booth_id, int) and booth_id > 0:
            aliases.append(f"https://booth.pm/ja/items/{booth_id}")
        origin = re.fullmatch(r'https://(?:booth\.pm/(?:ja/|en/)?|[\w-]+\.booth\.pm/)items/(\d+)',
                              str(public.get("originUrl", "")))
        if origin:
            alias = f"https://booth.pm/ja/items/{origin[1]}"
            if alias not in aliases:
                aliases.append(alias)
        description = str(game["description"])
        # Only an explicit statement about the full module can establish a free price.
        free = bool(re.search(r"(?:该|本|此)(?:模组|模組|剧本|劇本)(?:为|為|是)(?:完全)?(?:免费|免費)", description))
        now = datetime.now(UTC)
        return Scenario(
            source=self.name, source_id=candidate.source_id,
            canonical_url=str(candidate.canonical_url), alternate_urls=aliases,
            title_original=game["name"], author_original=author,
            description_original=description[:900], system=SYSTEMS.get(game.get("genre"), game.get("genre")),
            price_type=PriceType.FREE if free else PriceType.UNKNOWN,
            price_verified_at=now, image_urls=[image], fetched_at=now,
            popularity_evidence=candidate.popularity_evidence,
        )
