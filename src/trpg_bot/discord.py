from __future__ import annotations

import re
import time
from typing import Any

import httpx

from .config import DiscordConfig
from .models import PriceType, PublishResult, Scenario
from .normalize import safe_title


class DiscordError(RuntimeError):
    pass


class AmbiguousDiscordError(DiscordError):
    """請求可能已送達；不得自動重送。"""


PRICE_LABELS = {
    PriceType.FREE: "免費",
    PriceType.PWYW_ZERO: "自由定價",
    PriceType.TEMPORARY_FREE: "限時免費",
    PriceType.PAID: "付費",
    PriceType.UNKNOWN: "價格未確認",
}


def applied_tags(item: Scenario, config: DiscordConfig) -> list[str]:
    tags = list(config.default_tag_ids)
    price_tag = config.price_tag_ids.get(item.price_type.value)
    system_tag = config.system_tag_ids.get(item.system or "")
    for value in (price_tag, system_tag):
        if value and value not in tags:
            tags.append(value)
    tags = tags[:5]
    if config.required_tags and not tags:
        raise DiscordError("論壇要求標籤，但 config.yaml 尚未設定任何標籤 ID")
    return tags


def build_payload(item: Scenario, config: DiscordConfig) -> dict[str, Any]:
    price = PRICE_LABELS[item.price_type]
    system = item.system or "未公開"
    translated_title = item.title_zh_tw or item.title_original
    title = safe_title(f"【{system}｜{price}】{translated_title}")
    description = (item.description_zh_tw or item.description_original)[:4096]
    fields = [
        {"name": "作者", "value": (item.author_original or "未公開")[:1024], "inline": True},
        {"name": "系統", "value": system[:1024], "inline": True},
        {"name": "價格", "value": price, "inline": True},
        {
            "name": "人氣依據",
            "value": (
                f"{item.popularity_evidence.ranking} 第 "
                f"{item.popularity_evidence.rank}/{item.popularity_evidence.total} 名"
            ),
            "inline": False,
        },
    ]
    embed: dict[str, Any] = {
        "title": safe_title(f"{translated_title}（{item.title_original}）", 256),
        "url": str(item.canonical_url),
        "description": description,
        "fields": fields,
        "footer": {"text": "資料以來源頁面為準；請支持原作者。"},
    }
    if item.image_urls:
        embed["image"] = {"url": str(item.image_urls[0])}
    return {
        "thread_name": title,
        "applied_tags": applied_tags(item, config),
        "allowed_mentions": {"parse": []},
        "embeds": [embed],
    }


class DiscordForumBot:
    def __init__(
        self,
        bot_token: str,
        forum_channel_id: str,
        config: DiscordConfig,
        client: httpx.Client | None = None,
    ) -> None:
        if not bot_token:
            raise DiscordError("缺少 DISCORD_BOT_TOKEN secret")
        if not re.fullmatch(r"\d{17,20}", forum_channel_id):
            raise DiscordError("DISCORD_FORUM_CHANNEL_ID 必須是 17 至 20 位數字")
        self.endpoint = f"https://discord.com/api/v10/channels/{forum_channel_id}/threads"
        self.bot_token = bot_token
        self.config = config
        self.client = client or httpx.Client(timeout=30)

    def publish(self, item: Scenario) -> PublishResult:
        preview = build_payload(item, self.config)
        payload = {
            "name": preview["thread_name"],
            "applied_tags": preview["applied_tags"],
            "message": {
                "allowed_mentions": preview["allowed_mentions"],
                "embeds": preview["embeds"],
            },
        }
        for attempt in range(3):
            try:
                response = self.client.post(
                    self.endpoint,
                    headers={"Authorization": f"Bot {self.bot_token}"},
                    json=payload,
                )
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                raise AmbiguousDiscordError(
                    "Discord 回應中斷，訊息可能已送達；請人工核對後 reconcile"
                ) from exc
            if response.status_code == 429 and attempt < 2:
                retry_after = float(response.json().get("retry_after", 1))
                time.sleep(min(max(retry_after, 0), 10))
                continue
            if 400 <= response.status_code < 500:
                raise DiscordError(
                    f"Discord 設定錯誤（HTTP {response.status_code}）：{response.text[:300]}"
                )
            if response.status_code >= 500:
                raise AmbiguousDiscordError(
                    f"Discord 伺服器錯誤（HTTP {response.status_code}），禁止盲目重送"
                )
            response.raise_for_status()
            data = response.json()
            thread_id = str(data.get("id", ""))
            message_id = str((data.get("message") or {}).get("id", ""))
            if not message_id or not thread_id:
                raise DiscordError("Discord 回應缺少 message id 或 forum thread id")
            return PublishResult(message_id=message_id, thread_id=thread_id)
        raise DiscordError("Discord rate limit 重試次數已用盡")
