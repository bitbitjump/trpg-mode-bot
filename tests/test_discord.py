from datetime import UTC, datetime

import httpx
import pytest

from trpg_bot.config import DiscordConfig
from trpg_bot.discord import (
    AmbiguousDiscordError,
    DiscordError,
    DiscordForumBot,
    build_payload,
)
from trpg_bot.models import PriceType


def test_payload_creates_distinct_forum_thread_and_disables_mentions(scenario_factory):
    item = scenario_factory(1, free=True)
    item.system = "CoC 7th"
    config = DiscordConfig(
        required_tags=True,
        default_tag_ids=["100"],
        price_tag_ids={PriceType.FREE.value: "200"},
        system_tag_ids={"CoC 7th": "300"},
    )
    payload = build_payload(item, config)
    assert payload["thread_name"].startswith("【CoC 7th｜免費】")
    assert payload["applied_tags"] == ["100", "200", "300"]
    assert payload["allowed_mentions"] == {"parse": []}
    assert "thread_id" not in payload


def test_required_tags_fail_closed(scenario_factory):
    with pytest.raises(DiscordError, match="標籤"):
        build_payload(scenario_factory(1), DiscordConfig(required_tags=True))


def test_bot_creates_forum_thread_and_saves_ids(scenario_factory):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["authorization"] = request.headers["Authorization"]
        seen["body"] = request.read().decode("utf-8")
        return httpx.Response(201, json={"id": "thread-1", "message": {"id": "message-1"}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    result = DiscordForumBot("secret-token", "123456789012345678", DiscordConfig(), client).publish(
        scenario_factory(1)
    )
    assert seen["url"].endswith("/channels/123456789012345678/threads")
    assert seen["authorization"] == "Bot secret-token"
    assert '"name"' in seen["body"]
    assert '"message"' in seen["body"]
    assert result.message_id == "message-1"
    assert result.thread_id == "thread-1"


def test_timeout_is_ambiguous_and_not_retried(scenario_factory):
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("unknown", request=request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(AmbiguousDiscordError):
        DiscordForumBot("secret-token", "123456789012345678", DiscordConfig(), client).publish(
            scenario_factory(1)
        )
    assert calls == 1


def test_bot_credentials_fail_closed():
    with pytest.raises(DiscordError, match="DISCORD_BOT_TOKEN"):
        DiscordForumBot("", "123456789012345678", DiscordConfig())
    with pytest.raises(DiscordError, match="DISCORD_FORUM_CHANNEL_ID"):
        DiscordForumBot("secret-token", "not-a-channel", DiscordConfig())

