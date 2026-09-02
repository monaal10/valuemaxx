"""Persistence contracts for the things a PRODUCER makes: runs, cost events, raw records.

A repository ABC lives with the type it persists. ``Run`` and ``CostEvent`` are contract
types — the gateway produces them and the SDK's typed surface refers to them — so their
storage contracts belong here. The repositories for ``OutcomeEvent``,
``AttributionResult``, reconciliation and allocation persist BACKEND types and live in
:mod:`valuemaxx.domain.repositories`.

That division is what lets ``valuemaxx.capture`` be type-complete in the published wheel
without dragging the backend's model in behind it.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # These names appear only in abstract method annotations, which are never evaluated
    # at runtime (ABCs do not validate), so importing them lazily keeps the runtime
    # import graph minimal without breaking any type reference.
    from collections.abc import Sequence
    from datetime import datetime

    from valuemaxx.core.cost import CostEvent
    from valuemaxx.core.ids import RunId, TenantId
    from valuemaxx.core.run import Run


class RunRepository(ABC):
    """Persistence for :class:`~valuemaxx.core.run.Run` records."""

    @abstractmethod
    def upsert(self, tenant_id: TenantId, run: Run) -> None:
        """Insert or update a run (idempotent on run id)."""

    @abstractmethod
    def get(self, tenant_id: TenantId, run_id: RunId) -> Run | None:
        """Fetch a run by id within the tenant scope, or None."""

    @abstractmethod
    def list_by_entity(self, tenant_id: TenantId, entity_key: tuple[str, str]) -> Sequence[Run]:
        """List runs that carry the given entity key (for entity-match binding)."""


class CostEventRepository(ABC):
    """Persistence for :class:`~valuemaxx.core.cost.CostEvent` records (M7 upsert)."""

    @abstractmethod
    def upsert(self, tenant_id: TenantId, event: CostEvent) -> None:
        """Upsert-on-conflict by idempotency key so double-delivery never double-counts."""

    @abstractmethod
    def list_for_run(self, tenant_id: TenantId, run_id: RunId) -> Sequence[CostEvent]:
        """List all cost events for a run."""

    @abstractmethod
    def list_in_window(
        self, tenant_id: TenantId, start: datetime, end: datetime
    ) -> Sequence[CostEvent]:
        """List cost events whose occurred_at falls in [start, end)."""


class RawRecordRepository(ABC):
    """Persistence for raw record JSON (inference matching + replay, §9)."""

    @abstractmethod
    def put(
        self,
        tenant_id: TenantId,
        record_id: str,
        payload: object,
        entity_keys: frozenset[tuple[str, str]],
    ) -> None:
        """Store a raw record JSON payload with its entity keys."""

    def list_recent(self, tenant_id: TenantId, limit: int) -> Sequence[tuple[str, object]]:
        """The most recent ``(record_id, payload)`` pairs for the tenant, newest first.

        Concrete with an empty default rather than abstract: `get` alone cannot
        enumerate records, the replay path needs a sample, and an existing
        implementation must keep working. Callers already treat "nothing captured" as
        a real answer.
        """
        del tenant_id, limit
        return ()

    @abstractmethod
    def get(self, tenant_id: TenantId, record_id: str) -> object | None:
        """Fetch a raw record by id, or None."""

    @abstractmethod
    def erase_by_entity(self, tenant_id: TenantId, entity_key: tuple[str, str]) -> int:
        """Erase all raw records carrying an entity key (GDPR/CCPA erasure, H10).

        Returns the number of records erased.
        """


__all__ = ["CostEventRepository", "RawRecordRepository", "RunRepository"]
