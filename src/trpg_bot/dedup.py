from __future__ import annotations

from collections.abc import Iterable

from .models import Scenario
from .normalize import normalize_text, normalize_url


def scenario_keys(item: Scenario) -> set[str]:
    keys = {
        f"id:{item.source}:{item.source_id}",
        f"url:{normalize_url(str(item.canonical_url))}",
    }
    if item.author_original and item.title_original:
        keys.add(
            f"work:{normalize_text(item.author_original)}:{normalize_text(item.title_original)}"
        )
    for url in item.alternate_urls:
        keys.add(f"url:{normalize_url(str(url))}")
    return keys


def deduplicate(candidates: Iterable[Scenario], historical_keys: set[str]) -> list[Scenario]:
    accepted: list[Scenario] = []
    seen = set(historical_keys)
    for item in candidates:
        keys = scenario_keys(item)
        if keys & seen:
            continue
        accepted.append(item)
        seen.update(keys)
    return accepted
