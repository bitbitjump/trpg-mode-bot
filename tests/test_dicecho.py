import json

import httpx

from trpg_bot.config import DicechoConfig
from trpg_bot.models import PriceType
from trpg_bot.sources.dicecho import DicechoSource, public_scenario_data

ITEM_ID = "69f9b15b7c4fbeabdaeb96ca"


def source_fixture(monkeypatch, description="調查員收到一封信。", placeholder=False):
    monkeypatch.setattr("trpg_bot.sources.dicecho.time.sleep", lambda _: None)
    game = {"@type": "Game", "name": "測試劇本", "genre": "克苏鲁的呼唤",
            "description": description,
            "image": "https://file.dicecho.com/mod/cover.jpg" if not placeholder else
                     "https://file.dicecho.com/images/95AB141E8F2D6985E038CB3D97DB2BBF.png"}
    record = {"_id": ITEM_ID, "moduleRule": "克苏鲁的呼唤", "boothAliaseId": 1234567}
    html = '<script type="application/ld+json">' + json.dumps(game) + '</script>'
    html += '<div><div>作者</div><div>測試作者</div></div>'
    html += '<script>self.__next_f.push(' + json.dumps(
        [1, "0:" + json.dumps({"scenario": record}, separators=(",", ":"))],
        separators=(",", ":")) + ')</script>'
    def handler(request):
        if request.url.path == "/zh-Hant":
            return httpx.Response(200, text=f'<a href="/zh-Hant/scenario/{ITEM_ID}">劇本</a>')
        return httpx.Response(200, text=html)
    return DicechoSource(DicechoConfig(enabled=True),
                         httpx.Client(transport=httpx.MockTransport(handler))))


def test_dicecho_public_metadata_and_booth_cross_source_dedup(monkeypatch):
    source = source_fixture(monkeypatch)
    item = source.enrich(source.discover(12)[0])
    assert item.system == "CoC" and item.author_original == "測試作者"
    assert item.price_type == PriceType.UNKNOWN
    assert str(item.alternate_urls[0]) == "https://booth.pm/ja/items/1234567"


def test_dicecho_does_not_infer_free_from_download_language(monkeypatch):
    source = source_fixture(monkeypatch, description="可下載試閱。")
    assert not source.enrich(source.discover(12)[0]).is_free
    source = source_fixture(monkeypatch, description="该模组为免费模组，请标明出处。")
    assert source.enrich(source.discover(12)[0]).is_free


def test_site_placeholder_is_not_a_work_cover(monkeypatch):
    source = source_fixture(monkeypatch, placeholder=True)
    assert source.enrich(source.discover(12)[0]) is None


def test_ssr_does_not_use_recommended_works_booth_alias():
    other = {"_id": "000000000000000000000000", "moduleRule": "CoC", "boothAliaseId": 999}
    own = {"_id": ITEM_ID, "moduleRule": "CoC", "boothAliaseId": 123}
    payload = "0:" + json.dumps({"recommendation": other, "scenario": own}, separators=(",", ":"))
    html = 'self.__next_f.push(' + json.dumps([1, payload], separators=(",", ":")) + ')'
    assert public_scenario_data(html, ITEM_ID)["boothAliaseId"] == 123
