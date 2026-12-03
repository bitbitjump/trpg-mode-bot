from datetime import UTC, datetime

from trpg_bot.config import AppConfig, FeedConfig, ItchConfig, SourcesConfig, TranslationConfig
from trpg_bot.models import Candidate, PopularityEvidence, PriceType
from trpg_bot.pipeline import Pipeline, PipelineReport
from trpg_bot.translate import IdentityTranslator


class FakeSource:
    name = "test"

    def __init__(self, scenarios):
        self.scenarios = scenarios

    def discover(self, limit):
        now = datetime.now(UTC)
        return [
            Candidate(
                source="test",
                source_id=item.source_id,
                canonical_url=item.canonical_url,
                title_original=item.title_original,
                description_original=item.description_original,
                price_type=item.price_type,
                popularity_evidence=PopularityEvidence(
                    ranking="test",
                    rank=index,
                    total=len(self.scenarios),
                    list_url="https://example.com/list",
                    fetched_at=now,
                ),
            )
            for index, item in enumerate(self.scenarios[:limit], start=1)
        ]

    def enrich(self, candidate):
        return next(item for item in self.scenarios if item.source_id == candidate.source_id)


def test_pipeline_applies_history_translation_and_quota(scenario_factory):
    scenarios = [
        scenario_factory(i, free=i in {1, 4, 5}, title=f"繁體劇本 {i}")
        for i in range(1, 8)
    ]
    config = AppConfig(
        require_image=False,
        translation=TranslationConfig(backend="identity"),
        sources=SourcesConfig(
            itch=ItchConfig(
                enabled=False,
                feeds=[FeedConfig(url="https://example.com/feed.xml", price_type="free", ranking="x")],
            )
        ),
    )
    report = Pipeline(
        config,
        [FakeSource(scenarios)],
        IdentityTranslator(),
        {"id:test:1"},
    ).run()
    assert report.discovered == 7
    assert all(item.source_id != "1" for item in report.selected)
    assert len(report.selected) == 5
    assert sum(item.is_free for item in report.selected) == 2
    assert all(item.description_zh_tw for item in report.selected)


def test_report_uses_configured_free_quota(scenario_factory):
    items = [scenario_factory(i) for i in range(1, 6)]
    report = PipelineReport(items, 5, 5, target_count=5, min_free=0)
    assert not report.degraded
    report.min_free = 2
    assert report.degraded

