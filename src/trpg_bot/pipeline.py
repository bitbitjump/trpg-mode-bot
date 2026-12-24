from __future__ import annotations

from dataclasses import dataclass, field
from collections import Counter

import httpx

from .config import AppConfig
from .dedup import deduplicate
from .images import UnsafeImage, validate_remote_image
from .models import Scenario
from .ranking import select_scenarios
from .sources.base import Source, SourceError
from .translate import TranslationError, Translator, detect_language


@dataclass
class PipelineReport:
    selected: list[Scenario]
    discovered: int
    enriched: int
    source_errors: list[str] = field(default_factory=list)
    rejected: list[str] = field(default_factory=list)
    target_count: int = 5
    min_free: int = 2
    system_counts: dict[str, dict[str, int]] = field(default_factory=dict)

    @property
    def degraded(self) -> bool:
        return (len(self.selected) < self.target_count or
                sum(item.is_free for item in self.selected) < self.min_free)


class Pipeline:
    def __init__(
        self,
        config: AppConfig,
        sources: list[Source],
        translator: Translator,
        historical_keys: set[str],
    ) -> None:
        self.config = config
        self.sources = sources
        self.translator = translator
        self.historical_keys = historical_keys

    def run(self) -> PipelineReport:
        discovered = []
        errors: list[str] = []
        for source in self.sources:
            try:
                discovered.extend(source.discover(self.config.max_candidates))
            except SourceError as exc:
                errors.append(str(exc))

        scenarios: list[Scenario] = []
        rejected: list[str] = []
        for source in self.sources:
            for candidate in [item for item in discovered if item.source == source.name]:
                try:
                    scenario = source.enrich(candidate)
                except SourceError as exc:
                    rejected.append(f"{candidate.title_original}: {exc}")
                    continue
                if scenario is None:
                    rejected.append(f"{candidate.title_original}: 非可確認的劇本或缺少圖片")
                    continue
                scenarios.append(scenario)

        unique = deduplicate(scenarios, self.historical_keys)
        shortlist = select_scenarios(
            unique,
            daily_count=self.config.daily_count * 3,
            min_free=self.config.min_free,
            max_paid=self.config.daily_count * 3,
            preferred_systems=self.config.preferred_systems,
            preferred_sources=self.config.preferred_sources,
            max_per_system=(self.config.max_per_system * 3 if self.config.max_per_system else None),
        )
        translated: list[Scenario] = []
        with httpx.Client(timeout=20, follow_redirects=True) as image_client:
            for item in shortlist:
                try:
                    if self.config.require_image:
                        if not item.image_urls:
                            raise UnsafeImage("沒有公開宣傳圖")
                        validate_remote_image(str(item.image_urls[0]), image_client)
                    language = item.language or detect_language(item.description_original)
                    item.language = language
                    item.title_zh_tw, item.description_zh_tw = self.translator.translate_scenario(
                        item.title_original, item.description_original, language
                    )
                except (TranslationError, UnsafeImage, httpx.HTTPError, ValueError) as exc:
                    rejected.append(f"{item.title_original}: 驗證失敗：{exc}")
                    continue
                translated.append(item)

        selected = select_scenarios(
            translated,
            daily_count=self.config.daily_count,
            min_free=self.config.min_free,
            max_paid=self.config.max_paid,
            preferred_systems=self.config.preferred_systems,
            preferred_sources=self.config.preferred_sources,
            max_per_system=self.config.max_per_system,
        )
        return PipelineReport(
            selected=selected,
            discovered=len(discovered),
            enriched=len(scenarios),
            source_errors=errors,
            rejected=rejected,
            target_count=self.config.daily_count,
            min_free=self.config.min_free,
            system_counts={stage: dict(Counter(item.system or "未確認" for item in items))
                           for stage, items in (("eligible", unique), ("shortlisted", shortlist),
                                                ("translated", translated), ("selected", selected))},
        )
