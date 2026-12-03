from pathlib import Path
import json
from decimal import Decimal

import httpx

from trpg_bot.config import FeedConfig, ItchConfig
from trpg_bot.models import PriceType
from trpg_bot.sources.itch import ItchSource, _strip_store_badges, looks_like_scenario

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
    assert looks_like_scenario("Mountain Underground", "Weird one-shot for Into The Odd")
    assert not looks_like_scenario("MIRU", "A god hunting & hex crawling RPG adventure game")
    assert not looks_like_scenario("Perils Quick Start", "A fairy tale adventure game")
    assert not looks_like_scenario("Mandelbrot Set", "A campaign kit for FIST")
    assert not looks_like_scenario("Songs and Sagas", "Axes and Runes Role-Playing", ["Adventure"])
    assert not looks_like_scenario("Hints and Hijinx", "The solo mystery game system")
    assert not looks_like_scenario("Unknown Title", "A strange release", ["Scenario"])
    assert not looks_like_scenario("Oriental Adventures for OSE", "A conversion of a classic game")
    assert not looks_like_scenario("Defy the Gods", "A queer sword and sorcery adventure-romance")
    assert not looks_like_scenario("Fantastic Medieval Campaigns", "A new version of a role-playing game")
    assert looks_like_scenario("Dead Weight", "A horror adventure for Mothership")
    assert not looks_like_scenario(
        "Thieves of the Tome", "An acidpunk spellcasting RPG using real books", ["One-shot"]
    )
    assert not looks_like_scenario(
        "Songs and Sagas", "Axes and Runes Role-Playing", ["One-shot"]
    )
    assert not looks_like_scenario(
        "Escape from Dino Island",
        "The one-shot game of survival, mystery, and prehistoric beasts",
        ["One-shot"],
    )
    assert not looks_like_scenario(
        "Lasers & Feelings", "One page, one-shot, easily hackable rpg", ["One-shot"]
    )


def test_store_badges_are_not_part_of_original_title():
    assert _strip_store_badges("Mandelbrot Set [50% Off] [$5.00]") == "Mandelbrot Set"
    assert _strip_store_badges("Free Mystery [Free]") == "Free Mystery"


def test_live_product_price_overrides_old_feed_price():
    feed = (FIXTURES / "itch_feed.xml").read_bytes()
    page = (FIXTURES / "itch_page.html").read_text(encoding="utf-8")
    page += '<script type="application/ld+json">' + json.dumps({
        "@type": "Product", "offers": {"price": "5.00", "priceCurrency": "USD", "seller": {"name": "Publisher"}}
    }) + '</script>'
    source = ItchSource(ItchConfig(feeds=[FeedConfig(
        url="https://itch.io/feed.xml", price_type="free", ranking="test")]),
        httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(
            200, content=feed if request.url.path.endswith(".xml") else page.encode()))))
    item = source.enrich(source.discover(5)[0])
    assert item.price_type == PriceType.PAID
    assert item.price_amount == Decimal("5.00") and item.currency == "USD"

