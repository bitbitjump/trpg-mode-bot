from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from .dedup import scenario_keys
from .models import PublishResult, Scenario


class StateError(RuntimeError):
    pass


class HistoryItem(BaseModel):
    stable_id: str
    keys: list[str]
    title_original: str
    author_original: str | None
    canonical_url: str
    shared_at: datetime
    message_id: str
    thread_id: str


class HistoryDocument(BaseModel):
    schema_version: Literal[1] = 1
    items: list[HistoryItem] = Field(default_factory=list)


class DailyItem(BaseModel):
    stable_id: str
    title: str
    author_original: str | None = None
    canonical_url: str
    keys: list[str]
    is_free: bool
    system: str | None = None
    status: Literal["planned", "pending", "sent", "failed", "uncertain"] = "planned"
    message_id: str | None = None
    thread_id: str | None = None
    error: str | None = None


class DailyRecord(BaseModel):
    planned_count: int
    free_count: int
    items: list[DailyItem]


class DailyStateDocument(BaseModel):
    schema_version: Literal[1] = 1
    dates: dict[str, DailyRecord] = Field(default_factory=dict)


def _read_json(path: Path, model_type):
    try:
        return model_type.model_validate_json(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValidationError, json.JSONDecodeError) as exc:
        raise StateError(f"狀態檔無法安全讀取，已停止：{path}: {exc}") from exc


def _atomic_write(path: Path, model: BaseModel) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(model.model_dump_json(indent=2))
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


class StateStore:
    def __init__(self, history_path: Path, daily_path: Path) -> None:
        self.history_path = history_path
        self.daily_path = daily_path

    def history(self) -> HistoryDocument:
        return _read_json(self.history_path, HistoryDocument)

    def daily(self) -> DailyStateDocument:
        return _read_json(self.daily_path, DailyStateDocument)

    def historical_keys(self) -> set[str]:
        keys = {key for item in self.history().items for key in item.keys}
        keys.update(
            key for record in self.daily().dates.values() for item in record.items
            if item.status in {"pending", "uncertain", "sent"} for key in item.keys
        )
        return keys

    def prepare_day(self, day: date, items: list[Scenario]) -> DailyRecord:
        self.assert_resolved()
        document = self.daily()
        key = day.isoformat()
        updates = {
            item.stable_id: DailyItem(
                stable_id=item.stable_id, title=item.title_original,
                author_original=item.author_original, canonical_url=str(item.canonical_url),
                keys=sorted(scenario_keys(item)), is_free=item.is_free, system=item.system,
            ) for item in items
        }
        existing = document.dates.get(key)
        if existing:
            known = {item.stable_id for item in existing.items}
            existing.items = [
                item if item.status == "sent" else updates.get(item.stable_id, item)
                for item in existing.items
            ]
            existing.items.extend(item for stable_id, item in updates.items() if stable_id not in known)
            existing.planned_count = len(existing.items)
            existing.free_count = sum(item.is_free for item in existing.items)
            _atomic_write(self.daily_path, document)
            return existing
        record = DailyRecord(
            planned_count=len(updates),
            free_count=sum(item.is_free for item in updates.values()),
            items=list(updates.values()),
        )
        document.dates[key] = record
        _atomic_write(self.daily_path, document)
        return record

    def assert_resolved(self) -> None:
        unresolved = [
            f"{day} {item.stable_id}（{item.title}，{item.status}）"
            for day, record in self.daily().dates.items()
            for item in record.items if item.status in {"pending", "uncertain"}
        ]
        if unresolved:
            raise StateError(
                "存在尚未確認送達的項目，跨日也必須先 reconcile；禁止自動重送："
                + "；".join(unresolved)
            )

    def set_status(
        self,
        day: date,
        stable_id: str,
        status: Literal["pending", "sent", "failed", "uncertain"],
        *,
        result: PublishResult | None = None,
        error: str | None = None,
    ) -> None:
        document = self.daily()
        record = document.dates.get(day.isoformat())
        if not record:
            raise StateError("當日尚未建立發布計畫")
        target = next((item for item in record.items if item.stable_id == stable_id), None)
        if not target:
            raise StateError(f"發布計畫中找不到 {stable_id}")
        if target.status == "sent" and (
            status != "sent" or result is None
            or (result.message_id, result.thread_id) != (target.message_id, target.thread_id)
        ):
            raise StateError("已送達紀錄不可撤銷或更換貼文 ID")
        if status == "sent" and (not result or not result.message_id or not result.thread_id):
            raise StateError("標記已送達時必須提供 message ID 與 thread ID")
        target.status = status
        target.error = error
        if result:
            target.message_id = result.message_id
            target.thread_id = result.thread_id
        _atomic_write(self.daily_path, document)

    def append_history(self, item: Scenario, result: PublishResult, shared_at: datetime) -> None:
        document = self.history()
        if any(existing.stable_id == item.stable_id for existing in document.items):
            raise StateError(f"歷史已存在 {item.stable_id}，拒絕重複寫入")
        document.items.append(
            HistoryItem(
                stable_id=item.stable_id,
                keys=sorted(scenario_keys(item)),
                title_original=item.title_original,
                author_original=item.author_original,
                canonical_url=str(item.canonical_url),
                shared_at=shared_at,
                message_id=result.message_id,
                thread_id=result.thread_id,
            )
        )
        _atomic_write(self.history_path, document)

    def reconcile(
        self,
        day: date,
        stable_id: str,
        *,
        delivered: bool,
        message_id: str | None = None,
        thread_id: str | None = None,
    ) -> None:
        if delivered and (not message_id or not thread_id):
            raise StateError("標記已送達時必須提供 message ID 與 thread ID")
        # Also protect a delivery saved in history if the daily write was interrupted.
        confirmed = next((item for item in self.history().items if item.stable_id == stable_id), None)
        if confirmed and (not delivered or (message_id, thread_id) != (confirmed.message_id, confirmed.thread_id)):
            raise StateError("永久歷史中已送達的紀錄不可撤銷或更換貼文 ID")
        result = (
            PublishResult(message_id=message_id or "", thread_id=thread_id or "")
            if delivered
            else None
        )
        self.set_status(
            day,
            stable_id,
            "sent" if delivered else "failed",
            result=result,
            error=None if delivered else "人工確認未送達，可重新規劃",
        )
        if delivered:
            daily_item = next(
                item
                for item in self.daily().dates[day.isoformat()].items
                if item.stable_id == stable_id
            )
            history = self.history()
            if not any(item.stable_id == stable_id for item in history.items):
                history.items.append(
                    HistoryItem(
                        stable_id=stable_id,
                        keys=daily_item.keys,
                        title_original=daily_item.title,
                        author_original=daily_item.author_original,
                        canonical_url=daily_item.canonical_url,
                        shared_at=datetime.now().astimezone(),
                        message_id=message_id or "",
                        thread_id=thread_id or "",
                    )
                )
                _atomic_write(self.history_path, history)


class GitStatePersistence:
    def __init__(self, repository: Path) -> None:
        self.repository = repository

    def _git(self, *args: str) -> subprocess.CompletedProcess[str]:
        try:
            return subprocess.run(
                ["git", *args],
                cwd=self.repository,
                text=True,
                capture_output=True,
                check=False,
                timeout=120,
            )
        except subprocess.TimeoutExpired:
            return subprocess.CompletedProcess(["git", *args], 124, "", "Git 指令逾時")

    def _checked(self, *args: str) -> str:
        process = self._git(*args)
        if process.returncode:
            raise StateError(
                f"狀態無法持久化（git {args[0]}）："
                f"{(process.stderr or process.stdout).strip()}"
            )
        return process.stdout.strip()

    def commit_and_push(self, message: str) -> None:
        self._checked("add", "data/history.json", "data/daily_state.json")
        # A clean index needs no commit, but the existing HEAD still needs to be durable.
        changed = self._git("diff", "--cached", "--quiet")
        if changed.returncode == 1:
            self._checked("commit", "-m", message)
        elif changed.returncode != 0:
            raise StateError("無法檢查待保存的 Git 狀態")
        checkpoint = self._checked("rev-parse", "HEAD")
        branch = self._checked("symbolic-ref", "--short", "HEAD")
        ref = f"refs/heads/{branch}"
        last_error = ""
        for attempt in range(3):
            pushed = self._git("push", "origin", f"HEAD:{ref}")
            if pushed.returncode == 0:
                return
            last_error = (pushed.stderr or pushed.stdout).strip()
            # A rejected/timeout response can arrive AFTER GitHub accepted the commit.
            # Check the server before retrying; never replay the Discord request.
            fetched = self._git("fetch", "--no-tags", "origin", ref)
            if fetched.returncode == 0:
                if self._git("merge-base", "--is-ancestor", checkpoint, "FETCH_HEAD").returncode == 0:
                    same_state = self._git(
                        "diff", "--quiet", checkpoint, "FETCH_HEAD", "--",
                        "data/history.json", "data/daily_state.json",
                    )
                    if same_state.returncode == 0:
                        return
                    raise StateError("遠端去重狀態已變更，停止發布；不可沿用本機舊狀態")
                if self._git("merge-base", "--is-ancestor", "FETCH_HEAD", checkpoint).returncode != 0:
                    raise StateError(
                        "遠端分支已有其他變更，停止發布；不自動合併或覆寫去重狀態。"
                        f"本機狀態 commit：{checkpoint}"
                    )
            if attempt < 2:
                time.sleep(2 ** (attempt + 1))
        raise StateError(f"狀態推送及遠端核對失敗，停止發布：{last_error}")
