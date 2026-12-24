import json

import httpx
import pytest

from trpg_bot.config import BoothConfig
from trpg_bot.sources.booth import BoothSource


SEARCH = "https://booth.pm/ja/search/CoC"


def make_source(*, price="0", variations=1, label="無料ダウンロード", title="CoCシナリオ「テスト」",
                summary="CoCのシナリオです。", description="CoCシナリオ。https://twitter.com/author_test"):
    product = {"@type": "Product", "name": title,
               "description": description,
               "brand": {"name": "作者の店"},
               "image": "https://booth.pximg.net/test.jpg",
               "offers": {"priceCurrency": "JPY", "price": price,
                          "availability": "https://schema.org/InStock"}}
    html = ('<script type="application/ld+json">' + json.dumps(product) + '</script>'
            f'<meta property="og:description" content="{summary}">'
            '<ul id="variations">' +
            f'<li class="variation-item">ダウンロード商品 {label}</li>' * variations + '</ul>')
    def handler(request):
        if "/search/" in request.url.path:
            return httpx.Response(200, text=(
                '<li class="item-card" data-product-id="1234567" '
                'data-product-name="CoCシナリオ"></li>'))
        return httpx.Response(200, text=html)
    source = BoothSource(BoothConfig(enabled=True, search_urls=[SEARCH]),
                         httpx.Client(transport=httpx.MockTransport(handler)))
    return source, source.discover(10)[0]


def test_public_booth_product_verifies_price_and_preserves_social_provenance():
    source, candidate = make_source()
    item = source.enrich(candidate)
    assert item.system == "CoC"
    assert item.is_free and item.price_amount == 0
    assert item.publisher_original == "作者の店"
    assert item.author_original is None
    assert str(item.author_social_urls[0]) == "https://twitter.com/author_test"
    assert not item.alternate_urls  # Shared author profiles must not deduplicate different works.


@pytest.mark.parametrize("options", [
    {"variations": 2}, {"label": "購入者用 無料ダウンロード"},
    {"label": "体験版 無料ダウンロード"}, {"label": "カートに入れる"},
    {"title": "CoCシナリオ部屋素材"}, {"price": "NaN"}, {"price": "-1"},
    {"label": "無料ダウンロード scenario_sample.pdf"},
    {"summary": "シナリオ規約。Copyright 2026 二次創作物。"},
])
def test_ambiguous_free_variants_are_excluded(options):
    source, candidate = make_source(**options)
    assert source.enrich(candidate) is None


def test_paid_full_download_is_not_marked_free():
    source, candidate = make_source(price="500", label="カートに入れる")
    item = source.enrich(candidate)
    assert not item.is_free and item.currency == "JPY" and item.price_amount == 500


def test_scenario_heading_does_not_match_trailer_file_name():
    source, candidate = make_source(description=(
        "CoCシナリオ\n・トレーラー画像\n使用規約\n▼シナリオ詳細\n舞台：近未来\n人数：2人"))
    item = source.enrich(candidate)
    assert item.description_original.startswith("▼シナリオ詳細")
    assert "トレーラー画像" not in item.description_original


@pytest.mark.parametrize("label,expected", [
    ("ダブルクロス3rd", "DX3"), ("ネクロニカ", "NC"),
    ("D&D", "D&D"), ("サイバーパンクRED", "Cyberpunk"), ("Warhammer 40,000", "Warhammer 40K"),
])
def test_other_supported_system_is_not_forced_to_coc(label, expected):
    source, candidate = make_source(title=f"{label}シナリオ「テスト」",
                                     description=f"{label}シナリオ。", summary="舞台：現代。人数：2人。")
    assert source.enrich(candidate).system == expected


def test_generic_cyberpunk_theme_is_not_a_rule_system():
    source, candidate = make_source(title="サイバーパンク風シナリオ",
                                     description="サイバーパンク風の舞台", summary="人数：2人")
    assert source.enrich(candidate) is None
