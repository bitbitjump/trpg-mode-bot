from datetime import date

import pytest

from trpg_bot.__main__ import publish
from trpg_bot.config import load_config
from trpg_bot.models import PublishResult
from trpg_bot.pipeline import PipelineReport
from trpg_bot.state import StateStore
from trpg_bot.discord import AmbiguousDiscordError, DiscordError
from trpg_bot.state import StateError


def test_partial_batch_is_allowed_without_sending_extra_items(tmp_path, monkeypatch, scenario_factory):
    history = tmp_path / "history.json"
    daily = tmp_path / "daily.json"
    history.write_text('{"schema_version":1,"items":[]}')
    daily.write_text('{"schema_version":1,"dates":{}}')
    store = StateStore(history, daily)
    class Git:
        def __init__(self, path):
            pass
        def commit_and_push(self, message):
            pass
    monkeypatch.setattr("trpg_bot.__main__.GitStatePersistence", Git)
    sent = []
    class Sender:
        def payload(self, item):
            return {}
        def publish(self, item):
            sent.append(item.stable_id)
            return PublishResult(message_id=item.source_id, thread_id=item.source_id)
    config = load_config()
    config.publishing.enabled = True
    config.min_free = 2
    config.max_paid = 3
    config.max_per_system = None
    items = [scenario_factory(i, free=True) for i in range(1, 4)]
    result = publish(PipelineReport(items, 3, 3), config, store, date(2026, 12, 4), Sender())
    assert result == 0
    assert len(sent) == 3 and len(store.history().items) == 3


@pytest.mark.parametrize("error,status", [
    (DiscordError("HTTP 403 rejected"), "failed"),
    (AmbiguousDiscordError("timeout"), "uncertain"),
])
def test_rejected_and_ambiguous_delivery_have_distinct_recovery(
    tmp_path, monkeypatch, scenario_factory, error, status
):
    history, daily = tmp_path / "history.json", tmp_path / "daily.json"
    history.write_text('{"schema_version":1,"items":[]}')
    daily.write_text('{"schema_version":1,"dates":{}}')
    store = StateStore(history, daily)
    monkeypatch.setattr("trpg_bot.__main__.GitStatePersistence.commit_and_push",
                        lambda self, message: None)

    class Sender:
        calls = 0

        def payload(self, item):
            return {}

        def publish(self, item):
            self.calls += 1
            raise error

    sender = Sender()
    config = load_config()
    config.publishing.enabled = True
    items = [scenario_factory(i, free=True) for i in range(1, 4)]
    day = date(2026, 12, 17)
    with pytest.raises(type(error)):
        publish(PipelineReport(items, 3, 3), config, store, day, sender)
    assert sender.calls == 1
    assert store.daily().dates[day.isoformat()].items[0].status == status
    assert not store.history().items
    if status == "uncertain":
        with pytest.raises(StateError, match="跨日"):
            publish(PipelineReport(items, 3, 3), config, store, date(2026, 12, 18), sender)
        assert sender.calls == 1
    else:
        store.assert_resolved()


def test_pending_persistence_failure_happens_before_discord_post(
    tmp_path, monkeypatch, scenario_factory
):
    history, daily = tmp_path / "history.json", tmp_path / "daily.json"
    history.write_text('{"schema_version":1,"items":[]}')
    daily.write_text('{"schema_version":1,"dates":{}}')
    store = StateStore(history, daily)

    def persist(self, message):
        if message.endswith("pending"):
            raise StateError("push rejected")

    monkeypatch.setattr("trpg_bot.__main__.GitStatePersistence.commit_and_push", persist)

    class Sender:
        def payload(self, item):
            return {}

        def publish(self, item):
            pytest.fail("Must not POST before pending state is durable")

    config = load_config()
    config.publishing.enabled = True
    items = [scenario_factory(i, free=True) for i in range(1, 4)]
    with pytest.raises(StateError, match="push rejected"):
        publish(PipelineReport(items, 3, 3), config, store, date(2026, 12, 17), Sender())
    assert not store.history().items


def test_unresolved_state_blocks_before_source_and_translation(tmp_path, monkeypatch, scenario_factory):
    from trpg_bot.__main__ import main

    config = load_config()
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").mkdir()
    history, daily = tmp_path / "data/history.json", tmp_path / "data/daily_state.json"
    history.write_text('{"schema_version":1,"items":[]}')
    daily.write_text('{"schema_version":1,"dates":{}}')
    store = StateStore(history, daily)
    item = scenario_factory(1)
    store.prepare_day(date(2026, 12, 6), [item])
    store.set_status(date(2026, 12, 6), item.stable_id, "pending")
    monkeypatch.setattr("trpg_bot.__main__.load_config", lambda path: config)
    monkeypatch.setattr("trpg_bot.__main__.run_pipeline", lambda *args: pytest.fail("No crawling"))
    assert main(["--publish"]) == 1


def test_same_day_resume_respects_total_system_and_paid_limits(tmp_path, monkeypatch, scenario_factory):
    history, daily = tmp_path / "history.json", tmp_path / "daily.json"
    history.write_text('{"schema_version":1,"items":[]}')
    daily.write_text('{"schema_version":1,"dates":{}}')
    store = StateStore(history, daily)
    day = date(2026, 12, 24)
    existing = scenario_factory(1, free=True)
    existing.system = "CoC"
    store.prepare_day(day, [existing])
    store.set_status(day, existing.stable_id, "sent", result=PublishResult(message_id="m", thread_id="t"))
    assert store.daily().dates[day.isoformat()].items[0].system == "CoC"
    candidates = [existing] + [scenario_factory(i, free=i < 5) for i in range(2, 7)]
    for item in candidates[1:]:
        item.system = "CoC" if int(item.source_id) < 4 else "D&D"
    calls = []

    class Sender:
        def payload(self, item):
            return {}

        def publish(self, item):
            calls.append(item)
            return PublishResult(message_id=item.source_id, thread_id=item.source_id)

    monkeypatch.setattr("trpg_bot.__main__.GitStatePersistence.commit_and_push", lambda *args: None)
    config = load_config()
    report = PipelineReport(candidates, 6, 6)
    assert publish(report, config, store, day, Sender()) == 0
    assert len(calls) == 2
    sent = [item for item in store.daily().dates[day.isoformat()].items if item.status == "sent"]
    assert len(sent) == 3
    assert sum(item.system == "CoC" for item in sent) <= 2
    assert sum(not item.is_free for item in sent) <= 1
    assert any(item.system == "D&D" for item in calls)
    assert publish(report, config, store, day, Sender()) == 0
    assert len(calls) == 2
