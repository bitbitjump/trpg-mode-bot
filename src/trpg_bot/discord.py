from __future__ import annotations

import re
import math
import time
import unicodedata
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

PRICE_TAG_NAMES = {
    PriceType.FREE: ("免費", "免费", "free"),
    PriceType.PWYW_ZERO: ("自由定價", "自由定价", "pwyw", "免費", "免费", "free"),
    PriceType.TEMPORARY_FREE: ("限時免費", "限时免费", "免費", "免费", "free"),
    PriceType.PAID: ("付費", "付费", "收費", "收费", "paid"),
}


def tag_key(name: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", name).casefold() if c.isalnum())


def applied_tags(item: Scenario, config: DiscordConfig) -> list[str]:
    tags = list(config.default_tag_ids)
    price_tag = config.price_tag_ids.get(item.price_type.value)
    system_tags = [config.system_tag_ids.get(system) for system in (item.system or "").split(" / ")]
    for value in (price_tag, *system_tags):
        if value and value not in tags:
            tags.append(value)
    tags = tags[:5]
    if config.required_tags and not tags:
        raise DiscordError("論壇要求標籤，但 config.yaml 尚未設定任何標籤 ID")
    return tags


def build_payload(item: Scenario, config: DiscordConfig) -> dict[str, Any]:
    price = PRICE_LABELS[item.price_type]
    price_detail = price
    if item.price_amount is not None and item.currency:
        price_detail += f"｜{item.currency} {item.price_amount}"
    elif item.price_type == PriceType.PAID:
        price_detail += "｜金額請見來源頁面"
    elif item.price_type == PriceType.UNKNOWN:
        price_detail += "；請以來源頁面為準"
    system = item.system or "未公開"
    translated_title = item.title_zh_tw or item.title_original
    title = safe_title(f"【{system}｜{price}】{translated_title}")
    description = (item.description_zh_tw or item.description_original)[:4096]
    fields = [
        {"name": "作者" if item.author_original or not item.publisher_original else "發布者／店鋪",
         "value": (item.author_original or item.publisher_original or "未公開")[:1024], "inline": True},
        {"name": "系統", "value": system[:1024], "inline": True},
        {"name": "價格", "value": price_detail, "inline": True},
        {"name": "取得／購買", "value": str(item.canonical_url), "inline": False},
        {
            "name": "排序依據",
            "value": (
                f"{item.popularity_evidence.ranking} 第 "
                f"{item.popularity_evidence.rank}/{item.popularity_evidence.total} 名"
            ),
            "inline": False,
        },
    ]
    if item.author_social_urls:
        fields.append({"name": "作者公開社群", "value": "\n".join(
            str(url) for url in item.author_social_urls[:3])[:1024], "inline": False})
    embed: dict[str, Any] = {
        "title": safe_title(f"{translated_title}（{item.title_original}）", 256),
        "url": str(item.canonical_url),
        "description": description,
        "fields": fields,
        "footer": {"text": "資料以來源頁面為準；請支持原作者。"},
    }
    if any(len(field["name"]) > 256 or len(field["value"]) > 1024 for field in fields):
        # In particular, never shorten an acquisition URL into a broken link.
        raise DiscordError("Discord 資訊欄位超過長度限制，停止發送")
    overhead = len(embed["title"]) + len(embed["footer"]["text"]) + sum(
        len(field["name"]) + len(field["value"]) for field in fields
    )
    budget = min(4096, 6000 - overhead)
    if budget <= 0:
        raise DiscordError("Discord 資訊欄位合計超過長度限制，停止發送")
    embed["description"] = description[:budget]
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
        if config.forum_channel_id and forum_channel_id != config.forum_channel_id:
            raise DiscordError("環境變數頻道與固定論壇不同，停止發送")
        self.channel_id = forum_channel_id
        self.channel_url = f"https://discord.com/api/v10/channels/{forum_channel_id}"
        self.endpoint = f"https://discord.com/api/v10/channels/{forum_channel_id}/threads"
        self.bot_token = bot_token
        self.config = config
        self.client = client or httpx.Client(timeout=30)
        self.forum: dict[str, Any] | None = None

    def inspect_forum(self) -> dict[str, Any]:
        if self.forum is not None:
            return self.forum
        try:
            response = self.client.get(
                self.channel_url, headers={"Authorization": f"Bot {self.bot_token}"}
            )
            response.raise_for_status()
            forum = response.json()
        except httpx.HTTPStatusError as exc:
            raise DiscordError(
                f"無法讀取指定論壇（HTTP {exc.response.status_code}），"
                "請確認 Token 有效、Bot 已加入伺服器並有檢視頻道權限"
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise DiscordError("無法讀取指定論壇，請確認 Bot 已加入伺服器並有檢視頻道權限") from exc
        if str(forum.get("id")) != self.channel_id or forum.get("type") != 15:
            raise DiscordError("目標不是指定的 Discord 論壇頻道，停止發送")
        if self.config.guild_id and str(forum.get("guild_id")) != self.config.guild_id:
            raise DiscordError("論壇不屬於指定伺服器，停止發送")
        self.forum = forum
        return forum

    def payload(self, item: Scenario) -> dict[str, Any]:
        forum = self.inspect_forum()
        available = {str(tag["id"]): tag for tag in forum.get("available_tags", [])}
        resolved = self.config.model_copy(deep=True)
        resolved.required_tags = False
        tags = applied_tags(item, resolved)
        for tag_id in tags:
            if tag_id not in available or available[tag_id].get("moderated"):
                raise DiscordError("設定的標籤已移除、不屬於此論壇，或僅供管理員使用")
        if self.config.auto_tags:
            names: dict[str, list[str]] = {}
            for tag_id, tag in available.items():
                if not tag.get("moderated"):
                    names.setdefault(tag_key(tag["name"]), []).append(tag_id)
            # Exact normalized matches only; no guessing from descriptions or partial names.
            price_names = PRICE_TAG_NAMES.get(item.price_type, ())
            candidates: list[str] = []
            if not self.config.price_tag_ids.get(item.price_type.value):
                for name in price_names:
                    matches = names.get(tag_key(name), [])
                    if len(matches) == 1:
                        candidates.append(matches[0])
                        break
            for system in (item.system or "").split(" / "):
                if system and not self.config.system_tag_ids.get(system):
                    matches = names.get(tag_key(system), [])
                    if len(matches) == 1:
                        candidates.append(matches[0])
            # Source tags must not override the verified price or system classifications.
            for tag_id in candidates:
                if tag_id not in tags:
                    tags.append(tag_id)
        tags = tags[:5]
        if (self.config.required_tags or int(forum.get("flags", 0)) & 16) and not tags:
            raise DiscordError("此論壇要求標籤，但劇本沒有可確認的對應標籤，停止發送")
        resolved.default_tag_ids = tags
        resolved.price_tag_ids = {}
        resolved.system_tag_ids = {}
        return build_payload(item, resolved)

    def publish(self, item: Scenario) -> PublishResult:
        preview = self.payload(item)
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
            except httpx.RequestError as exc:
                raise AmbiguousDiscordError(
                    "Discord 回應中斷，訊息可能已送達；請人工核對後 reconcile"
                ) from exc
            if response.status_code == 429 and attempt < 2:
                try:
                    retry_after = float(response.json().get("retry_after", 1))
                except (ValueError, TypeError, AttributeError) as exc:
                    raise DiscordError("Discord 速率限制回應格式無效，本次請求未送達") from exc
                if not math.isfinite(retry_after) or not 0 <= retry_after <= 30:
                    raise DiscordError("Discord 速率限制等待值無效或超過 30 秒，停止本次發布")
                time.sleep(retry_after)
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
            try:
                data = response.json()
                thread_id = str(data.get("id") or "")
                message_id = str((data.get("message") or {}).get("id") or "")
            except (ValueError, AttributeError, TypeError) as exc:
                raise AmbiguousDiscordError("Discord 成功回應無法解析，禁止盲目重送") from exc
            if not message_id or not thread_id:
                raise AmbiguousDiscordError("Discord 回應缺少 message id 或 forum thread id，禁止盲目重送")
            return PublishResult(message_id=message_id, thread_id=thread_id)
        raise DiscordError("Discord rate limit 重試次數已用盡")
