from pathlib import Path

import httpx

from trpg_bot.config import FeedConfig, ItchConfig
from trpg_bot.models import PriceType
from trpg_bot.sources.itch import ItchSource, looks_like_scenario

FIXTURES = Path(__file__).parent / "fixtures"


def test_itch_rss_and_enrichment_use_real_ranking_order():
    feed = (FIXTURES / "itch_feed.xml").read_bytes()
    page = (FIXTURES / "itch_page.html").read_text(encoding="utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(".xml"):
            return httpx.Response(200, content=feed)
        return httpx.Response(200, text=page)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    source = ItchSource(
        ItchConfig(
            feeds=[
                FeedConfig(
                    url="https://itch.io/physical-games/free/tag-ttrpg.xml",
                    price_type="free",
                    ranking="top_free",
                )
            ]
        ),
        client,
    )
    candidates = source.discover(10)
    assert len(candidates) == 2
    assert candidates[0].popularity_evidence.rank == 1
    scenario = source.enrich(candidates[0])
    assert scenario is not None
    assert scenario.price_type is PriceType.FREE
    assert scenario.image_urls


def test_non_scenario_toolkit_is_excluded():
    assert not looks_like_scenario("Ultimate Toolkit", "An oracle and generator")
    assert looks_like_scenario("The Night House", "A one-shot mystery adventure")

