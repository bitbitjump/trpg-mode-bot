from datetime import date

from trpg_bot.__main__ import publish
from trpg_bot.config import load_config
from trpg_bot.models import PublishResult
from trpg_bot.pipeline import PipelineReport
from trpg_bot.state import StateStore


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
    items = [scenario_factory(i, free=True) for i in range(1, 4)]
    result = publish(PipelineReport(items, 3, 3), config, store, date(2026, 12, 4), Sender())
    assert result == 0
    assert len(sent) == 3 and len(store.history().items) == 3
