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


def test_gemini_missing_key_and_invalid_response_fail_closed():
    with pytest.raises(TranslationError, match="GEMINI_API_KEY"):
        GeminiTranslator("")

    client = httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={"candidates": []}))
    )
    with pytest.raises(TranslationError, match="結構化翻譯"):
        GeminiTranslator("secret-key", client=client).translate_scenario("Title", "Description", "en")
