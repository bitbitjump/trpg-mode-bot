from __future__ import annotations

from collections.abc import Iterable

from .models import Scenario


def ranking_key(item: Scenario) -> tuple[float, str]:
    return (-item.popularity_evidence.percentile, item.stable_id)


def select_scenarios(
    candidates: Iterable[Scenario], *, daily_count: int = 5, min_free: int = 2, max_paid: int = 3
) -> list[Scenario]:
    ordered = sorted(candidates, key=ranking_key)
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
    return sorted(chosen[:daily_count], key=ranking_key)
