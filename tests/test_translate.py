import json

import httpx
import pytest

from trpg_bot.translate import (
    GeminiTranslator,
    IdentityTranslator,
    TranslationError,
    _protect,
    _restore,
    detect_language,
)


def test_protects_urls_and_trpg_terms():
    text, values = _protect("KP 請看 https://example.com 並擲 1d100")
    assert "https://example.com" not in text
    assert _restore(text, values) == "KP 請看 https://example.com 並擲 1d100"


def test_identity_backend_refuses_to_fake_english_translation():
    with pytest.raises(TranslationError, match="不可假裝"):
        IdentityTranslator().translate("This is a mystery adventure.", "en")


def test_detects_cjk_before_statistical_language_detection():
    assert detect_language("這是一篇繁體中文劇本介紹") == "zh-tw"
    assert detect_language("これは日本語のシナリオです") == "ja"


def test_gemini_translates_title_and_description_together():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["api_key"] = request.headers["x-goog-api-key"]
        seen["body"] = json.loads(request.content)
        translated = json.dumps(
            {
                "title_zh_tw": "典籍竊賊",
                "description_zh_tw": "一款使用真實書籍施法的酸性龐克 TRPG。",
            },
            ensure_ascii=False,
        )
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": translated}]}}]},
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    translator = GeminiTranslator("secret-key", "gemini-test", client)
    title, description = translator.translate_scenario(
        "Thieves of the Tome",
        "An acidpunk spellcasting RPG using real books",
        "en",
    )
    assert title == "典籍竊賊"
    assert "真實書籍" in description
    assert seen["api_key"] == "secret-key"
    assert seen["body"]["generationConfig"]["responseMimeType"] == "application/json"
    assert seen["body"]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "MINIMAL"}


def test_gemini_missing_key_and_invalid_response_fail_closed():
    with pytest.raises(TranslationError, match="GEMINI_API_KEY"):
        GeminiTranslator("")

    client = httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"candidates": []}))
    )
    with pytest.raises(TranslationError, match="結構化翻譯"):
        GeminiTranslator("secret-key", client=client).translate_scenario("Title", "Description", "en")


def test_gemini_retries_temporary_503(monkeypatch):
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return httpx.Response(503)
        translated = json.dumps(
            {"title_zh_tw": "夜屋", "description_zh_tw": "一個恐怖劇本。"},
            ensure_ascii=False,
        )
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": translated}]}}]},
        )

    monkeypatch.setattr("trpg_bot.translate.time.sleep", lambda seconds: None)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    title, _ = GeminiTranslator("secret-key", client=client).translate_scenario(
        "Night House", "A horror scenario", "en"
    )
    assert title == "夜屋"
    assert attempts == 3


@pytest.mark.parametrize(
    "translated_description",
    ["A scenario for Death In Space.", "Scenario for Death In Space."],
)
def test_gemini_rejects_untranslated_non_chinese_description(translated_description):
    translated = json.dumps(
        {"title_zh_tw": "VESSEL 314", "description_zh_tw": translated_description},
        ensure_ascii=False,
    )
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": translated}]}}]},
            )
        )
    )
    with pytest.raises(TranslationError, match="未翻譯|繁體中文"):
        GeminiTranslator("secret-key", client=client).translate_scenario(
            "VESSEL 314", "A scenario for Death In Space.", "en"
        )


@pytest.mark.parametrize("description", [
    "これは 日本語の シナリオです。", "探索者たちはこのシナリオを遊ぶことができます。",
])
def test_rejects_japanese_left_in_chinese_translation(description):
    translated = json.dumps({"title_zh_tw": "測試", "description_zh_tw": description})
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(
        200, json={"candidates": [{"content": {"parts": [{"text": translated}]}}]})))
    with pytest.raises(TranslationError, match="日文|未翻譯"):
        GeminiTranslator("secret", client=client).translate_scenario(
            "Title", "これは日本語のシナリオです。", "ja")


def test_chinese_source_is_converted_without_model_rewriting():
    def no_api(request):
        raise AssertionError("Chinese conversion must not call Gemini")
    translator = GeminiTranslator("secret", client=httpx.Client(transport=httpx.MockTransport(no_api)))
    title, text = translator.translate_scenario("剧本", "调查员收到一封信。", "zh-cn")
    assert title == "劇本" and text == "調查員收到一封信。"


def test_untranslated_output_gets_one_quality_retry():
    calls = []
    def handler(request):
        calls.append(json.loads(request.content))
        text = "これは日本語のシナリオです。" if len(calls) == 1 else "這是一篇日文劇本的介紹。"
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(
            {"title_zh_tw": "劇本", "description_zh_tw": text})}]}}]})
    translator = GeminiTranslator("secret", client=httpx.Client(transport=httpx.MockTransport(handler)))
    _, text = translator.translate_scenario("Title", "これは日本語のシナリオです。", "ja")
    assert len(calls) == 2 and text.startswith("這是")
    assert "品質重試" in calls[1]["contents"][0]["parts"][0]["text"]


def test_chinese_place_name_does_not_bypass_english_translation():
    assert detect_language("An investigation scenario for a group of detectives exploring the forgotten temples of 東京.") == "en"


def test_chinese_description_with_trpg_terms_stays_chinese():
    assert detect_language("這是一篇使用 Call of Cthulhu 規則的劇本，調查員將探索一棟荒廢老屋。") == "zh-tw"
