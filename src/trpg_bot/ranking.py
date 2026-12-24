from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping

from .models import Scenario


def ranking_key(item: Scenario, preferred_systems=(), preferred_sources=()) -> tuple:
    systems = (item.system or "").split(" / ")
    system_priority = min((preferred_systems.index(system) for system in systems
                           if system in preferred_systems), default=len(preferred_systems))
    source_priority = (preferred_sources.index(item.source) if item.source in preferred_sources
                       else len(preferred_sources))
    return (system_priority, source_priority, -item.popularity_evidence.percentile, item.stable_id)


def system_groups(system: str | None, preferred_systems=()) -> tuple[str, ...]:
    names = tuple(dict.fromkeys(name.strip() for name in (system or "").split(" / ") if name.strip()))
    # All systems sharing the forum's Other tag use one bucket. Multi-system works
    # consume a slot in each supported system, rather than bypassing the cap.
    return tuple(name for name in names if not preferred_systems or name in preferred_systems) or ("Other",)


def select_scenarios(
    candidates: Iterable[Scenario], *, daily_count: int = 5, min_free: int = 2, max_paid: int = 3,
    preferred_systems=(), preferred_sources=(),
    max_per_system: int | None = None, system_counts: Mapping[str, int] | None = None,
) -> list[Scenario]:
    def key(item):
        return ranking_key(item, preferred_systems, preferred_sources)
    ordered = sorted(candidates, key=key)
    counts = Counter(system_counts or {})
    chosen: list[Scenario] = []
    chosen_ids: set[str] = set()

    def eligible(item):
        return item.stable_id not in chosen_ids and (
            max_per_system is None or all(
                counts[group] < max_per_system for group in system_groups(item.system, preferred_systems)
            )
        )

    def balanced_key(item):
        if max_per_system is None:
            return key(item)
        groups = system_groups(item.system, preferred_systems)
        supported = not preferred_systems or any(group in preferred_systems for group in groups)
        return (not supported, max(counts[group] for group in groups), *key(item))

    def take(pool):
        item = min(pool, key=balanced_key)
        chosen.append(item)
        chosen_ids.add(item.stable_id)
        counts.update(system_groups(item.system, preferred_systems))

    while len(chosen) < min(min_free, daily_count):
        free = [item for item in ordered if item.is_free and eligible(item)]
        if not free:
            break
        take(free)
    while len(chosen) < daily_count:
        paid_count = sum(not item.is_free for item in chosen)
        remaining = [item for item in ordered if eligible(item) and (item.is_free or paid_count < max_paid)]
        if not remaining:
            break
        take(remaining)
    return sorted(chosen, key=key)
