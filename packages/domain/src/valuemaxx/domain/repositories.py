"""Repository ABCs — the storage port, with structural tenant scoping (§3.2).

Every abstract method takes ``tenant_id: TenantId`` as its **mandatory first
parameter** (after ``self``). There is no API to query without a tenant scope, so
isolation is structural, not disciplinary (asserted by ``test_every_repo_method_
tenant_id_first`` and the ``tenant_scoping`` conformance rule).

The :class:`ReconciliationRepository` is **append-only** by design: it exposes
``append`` and ``list_for_match_key`` and has no update/mutate path, because
reconciliation is an additive ``ReconciliationRecord`` and never an UPDATE to the
estimate (§5.3).

The C3 interfaces named at this task (``OutcomesPredicateValidator``,
``SignalClassMapper``, ``ReviewQueue``) get their full bodies at G1; minimal
stubs live here so downstream type references resolve.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

# The producer-side contracts (runs, cost events, raw records) are NOT re-exported here.
# One type, one home: a name reachable from both packages gives the next edit two import
# sites and no reason to prefer either. Import those from valuemaxx.core.repositories.

if TYPE_CHECKING:
    # These names appear only in abstract method annotations, which are never
    # evaluated at runtime (ABCs do not validate), so importing them lazily keeps
    # the runtime import graph minimal without breaking any type reference.
    from collections.abc import Sequence
    from datetime import datetime

    from valuemaxx.core.ids import OutcomeEventId, RunId, TenantId
    from valuemaxx.domain.allocation import AllocatedRollup
    from valuemaxx.domain.attribution import AttributionResult
    from valuemaxx.domain.outcome import OutcomeEvent
    from valuemaxx.domain.reconciliation import DriftAlert, ReconciliationRecord


class OutcomeEventRepository(ABC):
    """Persistence for :class:`~valuemaxx.domain.outcome.OutcomeEvent` records."""

    @abstractmethod
    def upsert(self, tenant_id: TenantId, event: OutcomeEvent) -> None:
        """Upsert-on-conflict by idempotency key."""

    @abstractmethod
    def get(self, tenant_id: TenantId, outcome_id: OutcomeEventId) -> OutcomeEvent | None:
        """Fetch an outcome by id within the tenant scope, or None."""

    @abstractmethod
    def retract(self, tenant_id: TenantId, outcome_id: OutcomeEventId) -> None:
        """Flip a confirmed outcome to retracted (confirmed->retracted only, H8)."""

    @abstractmethod
    def list_unbound(self, tenant_id: TenantId) -> Sequence[OutcomeEvent]:
        """List outcomes not yet bound to a run (the attribution work queue)."""

    def list_in_window(
        self, tenant_id: TenantId, start: datetime, end: datetime
    ) -> Sequence[OutcomeEvent]:
        """List outcomes in the half-open window [start, end).

        Deliberately CONCRETE with an empty default rather than abstract: an
        implementation that predates this method keeps working, and the callers
        (the metrics denominator, the eval case set) treat "no outcomes" as a
        real answer they already handle. A hard abstract would break every
        existing repository to add a read.
        """
        del tenant_id, start, end
        return ()


class AttributionResultRepository(ABC):
    """Persistence for :class:`~valuemaxx.domain.attribution.AttributionResult` records."""

    @abstractmethod
    def upsert(self, tenant_id: TenantId, result: AttributionResult) -> None:
        """Insert or update an attribution result."""

    @abstractmethod
    def get_for_outcome(
        self, tenant_id: TenantId, outcome_id: OutcomeEventId
    ) -> AttributionResult | None:
        """Fetch the attribution result for an outcome, or None."""


class ReconciliationRepository(ABC):
    """Append-only persistence for :class:`~valuemaxx.domain.reconciliation.ReconciliationRecord`.

    There is deliberately NO update/mutate/replace method: reconciliation is
    additive and never an UPDATE to an estimate (§5.3).
    """

    @abstractmethod
    def append(self, tenant_id: TenantId, record: ReconciliationRecord) -> None:
        """Append a reconciliation record (additive; never updates an estimate)."""

    @abstractmethod
    def list_for_match_key(
        self, tenant_id: TenantId, match_key: tuple[str, str, str, str, str]
    ) -> Sequence[ReconciliationRecord]:
        """List all reconciliation records for a match key."""

    @abstractmethod
    def list_drift_alerts(self, tenant_id: TenantId) -> Sequence[DriftAlert]:
        """List the open >10% drift alerts for the tenant (§5.3)."""


class AllocationRepository(ABC):
    """Persistence for allocated-line records keyed by run."""

    @abstractmethod
    def upsert_lines(
        self,
        tenant_id: TenantId,
        run_id: RunId,
        lines: Sequence[object],
    ) -> None:
        """Replace the allocation lines for a run (the line model lands at G2-ALLOC)."""

    @abstractmethod
    def list_for_run(self, tenant_id: TenantId, run_id: RunId) -> Sequence[object]:
        """List the allocation lines for a run."""

    @abstractmethod
    def get_rollup(self, tenant_id: TenantId, run_id: RunId) -> AllocatedRollup | None:
        """Fetch the allocation rollup for a run (carries pct_unallocated + H7), or None."""


class ReviewQueue(ABC):
    """The review queue for candidate/likely bindings (advisory, never billing-grade)."""

    @abstractmethod
    def enqueue(self, tenant_id: TenantId, item: object) -> None:
        """Enqueue a review item (a candidate/likely binding awaiting human review)."""

    @abstractmethod
    def list_pending(self, tenant_id: TenantId) -> Sequence[object]:
        """List the pending review items for the tenant."""


__all__ = [
    "AllocationRepository",
    "AttributionResultRepository",
    "OutcomeEventRepository",
    "ReconciliationRepository",
    "ReviewQueue",
]
