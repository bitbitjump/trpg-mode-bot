from __future__ import annotations

from datetime import UTC, datetime

import pytest

from trpg_bot.models import PopularityEvidence, PriceType, Scenario


@pytest.fixture
def scenario_factory():
    def make(
        number: int,
        *,
        free: bool = False,
        rank: int | None = None,
        title: str | None = None,
        author: str = "作者",
    ) -> Scenario:
        now = datetime.now(UTC)
        return Scenario(
            source="test",
            source_id=str(number),
            canonical_url=f"https://example.com/scenarios/{number}",
            title_original=title or f"劇本 {number}",
            title_zh_tw=title or f"劇本 {number}",
            author_original=author,
            description_original="繁體中文無雷介紹",
            description_zh_tw="繁體中文無雷介紹",
            price_type=PriceType.FREE if free else PriceType.PAID,
            price_verified_at=now,
            image_urls=[f"https://images.example.com/{number}.png"],
            popularity_evidence=PopularityEvidence(
                ranking="test-ranking",
                rank=rank or number,
                total=100,
                list_url="https://example.com/ranking",
                fetched_at=now,
            ),
            fetched_at=now,
        )

    return make

