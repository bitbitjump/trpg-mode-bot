from __future__ import annotations

import re
from functools import lru_cache
from typing import Protocol

from langdetect import DetectorFactory, LangDetectException, detect
from opencc import OpenCC

DetectorFactory.seed = 0


class TranslationError(RuntimeError):
    pass


class Translator(Protocol):
    def translate(self, text: str, source_language: str | None = None) -> str: ...


LANGUAGE_CODES = {
    "de": "deu_Latn",
    "en": "eng_Latn",
    "es": "spa_Latn",
    "fr": "fra_Latn",
    "it": "ita_Latn",
    "ja": "jpn_Jpan",
    "ko": "kor_Hang",
    "pl": "pol_Latn",
    "pt": "por_Latn",
    "ru": "rus_Cyrl",
    "uk": "ukr_Cyrl",
    "zh-cn": "zho_Hans",
    "zh-tw": "zho_Hant",
    "zh": "zho_Hans",
}
PROTECTED = re.compile(
    r"https?://\S+|\b(?:KP|GM|HO\d*|CoC|DX3|D&D|2d6|1d100)\b", re.IGNORECASE
)


def detect_language(text: str) -> str:
    if re.search(r"[\u3040-\u30ff]", text):
        return "ja"
    if re.search(r"[\uac00-\ud7af]", text):
        return "ko"
    if re.search(r"[\u3400-\u9fff]", text):
        converted = OpenCC("s2twp").convert(text)
        return "zh-cn" if converted != text else "zh-tw"
    try:
        return detect(text)
    except LangDetectException as exc:
        raise TranslationError("文字太短或不明，無法可靠辨識語言") from exc


def _protect(text: str) -> tuple[str, dict[str, str]]:
    values: dict[str, str] = {}

    def replace(match: re.Match[str]) -> str:
        key = f"ZXQ{len(values)}QXZ"
        values[key] = match.group(0)
        return key

    return PROTECTED.sub(replace, text), values


def _restore(text: str, values: dict[str, str]) -> str:
    for key, value in values.items():
        text = text.replace(key, value)
    return text


class IdentityTranslator:
    """只供測試或已是繁中的來源使用。"""

    def translate(self, text: str, source_language: str | None = None) -> str:
        language = (source_language or detect_language(text)).casefold()
        if language in {"zh-tw", "zh-hant"}:
            return text
        if language in {"zh", "zh-cn", "zh-hans"}:
            return OpenCC("s2twp").convert(text)
        raise TranslationError("identity backend 不可假裝翻譯外語內容")


class NllbTranslator:
    def __init__(self, model_name: str, revision: str = "main") -> None:
        self.model_name = model_name
        self.revision = revision
        self._opencc = OpenCC("s2twp")

    @lru_cache(maxsize=1)
    def _load(self):
        try:
            from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
        except ImportError as exc:
            raise TranslationError(
                "尚未安裝翻譯套件；請使用 pip install '.[translate]'"
            ) from exc
        tokenizer = AutoTokenizer.from_pretrained(
            self.model_name, revision=self.revision, trust_remote_code=False
        )
        model = AutoModelForSeq2SeqLM.from_pretrained(
            self.model_name, revision=self.revision, trust_remote_code=False
        )
        model.eval()
        return tokenizer, model

    def translate(self, text: str, source_language: str | None = None) -> str:
        if not text.strip():
            return ""
        language = (source_language or detect_language(text)).casefold()
        if language in {"zh-tw", "zh-hant"}:
            return text
        if language in {"zh", "zh-cn", "zh-hans"}:
            return self._opencc.convert(text)
        source_code = LANGUAGE_CODES.get(language)
        if not source_code:
            raise TranslationError(f"NLLB 語言映射尚未支援：{language}")

        tokenizer, model = self._load()
        protected, values = _protect(text)
        tokenizer.src_lang = source_code
        encoded = tokenizer(protected, return_tensors="pt", truncation=True, max_length=768)
        target_id = tokenizer.convert_tokens_to_ids("zho_Hant")
        output = model.generate(
            **encoded,
            forced_bos_token_id=target_id,
            max_new_tokens=768,
            num_beams=3,
        )
        translated = tokenizer.batch_decode(output, skip_special_tokens=True)[0]
        return _restore(translated, values)

