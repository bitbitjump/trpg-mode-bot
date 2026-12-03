from __future__ import annotations

from collections.abc import Iterable

from .models import Scenario


def ranking_key(item: Scenario, preferred_systems=(), preferred_sources=()) -> tuple:
    systems = (item.system or "").split(" / ")
    system_priority = min((preferred_systems.index(system) for system in systems
                           if system in preferred_systems), default=len(preferred_systems))
    source_priority = (preferred_sources.index(item.source) if item.source in preferred_sources
                       else len(preferred_sources))
    return (system_priority, source_priority, -item.popularity_evidence.percentile, item.stable_id)


def select_scenarios(
    candidates: Iterable[Scenario], *, daily_count: int = 5, min_free: int = 2, max_paid: int = 3,
    preferred_systems=(), preferred_sources=(),
) -> list[Scenario]:
    def key(item):
        return ranking_key(item, preferred_systems, preferred_sources)
    ordered = sorted(candidates, key=key)
    free = [item for item in ordered if item.is_free]
    paid = [item for item in ordered if not item.is_free]

    chosen = free[:min_free]
    chosen_ids = {item.stable_id for item in chosen}
    remaining = [item for item in ordered if item.stable_id not in chosen_ids]
    paid_count = 0
    for item in remaining:
        if len(chosen) >= daily_count:
            break
        if not item.is_free:
            if paid_count >= max_paid:
                continue
            paid_count += 1
        chosen.append(item)

    if len(free) < min_free:
        chosen = free + paid[:max_paid]
    return sorted(chosen[:daily_count], key=key)
