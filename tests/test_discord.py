import json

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


CHANNEL_ID = "123456789012345678"


def forum_response(**overrides):
    data = {"id": CHANNEL_ID, "guild_id": "guild", "type": 15, "flags": 0,
            "available_tags": [{"id": "free", "name": "免費", "moderated": False},
                               {"id": "paid", "name": "付費", "moderated": False},
                               {"id": "coc", "name": "CoC 7th", "moderated": False}]}
    data.update(overrides)
    return httpx.Response(200, json=data)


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
        if request.method == "GET":
            return forum_response()
        seen["url"] = str(request.url)
        seen["authorization"] = request.headers["Authorization"]
        seen["body"] = request.read().decode("utf-8")
        return httpx.Response(201, json={"id": "thread-1", "message": {"id": "message-1"}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    result = DiscordForumBot("secret-token", "123456789012345678", DiscordConfig(), client).publish(
        scenario_factory(1, free=True)
    )
    assert seen["url"].endswith("/channels/123456789012345678/threads")
    assert seen["authorization"] == "Bot secret-token"
    assert '"name"' in seen["body"]
    assert '"message"' in seen["body"]
    assert json.loads(seen["body"])["applied_tags"] == ["free"]
    assert result.message_id == "message-1"
    assert result.thread_id == "thread-1"


def test_timeout_is_ambiguous_and_not_retried(scenario_factory):
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        if request.method == "GET":
            return forum_response()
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


@pytest.mark.parametrize("body", [b"not json", b"{}", b'{"id":"thread"}', b"null"])
def test_success_without_delivery_ids_remains_uncertain(body, scenario_factory):
    posts = []

    def handler(request):
        if request.method == "GET":
            return forum_response()
        posts.append(request)
        return httpx.Response(201, content=body)

    sender = DiscordForumBot("token", CHANNEL_ID, DiscordConfig(),
                             httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(AmbiguousDiscordError):
        sender.publish(scenario_factory(1))
    assert len(posts) == 1


def make_sender(response, config=None):
    return DiscordForumBot("secret-token", CHANNEL_ID, config or DiscordConfig(),
                           httpx.Client(transport=httpx.MockTransport(lambda request: response)))


def test_live_tags_use_verified_price_and_exact_system(scenario_factory):
    sender = make_sender(forum_response(flags=16))
    free = scenario_factory(1, free=True)
    free.system = "ＣｏＣ 7th"
    assert sender.payload(free)["applied_tags"] == ["free", "coc"]
    paid = scenario_factory(2, free=False)
    paid.tags = ["免費"]
    assert sender.payload(paid)["applied_tags"] == ["paid"]
    free.price_type = PriceType.PWYW_ZERO
    assert sender.payload(free)["applied_tags"] == ["free", "coc"]


@pytest.mark.parametrize("data", [{"type": 0}, {"id": "another-channel"}, {"guild_id": "other"}])
def test_wrong_channel_or_guild_is_rejected(data):
    sender = make_sender(forum_response(**data), DiscordConfig(guild_id="guild"))
    with pytest.raises(DiscordError):
        sender.inspect_forum()


def test_fixed_channel_cannot_be_overridden():
    with pytest.raises(DiscordError, match="固定論壇"):
        DiscordForumBot("token", CHANNEL_ID, DiscordConfig(forum_channel_id="999999999999999999"))


def test_required_unmatched_or_moderated_tags_stop_before_post(scenario_factory):
    for tags in ([], [{"id": "free", "name": "免費", "moderated": True}]):
        sender = make_sender(forum_response(flags=16, available_tags=tags))
        with pytest.raises(DiscordError, match="要求標籤"):
            sender.payload(scenario_factory(1, free=True))


def test_deleted_or_foreign_manual_tag_is_rejected(scenario_factory):
    sender = make_sender(forum_response(), DiscordConfig(default_tag_ids=["deleted"]))
    with pytest.raises(DiscordError, match="標籤已移除"):
        sender.payload(scenario_factory(1))


def test_ambiguous_names_are_not_guessed_and_tag_limit_is_five(scenario_factory):
    sender = make_sender(forum_response(flags=16, available_tags=[
        {"id": "a", "name": "免費"}, {"id": "b", "name": "免费"},
        {"id": "c", "name": "免費"}]))
    item = scenario_factory(1, free=True)
    assert sender.payload(item)["applied_tags"] == ["b"]
    sender = make_sender(forum_response(available_tags=[
        {"id": str(i), "name": str(i)} for i in range(5)
    ]), DiscordConfig(default_tag_ids=[str(i) for i in range(5)]))
    assert len(sender.payload(item)["applied_tags"]) == 5


def test_forum_read_failure_is_safe(scenario_factory):
    sender = make_sender(httpx.Response(403, json={"message": "Missing Access"}))
    with pytest.raises(DiscordError, match="無法讀取指定論壇"):
        sender.payload(scenario_factory(1))


def test_multiple_systems_share_existing_other_tag_without_duplicates(scenario_factory):
    sender = make_sender(forum_response(available_tags=[{"id": "other", "name": "其它系統"}]),
                         DiscordConfig(system_tag_ids={"Mörk Borg": "other", "Crackbrain": "other"}))
    item = scenario_factory(1)
    item.system = "Crackbrain / Mörk Borg"
    assert sender.payload(item)["applied_tags"] == ["other"]


def test_payload_shows_verified_price_and_acquisition_source(scenario_factory):
    from decimal import Decimal
    item = scenario_factory(1)
    item.price_amount = Decimal("400")
    item.currency = "JPY"
    fields = {field["name"]: field["value"] for field in build_payload(item, DiscordConfig())["embeds"][0]["fields"]}
    assert fields["價格"] == "付費｜JPY 400"
    assert fields["取得／購買"] == str(item.canonical_url)


@pytest.mark.parametrize("body", [b"not-json", b"null", b'{"retry_after":"invalid"}',
                                   b'{"retry_after":-1}', b'{"retry_after":"NaN"}', b'{"retry_after":120}'])
def test_malformed_or_long_rate_limit_does_not_become_unknown_delivery(body, scenario_factory, monkeypatch):
    calls = []
    monkeypatch.setattr("trpg_bot.discord.time.sleep", lambda seconds: pytest.fail("No unsafe delay"))

    def handler(request):
        if request.method == "GET":
            return forum_response()
        calls.append(request)
        return httpx.Response(429, content=body)

    sender = DiscordForumBot("token", CHANNEL_ID, DiscordConfig(),
                             httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(DiscordError) as error:
        sender.publish(scenario_factory(1))
    assert not isinstance(error.value, AmbiguousDiscordError)
    assert len(calls) == 1


def test_rate_limit_wait_is_not_shortened(scenario_factory, monkeypatch):
    waits, posts = [], []
    monkeypatch.setattr("trpg_bot.discord.time.sleep", waits.append)
    def handler(request):
        if request.method == "GET":
            return forum_response()
        posts.append(request)
        if len(posts) == 1:
            return httpx.Response(429, json={"retry_after": 20})
        return httpx.Response(201, json={"id": "t", "message": {"id": "m"}})
    sender = DiscordForumBot("token", CHANNEL_ID, DiscordConfig(),
                             httpx.Client(transport=httpx.MockTransport(handler)))
    assert sender.publish(scenario_factory(1)).thread_id == "t"
    assert waits == [20]
    assert len(posts) == 2


def test_long_embed_preserves_source_and_price_within_total_limit(scenario_factory):
    item = scenario_factory(1)
    item.author_original, item.system = "作" * 1024, "統" * 1024
    item.description_zh_tw = "介" * 4096
    item.canonical_url = "https://example.com/" + "x" * 800
    item.author_social_urls = ["https://example.com/" + "a" * 700]
    embed = build_payload(item, DiscordConfig())["embeds"][0]
    total = len(embed["title"]) + len(embed["description"]) + len(embed["footer"]["text"])
    total += sum(len(field["name"]) + len(field["value"]) for field in embed["fields"])
    assert total <= 6000
    assert all(len(field["value"]) <= 1024 for field in embed["fields"])
    assert next(field["value"] for field in embed["fields"] if field["name"] == "取得／購買") == str(item.canonical_url)


def test_source_url_too_long_is_rejected_before_creating_pending_state(scenario_factory):
    item = scenario_factory(1)
    item.canonical_url = "https://example.com/" + "x" * 1100
    with pytest.raises(DiscordError, match="欄位"):
        build_payload(item, DiscordConfig())

