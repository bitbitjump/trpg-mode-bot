from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .config import AppConfig, load_config
from .dedup import deduplicate
from .discord import AmbiguousDiscordError, DiscordError, DiscordForumBot, build_payload
from .pipeline import Pipeline, PipelineReport
from .models import PriceType
from .ranking import select_scenarios, system_groups
from .sources import ItchSource
from .sources.booth import BoothSource
from .sources.dicecho import DicechoSource
from .sources.base import SourceError
from .state import GitStatePersistence, StateError, StateStore
from .translate import GeminiTranslator, IdentityTranslator, NllbTranslator


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="trpg-mode-bot｜TRPG 每日劇本推薦")
    root.add_argument("--config", default="config.yaml")
    mode = root.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="產生預覽，不發送、不改正式歷史")
    mode.add_argument("--publish", action="store_true", help="正式發布至 Discord 論壇")
    root.add_argument("--date", help="dry-run 測試日期（YYYY-MM-DD）")
    sub = root.add_subparsers(dest="command")
    sub.add_parser("validate-sources", help="只驗證真實來源是否可解析")
    sub.add_parser("inspect-discord", help="只讀取固定論壇與既有標籤，不發送")
    reconcile = sub.add_parser("reconcile", help="人工處理 pending/uncertain 項目")
    reconcile.add_argument("--date", required=True)
    reconcile.add_argument("--stable-id", required=True)
    group = reconcile.add_mutually_exclusive_group(required=True)
    group.add_argument("--delivered", action="store_true")
    group.add_argument("--not-delivered", action="store_true")
    reconcile.add_argument("--message-id")
    reconcile.add_argument("--thread-id")
    return root


def make_translator(config: AppConfig):
    if config.translation.backend == "identity":
        return IdentityTranslator()
    if config.translation.backend == "gemini":
        return GeminiTranslator(
            os.environ.get("GEMINI_API_KEY", ""),
            config.translation.model,
        )
    return NllbTranslator(config.translation.model, config.translation.revision)


def make_sources(config: AppConfig):
    sources = []
    if config.sources.dicecho and config.sources.dicecho.enabled:
        sources.append(DicechoSource(config.sources.dicecho))
    if config.sources.booth and config.sources.booth.enabled:
        sources.append(BoothSource(config.sources.booth))
    if config.sources.itch.enabled:
        sources.append(ItchSource(config.sources.itch))
    return sources


def write_preview(
    report: PipelineReport, config: AppConfig, sender: DiscordForumBot | None = None
) -> Path:
    target = Path("artifacts/preview.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    output = {
        "generated_at": datetime.now(UTC).isoformat(),
        "degraded": report.degraded,
        "counts": {
            "discovered": report.discovered,
            "enriched": report.enriched,
            "selected": len(report.selected),
            "free": sum(item.is_free for item in report.selected),
            "paid": sum(item.price_type == PriceType.PAID for item in report.selected),
            "unknown_price": sum(item.price_type == PriceType.UNKNOWN for item in report.selected),
        },
        "source_errors": report.source_errors,
        "systems": report.system_counts,
        "rejected": report.rejected,
        "forum_posts": [
            {
                "scenario": item.model_dump(mode="json"),
                "discord_payload": sender.payload(item) if sender else build_payload(item, config.discord),
            }
            for item in report.selected
        ],
    }
    target.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def append_step_summary(report: PipelineReport, preview: Path) -> None:
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary_path:
        return
    lines = [
        "## TRPG Bot dry-run",
        "",
        f"- 發現候選：{report.discovered}",
        f"- 可確認劇本：{report.enriched}",
        f"- 選取：{len(report.selected)}（免費 {sum(i.is_free for i in report.selected)}）",
        f"- 系統分布：{json.dumps(report.system_counts.get('selected', {}), ensure_ascii=False)}",
        f"- 預覽檔：`{preview}`",
        f"- 狀態：{'未達配額' if report.degraded else '配額已滿足'}",
    ]
    with Path(summary_path).open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def validate_sources(config: AppConfig) -> int:
    failures = 0
    for source in make_sources(config):
        try:
            candidates = source.discover(config.max_candidates)
        except SourceError as exc:
            failures += 1
            print(f"[失敗] {source.name}: {exc}", file=sys.stderr)
            continue
        scenarios = []
        enrich_errors = []
        checked = 0
        for candidate in candidates:
            checked += 1
            try:
                scenario = source.enrich(candidate)
            except SourceError as exc:
                enrich_errors.append(str(exc))
                continue
            if scenario is not None:
                scenarios.append(scenario)
            if len(scenarios) >= config.daily_count and sum(item.is_free for item in scenarios) >= config.min_free:
                break
        free_count = sum(item.is_free for item in scenarios)
        if len(scenarios) < config.daily_count or free_count < config.min_free:
            failures += 1
            detail = enrich_errors[0] if enrich_errors else "候選全被分類或圖片規則排除"
            print(
                f"[失敗] {source.name}: RSS {len(candidates)} 筆；確認 {len(scenarios)} 本、"
                f"免費 {free_count} 本，未達 {config.daily_count} 本且至少 {config.min_free} 本免費：{detail}",
                file=sys.stderr,
            )
            continue
        print(
            f"[成功] {source.name}: RSS {len(candidates)} 筆；"
            f"檢查 {checked} 筆後實際確認 {len(scenarios)} 本劇本（免費 {free_count} 本）"
        )
    return 1 if failures else 0


def run_pipeline(config: AppConfig, store: StateStore) -> PipelineReport:
    pipeline = Pipeline(
        config=config,
        sources=make_sources(config),
        translator=make_translator(config),
        historical_keys=store.historical_keys(),
    )
    return pipeline.run()


def publish(
    report: PipelineReport, config: AppConfig, store: StateStore, day: date,
    sender: DiscordForumBot | None = None,
) -> int:
    if not config.publishing.enabled:
        raise RuntimeError("config.yaml 的 publishing.enabled 尚未開啟")
    store.assert_resolved()
    daily_document = store.daily()
    existing = daily_document.dates.get(day.isoformat())
    if existing:
        if any(item.status in {"pending", "uncertain"} for item in existing.items):
            raise RuntimeError("當日有 pending/uncertain 項目，必須先 reconcile")
        sent_count = sum(item.status == "sent" for item in existing.items)
        sent_free = sum(item.status == "sent" and item.is_free for item in existing.items)
    else:
        sent_count = 0
        sent_free = 0
    remaining = max(0, config.daily_count - sent_count)
    if remaining == 0:
        print("今天已完成發布，不會重複建立論壇貼文。")
        return 0
    needed_free = max(0, config.min_free - sent_free)
    system_counts = Counter(
        group for item in (existing.items if existing else []) if item.status == "sent"
        for group in system_groups(item.system, config.preferred_systems)
    )
    sent_ids = {item.stable_id for item in existing.items if item.status == "sent"} if existing else set()
    items_to_send = select_scenarios(
        deduplicate(
            [item for item in report.selected if item.stable_id not in sent_ids],
            store.historical_keys(),
        ),
        daily_count=remaining, min_free=needed_free,
        max_paid=max(0, config.max_paid - (sent_count - sent_free)),
        preferred_systems=config.preferred_systems, preferred_sources=config.preferred_sources,
        max_per_system=config.max_per_system, system_counts=system_counts,
    )
    if sent_free + sum(item.is_free for item in items_to_send) < config.min_free:
        raise RuntimeError("候選不足以滿足免費配額，停止正式發布")
    if not items_to_send:
        print("沒有合格的新劇本，今天不發送。")
        return 2
    # Complete the free quota first, even when a paid work ranks higher by system.
    items_to_send.sort(key=lambda item: not item.is_free)
    sender = sender or DiscordForumBot(
        os.environ.get("DISCORD_BOT_TOKEN", ""),
        os.environ.get("DISCORD_FORUM_CHANNEL_ID") or config.discord.forum_channel_id,
        config.discord,
    )
    for item in items_to_send:
        sender.payload(item)  # Validate every tag before creating permanent pending state.
    git = GitStatePersistence(Path.cwd())
    store.prepare_day(day, items_to_send)
    git.commit_and_push(f"state: prepare {day.isoformat()} publish plan")

    for item in items_to_send:
        store.set_status(day, item.stable_id, "pending")
        git.commit_and_push(f"state: mark {item.stable_id} pending")
        try:
            result = sender.publish(item)
        except AmbiguousDiscordError as exc:
            store.set_status(day, item.stable_id, "uncertain", error=str(exc))
            git.commit_and_push(f"state: mark {item.stable_id} uncertain")
            raise
        except DiscordError as exc:
            # A definitive rejection (e.g. HTTP 403) did not create a thread.
            store.set_status(day, item.stable_id, "failed", error=str(exc))
            git.commit_and_push(f"state: record {item.stable_id} rejected")
            raise
        store.set_status(day, item.stable_id, "sent", result=result)
        store.append_history(item, result, datetime.now(UTC))
        git.commit_and_push(f"state: record {item.stable_id} sent")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        config = load_config(args.config)
        store = StateStore(Path("data/history.json"), Path("data/daily_state.json"))
        if args.command == "validate-sources":
            return validate_sources(config)
        if args.command == "reconcile":
            store.reconcile(
                date.fromisoformat(args.date),
                args.stable_id,
                delivered=args.delivered,
                message_id=args.message_id,
                thread_id=args.thread_id,
            )
            print("reconcile 已更新本機狀態；請檢查後提交並推送。")
            return 0
        if args.publish and args.date:
            raise RuntimeError("--date 僅可用於 dry-run")
        if args.publish:
            # Fail before source crawling and translation when recovery is required.
            store.assert_resolved()
            store.history()
            day = datetime.now(ZoneInfo(config.timezone)).date()
            record = store.daily().dates.get(day.isoformat())
            if record and sum(item.status == "sent" for item in record.items) >= config.daily_count:
                print("今天已達發布上限，不會抓取來源、翻譯或重複建立貼文。")
                return 0

        sender = None
        if args.command == "inspect-discord" or args.publish or os.environ.get("DISCORD_BOT_TOKEN"):
            sender = DiscordForumBot(
                os.environ.get("DISCORD_BOT_TOKEN", ""),
                os.environ.get("DISCORD_FORUM_CHANNEL_ID") or config.discord.forum_channel_id,
                config.discord,
            )
            forum = sender.inspect_forum()
            if args.command == "inspect-discord":
                print(json.dumps({key: forum.get(key) for key in
                                  ("id", "guild_id", "name", "type", "flags", "available_tags")},
                                 ensure_ascii=False, indent=2))
                return 0
        report = run_pipeline(config, store)
        preview = write_preview(report, config, sender)
        append_step_summary(report, preview)
        print(f"預覽已寫入 {preview}")
        print(
            f"候選 {report.discovered}；確認 {report.enriched}；選取 {len(report.selected)}；"
            f"免費 {sum(item.is_free for item in report.selected)}"
        )
        if args.publish:
            day = datetime.now(ZoneInfo(config.timezone)).date()
            return publish(report, config, store, day, sender)
        return 2 if report.degraded else 0
    except (RuntimeError, StateError, ValueError) as exc:
        print(f"錯誤：{exc}", file=sys.stderr)
        if summary_path := os.environ.get("GITHUB_STEP_SUMMARY"):
            with Path(summary_path).open("a", encoding="utf-8") as handle:
                handle.write(f"\n## 發布已停止\n\n{exc}\n\n"
                             "請核對執行日誌與狀態；可能已送達的項目不可直接重送。\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
