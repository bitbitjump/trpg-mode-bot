import pytest

from trpg_bot.translate import (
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
