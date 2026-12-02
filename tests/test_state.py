import json
from datetime import UTC, date, datetime

import pytest

from trpg_bot.models import PublishResult
from trpg_bot.state import StateError, StateStore


def make_store(tmp_path):
    history = tmp_path / "history.json"
    daily = tmp_path / "daily.json"
    history.write_text('{"schema_version":1,"items":[]}', encoding="utf-8")
    daily.write_text('{"schema_version":1,"dates":{}}', encoding="utf-8")
    return StateStore(history, daily), history, daily


def test_state_records_ids_and_blocks_duplicate_history(tmp_path, scenario_factory):
    store, history, _ = make_store(tmp_path)
    item = scenario_factory(1)
    day = date(2026, 12, 2)
    store.prepare_day(day, [item])
    store.set_status(day, item.stable_id, "pending")
    result = PublishResult(message_id="m1", thread_id="t1")
    store.set_status(day, item.stable_id, "sent", result=result)
    store.append_history(item, result, datetime.now(UTC))
    saved = json.loads(history.read_text(encoding="utf-8"))
    assert saved["items"][0]["message_id"] == "m1"
    assert saved["items"][0]["thread_id"] == "t1"
    with pytest.raises(StateError, match="歷史已存在"):
        store.append_history(item, result, datetime.now(UTC))


def test_pending_day_requires_reconcile(tmp_path, scenario_factory):
    store, _, _ = make_store(tmp_path)
    day = date(2026, 12, 2)
    item = scenario_factory(1)
    store.prepare_day(day, [item])
    store.set_status(day, item.stable_id, "uncertain", error="timeout")
    with pytest.raises(StateError, match="reconcile"):
        store.prepare_day(day, [item])


def test_corrupt_state_fails_closed(tmp_path):
    store, history, _ = make_store(tmp_path)
    history.write_text("not-json", encoding="utf-8")
    with pytest.raises(StateError, match="停止"):
        store.history()


def test_reconcile_delivered_also_adds_history(tmp_path, scenario_factory):
    store, _, _ = make_store(tmp_path)
    item = scenario_factory(1)
    day = date(2026, 12, 2)
    store.prepare_day(day, [item])
    store.set_status(day, item.stable_id, "uncertain", error="timeout")
    store.reconcile(
        day,
        item.stable_id,
        delivered=True,
        message_id="message-1",
        thread_id="thread-1",
    )
    assert store.history().items[0].stable_id == item.stable_id

