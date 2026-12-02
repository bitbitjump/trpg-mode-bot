from __future__ import annotations

from typing import Protocol

from ..models import Candidate, Scenario


class Source(Protocol):
    def discover(self, limit: int) -> list[Candidate]: ...

    def enrich(self, candidate: Candidate) -> Scenario | None: ...


class SourceError(RuntimeError):
    """來源無法可靠存取或解析。"""

