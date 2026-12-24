from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, model_validator


class FeedConfig(BaseModel):
    url: str
    price_type: str
    ranking: str


class ItchConfig(BaseModel):
    enabled: bool = True
    timeout_seconds: float = Field(default=20, gt=0, le=60)
    feeds: list[FeedConfig]


class BoothConfig(BaseModel):
    enabled: bool = False
    timeout_seconds: float = Field(default=20, gt=0, le=60)
    search_urls: list[str] = Field(default_factory=list)


class DicechoConfig(BaseModel):
    enabled: bool = False
    timeout_seconds: float = Field(default=20, gt=0, le=60)
    max_items: int = Field(default=12, ge=1, le=30)


class SourcesConfig(BaseModel):
    itch: ItchConfig
    booth: BoothConfig | None = None
    dicecho: DicechoConfig | None = None


class TranslationConfig(BaseModel):
    backend: Literal["gemini", "nllb", "identity"] = "gemini"
    model: str = "gemini-3.5-flash-lite"
    revision: str = ""


class DiscordConfig(BaseModel):
    forum_channel_id: str = ""
    guild_id: str = ""
    auto_tags: bool = True
    required_tags: bool = False
    default_tag_ids: list[str] = Field(default_factory=list)
    price_tag_ids: dict[str, str] = Field(default_factory=dict)
    system_tag_ids: dict[str, str] = Field(default_factory=dict)


class PublishingConfig(BaseModel):
    enabled: bool = False


class AppConfig(BaseModel):
    timezone: str = "Asia/Taipei"
    daily_count: int = Field(default=3, ge=1, le=10)
    min_free: int = Field(default=2, ge=0)
    max_paid: int = Field(default=1, ge=0)
    max_per_system: int | None = Field(default=None, ge=1, le=10)
    max_candidates: int = Field(default=150, ge=5, le=500)
    preferred_systems: list[str] = Field(default_factory=list)
    preferred_sources: list[str] = Field(default_factory=list)
    require_image: bool = True
    translation_target: Literal["zh-TW"] = "zh-TW"
    translation: TranslationConfig = Field(default_factory=TranslationConfig)
    sources: SourcesConfig
    discord: DiscordConfig = Field(default_factory=DiscordConfig)
    publishing: PublishingConfig = Field(default_factory=PublishingConfig)

    @model_validator(mode="after")
    def validate_quotas(self) -> "AppConfig":
        if self.min_free > self.daily_count:
            raise ValueError("min_free 不可大於 daily_count")
        if self.max_paid > self.daily_count:
            raise ValueError("max_paid 不可大於 daily_count")
        if self.daily_count - self.min_free > self.max_paid:
            raise ValueError("max_paid 不足以容納 daily_count - min_free")
        return self


def load_config(path: str | Path = "config.yaml") -> AppConfig:
    config_path = Path(path)
    try:
        raw: dict[str, Any] = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise RuntimeError(f"找不到設定檔：{config_path}") from exc
    except yaml.YAMLError as exc:
        raise RuntimeError(f"設定檔不是有效 YAML：{exc}") from exc
    return AppConfig.model_validate(raw)

