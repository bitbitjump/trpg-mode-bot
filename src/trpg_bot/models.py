from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, HttpUrl, field_serializer


class PriceType(StrEnum):
    FREE = "free"
    PWYW_ZERO = "pwyw_zero"
    TEMPORARY_FREE = "temporary_free"
    PAID = "paid"
    UNKNOWN = "unknown"

    @property
    def is_free(self) -> bool:
        return self in {self.FREE, self.PWYW_ZERO, self.TEMPORARY_FREE}


class PopularityEvidence(BaseModel):
    ranking: str
    rank: int = Field(ge=1)
    total: int = Field(ge=1)
    list_url: HttpUrl
    fetched_at: datetime
    confidence: str = "medium"

    @property
    def percentile(self) -> float:
        return (self.total - self.rank + 1) / self.total


class Candidate(BaseModel):
    source: str
    source_id: str
    canonical_url: HttpUrl
    title_original: str
    author_original: str | None = None
    description_original: str | None = None
    image_urls: list[HttpUrl] = Field(default_factory=list)
    language_hint: str | None = None
    price_type: PriceType = PriceType.UNKNOWN
    popularity_evidence: PopularityEvidence
    raw: dict[str, Any] = Field(default_factory=dict, exclude=True)


class Scenario(BaseModel):
    source: str
    source_id: str
    canonical_url: HttpUrl
    alternate_urls: list[HttpUrl] = Field(default_factory=list)
    author_social_urls: list[HttpUrl] = Field(default_factory=list)
    title_original: str
    title_zh_tw: str | None = None
    author_original: str | None = None
    publisher_original: str | None = None
    system: str | None = None
    edition: str | None = None
    language: str | None = None
    description_original: str
    description_zh_tw: str | None = None
    players: str | None = None
    duration: str | None = None
    tags: list[str] = Field(default_factory=list)
    public_ho: str | None = None
    content_warnings: list[str] = Field(default_factory=list)
    price_type: PriceType
    price_amount: Decimal | None = None
    currency: str | None = None
    free_until: datetime | None = None
    price_verified_at: datetime
    image_urls: list[HttpUrl] = Field(default_factory=list)
    image_permission: str = "remote_embed"
    popularity_evidence: PopularityEvidence
    fetched_at: datetime

    @field_serializer("price_amount")
    def serialize_decimal(self, value: Decimal | None) -> str | None:
        return str(value) if value is not None else None

    @property
    def is_free(self) -> bool:
        return self.price_type.is_free

    @property
    def stable_id(self) -> str:
        return f"{self.source}:{self.source_id}"


class PublishResult(BaseModel):
    message_id: str
    thread_id: str

