"""The metric executor — run a compiled plan against injected repo ABCs.

:class:`MetricExecutor` reads cost events from the injected
:class:`~valuemaxx.core.CostEventRepository` over a :class:`MetricWindow`, applies
the plan's filters, groups by the plan's dimensions, and computes each cell's
numerator/denominator. The denominator honours the H8 honesty rules via
:func:`~valuemaxx.metrics.propagation.denominator_outcomes`: a billing-grade
denominator (``verified_outcome_count``) counts only confirmed outcomes bound at
an exact/deterministic tier; advisory and retracted outcomes are excluded but
counted, and any retraction sets ``requires_reemit`` so the metric is re-emitted
annotated rather than silently left (§3.1 H8).

The executor takes the candidate outcomes as an explicit sequence (the caller
fetches them within the tenant scope) — the core ``OutcomeEventRepository`` ABC is
keyed by id/binding, not by an arbitrary window, so passing the bound set keeps
the executor honest and store-agnostic.

Cost-by-agent grouping resolves each cost event's ``run_id`` to its
``Run.agent_name`` through the injected :class:`~valuemaxx.core.RunRepository` (a
``CostEvent`` carries no agent — the agent association lives on the ``Run``). A cost
event whose run is missing or whose run has no agent buckets under ``"unknown"`` so
the dimension is never silently dropped (the grouping is honest about what it could
not resolve rather than collapsing into one ungrouped total).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType
from typing import TYPE_CHECKING

from valuemaxx.core import BindingTier, SignalClass
from valuemaxx.domain import RollupConfidence
from valuemaxx.domain.alias import EntityAlias, resolve_aliases
from valuemaxx.metrics.grammar import (
    Dimension,
    Measure,
    entity_dimension_name,
)
from valuemaxx.metrics.propagation import (
    denominator_outcomes,
    is_billing_grade,
    propagate_causal_evidence,
)
from valuemaxx.metrics.schemas import MetricCell, MetricResult

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence
    from datetime import datetime

    from valuemaxx.core import CostEvent, RunId, TenantId
    from valuemaxx.core.repositories import CostEventRepository, RunRepository
    from valuemaxx.domain import OutcomeEvent, OutcomeEventRepository
    from valuemaxx.metrics.compiler import QueryPlan
    from valuemaxx.metrics.propagation import DenominatorBreakdown

# The agent-dimension bucket for a cost event whose run is missing or carries no
# agent: the grouping surfaces what it could not resolve rather than dropping it.
_UNKNOWN_AGENT = "unknown"

# The dimensions resolved from a CostEvent (directly, or via the run join for
# agent_name) vs. from an OutcomeEvent. Every grammar Dimension MUST be handled by
# one side — :func:`handled_dimensions` exposes the union so the executor↔grammar
# parity guard test asserts no dimension the DSL accepts is silently dropped by the
# executor (ratchet §5a).
_COST_DIMENSIONS: frozenset[Dimension] = frozenset(
    {
        Dimension.PROVIDER,
        Dimension.MODEL,
        Dimension.AGENT_NAME,
        Dimension.CALL_SITE_ID,
        Dimension.TENANT,
    }
)
_OUTCOME_DIMENSIONS: frozenset[Dimension] = frozenset({Dimension.OUTCOME_NAME})

_PARTITIONING_DIMENSIONS: frozenset[Dimension] = frozenset(
    {Dimension.PROVIDER, Dimension.MODEL, Dimension.AGENT_NAME, Dimension.CALL_SITE_ID}
)
"""Dimensions that cut spend into subsets a whole outcome cannot belong to.

``tenant`` is excluded: a query is already scoped to one tenant, so that grouping
yields a single cell containing all of it. Time buckets are excluded too — an
outcome keys ITSELF by its run's bucket, so it already lands in exactly one, and
restricting it further would drop an outcome whose run predates the window instead
of placing it as honestly as we can.
"""

_UNASSIGNED = "unassigned"
_UNASSIGNED_CALL_SITE = _UNASSIGNED
"""The bucket for spend that names no call site — visible, never dropped."""

_TIME_DIMENSIONS: frozenset[Dimension] = frozenset({Dimension.DAY, Dimension.WEEK, Dimension.MONTH})
"""Buckets that apply to BOTH sides of the join.

They are the one kind of dimension a cost event and an outcome must agree on, and
the value they agree on is the time of the RUN — see :func:`_bucket_of` and
:func:`_run_buckets`."""


def _bucket_label(dimension: Dimension, moment: datetime) -> str:
    """The bucket a moment falls in, as a sortable label.

    ISO week, so a week starts on Monday. A week that started on Sunday would shift
    every point by a day against every other tool the reader has open.
    """
    if dimension is Dimension.DAY:
        return moment.strftime("%Y-%m-%d")
    if dimension is Dimension.WEEK:
        year, week, _weekday = moment.isocalendar()
        return f"{year}-W{week:02d}"
    return moment.strftime("%Y-%m")


def _run_buckets(events: Sequence[CostEvent]) -> dict[RunId, datetime]:
    """When each run's work happened — its EARLIEST cost event.

    Earliest rather than latest so a run whose attempts straddle midnight lands in
    the bucket it started in, which is the one a reader would say it belongs to.
    """
    starts: dict[RunId, datetime] = {}
    for event in events:
        current = starts.get(event.run_id)
        if current is None or event.occurred_at < current:
            starts[event.run_id] = event.occurred_at
    return starts


def handled_dimensions() -> frozenset[Dimension]:
    """The grammar dimensions the executor resolves (cost-keyed or outcome-keyed).

    This is the executor's half of the executor↔grammar parity contract: it MUST
    equal the full set of grammar :class:`~valuemaxx.metrics.grammar.Dimension`
    members, so a dimension the DSL accepts can never be silently dropped (mis-
    grouped into an ungrouped total) by the executor (ratchet §5a). The conformance
    guard ``test_every_grammar_dimension_is_handled_by_the_executor`` asserts it.
    """
    return _COST_DIMENSIONS | _OUTCOME_DIMENSIONS | _TIME_DIMENSIONS


@dataclass(frozen=True, slots=True)
class MetricWindow:
    """The half-open time window ``[start, end)`` a metric aggregates over."""

    start: datetime
    end: datetime


_COST_FILTERS: frozenset[Dimension] = frozenset(
    {Dimension.PROVIDER, Dimension.MODEL, Dimension.CALL_SITE_ID}
)
_OUTCOME_FILTERS: frozenset[Dimension] = frozenset({Dimension.OUTCOME_NAME})


def handled_filters() -> frozenset[Dimension]:
    """The filter fields the executor actually applies.

    The filter half of the executor↔grammar parity contract, and it exists for the
    same reason as ``handled_dimensions``: a field the grammar accepts and the
    executor ignores is a filter that silently does nothing, and the caller cannot
    tell. Held equal to ``ALLOWED_FILTER_FIELDS`` by a test.
    """
    return _COST_FILTERS | _OUTCOME_FILTERS


def _cost_matches_filters(event: CostEvent, filters: tuple[tuple[str, str], ...]) -> bool:
    """True iff ``event`` matches every cost-keyed filter."""
    for field, value in filters:
        if field == Dimension.PROVIDER and event.provider != value:
            return False
        if field == Dimension.MODEL and event.model != value:
            return False
        if (
            field == Dimension.CALL_SITE_ID
            and (event.call_site_id or _UNASSIGNED_CALL_SITE) != value
        ):
            return False
    return True


def _outcome_matches_filters(outcome: OutcomeEvent, filters: tuple[tuple[str, str], ...]) -> bool:
    """True iff ``outcome`` matches every outcome-keyed filter."""
    return all(outcome.name == value for field, value in filters if field == Dimension.OUTCOME_NAME)


def _cost_group_key(
    event: CostEvent,
    group_by: tuple[str, ...],
    agent_by_run: Mapping[RunId, str],
    tenant_value: str,
    entity_by_run: Mapping[RunId, Mapping[str, str]] = MappingProxyType({}),
) -> tuple[tuple[str, str], ...]:
    """The group key for a cost event over the plan's cost-keyed dimensions.

    The ``agent_name`` dimension prefers the agent recorded on the ATTEMPT, falling
    back to ``agent_by_run`` — the run's own agent, already defaulted to ``"unknown"``
    for a missing/agent-less run — so the executor honours it without importing the
    store. The order is what makes a multi-phase unit truthful: the run row holds one
    agent and every span overwrites it, so grouping by the run alone reports all of a
    unit's spend under whichever phase happened to report last. Spans captured before
    the attempt-level column existed carry ``None`` and degrade to exactly that older
    behaviour rather than to ``"unknown"``.
    ``tenant_value`` is the scoped tenant id (every event shares it — the query is
    already tenant-scoped), so a ``tenant`` group_by yields one cell honestly rather
    than being silently dropped.
    """
    parts: list[tuple[str, str]] = []
    for dimension in group_by:
        if dimension == Dimension.PROVIDER:
            parts.append((dimension, event.provider))
        elif dimension == Dimension.MODEL:
            parts.append((dimension, event.model))
        elif dimension == Dimension.AGENT_NAME:
            parts.append(
                (dimension, event.agent_name or agent_by_run.get(event.run_id, _UNKNOWN_AGENT))
            )
        elif dimension == Dimension.CALL_SITE_ID:
            # Most traffic carries no call site until someone declares one, and that
            # spend is precisely what a workload view is for: the pool of work not
            # yet under optimization. Bucketing it as `unassigned` keeps it visible;
            # dropping it would make the page look complete while hiding the part
            # with the most still to win.
            parts.append((dimension, event.call_site_id or _UNASSIGNED_CALL_SITE))
        elif dimension == Dimension.TENANT:
            parts.append((dimension, tenant_value))
        elif dimension in _TIME_DIMENSIONS:
            parts.append((dimension, _bucket_label(Dimension(dimension), event.occurred_at)))
        else:
            name = entity_dimension_name(dimension)
            if name is not None:
                # Same call as an unnamed call site: work that never carried this
                # entity is exactly what a per-entity view is missing, so it is
                # bucketed and visible rather than dropped.
                parts.append(
                    (dimension, entity_by_run.get(event.run_id, {}).get(name, _UNASSIGNED))
                )
    return tuple(parts)


def _outcome_group_key(
    outcome: OutcomeEvent,
    group_by: tuple[str, ...],
    run_starts: Mapping[RunId, datetime] = MappingProxyType({}),
) -> tuple[tuple[str, str], ...]:
    """The group key for an outcome over the plan's outcome-keyed dimensions.

    Time buckets use the time of the RUN this outcome bound to, never the outcome's
    own timestamp. Cost-per-outcome is a unit cost — the spend on the runs that
    succeeded, over the number that succeeded — and an outcome routinely lands days
    after the run that earned it. Bucketing by its own time would split that unit
    across two periods: one with spend and no outcome, one with an outcome and no
    spend. Both numbers are wrong and both look plausible.

    An outcome whose run has no cost event in the window falls back to its own time.
    That is the honest degrade: with nothing to anchor it, its own timestamp is all
    we know, and a cell in roughly the right place beats vanishing from every bucket.
    """
    parts: list[tuple[str, str]] = []
    for dimension in group_by:
        if dimension == Dimension.OUTCOME_NAME:
            parts.append((dimension, outcome.name))
        elif dimension in _TIME_DIMENSIONS:
            run_id = outcome.binding.run_id
            anchor = run_starts.get(run_id, outcome.occurred_at) if run_id else outcome.occurred_at
            parts.append((dimension, _bucket_label(Dimension(dimension), anchor)))
    return tuple(parts)


class MetricExecutor:
    """Runs a compiled :class:`~valuemaxx.metrics.compiler.QueryPlan`.

    Construct with the injected core repository ABCs; call :meth:`run` with a
    tenant scope, a plan, a window, and the candidate outcomes. The executor never
    imports ``valuemaxx.store`` — it depends only on the core ABCs (real Postgres
    wiring is G5, H6).
    """

    def __init__(
        self,
        *,
        cost_repo: CostEventRepository,
        outcome_repo: OutcomeEventRepository,
        run_repo: RunRepository | None = None,
    ) -> None:
        self._cost_repo = cost_repo
        self._outcome_repo = outcome_repo
        self._run_repo = run_repo

    def run(
        self,
        tenant_id: TenantId,
        plan: QueryPlan,
        window: MetricWindow,
        outcomes: Sequence[OutcomeEvent],
        aliases: Sequence[EntityAlias] = (),
    ) -> MetricResult:
        """Run ``plan`` over ``window`` for ``tenant_id``; return the metric result.

        ``aliases`` re-join traffic captured under a key the entity did not yet have
        (an anonymous session that later became a known lead). They are applied at
        query time rather than by rewriting stored spans, so a span keeps recording
        what the caller actually sent.

        Reads cost events from the injected repo within the window, applies the
        plan filters, partitions both costs and outcomes by the plan's group_by
        key, and builds one :class:`~valuemaxx.metrics.schemas.MetricCell` per
        group. Sets ``requires_reemit`` if any group excluded a retracted outcome.
        """
        events = [
            e
            for e in self._cost_repo.list_in_window(tenant_id, window.start, window.end)
            if _cost_matches_filters(e, plan.filters)
        ]
        # Both sides, or the ratio is a numerator for one outcome over a
        # denominator counting all of them.
        outcomes = [o for o in outcomes if _outcome_matches_filters(o, plan.filters)]
        agent_by_run = self._resolve_agents(tenant_id, plan, events)
        entity_by_run = self._resolve_entities(tenant_id, plan, events)
        tenant_value = str(tenant_id)
        # Derived from the events already in hand — no extra reads — so an outcome
        # can be bucketed by the time of the run that earned it.
        run_starts = _run_buckets(events)
        group_keys = self._group_keys(
            plan, events, outcomes, agent_by_run, tenant_value, run_starts, entity_by_run
        )

        share_by_run = _attribution_shares(plan, outcomes, self._run_repo, tenant_id, aliases)
        overlapping = _outcomes_per_run(plan, outcomes, self._run_repo, tenant_id, aliases)

        cells: list[MetricCell] = []
        requires_reemit = False
        for key in group_keys:
            cell = self._build_cell(
                plan,
                key,
                events,
                outcomes,
                agent_by_run,
                tenant_value,
                tenant_id,
                aliases,
                share_by_run,
                overlapping,
                run_starts,
                entity_by_run,
            )
            if cell.retracted_excluded_count > 0:
                requires_reemit = True
            cells.append(cell)

        return MetricResult(
            name=plan.name,
            cells=tuple(cells),
            requires_reemit=requires_reemit,
        )

    def _resolve_agents(
        self, tenant_id: TenantId, plan: QueryPlan, events: Sequence[CostEvent]
    ) -> dict[RunId, str]:
        """Map each event's run to its agent name (``"unknown"`` if unresolvable).

        Only does the lookups when ``agent_name`` is grouped on (the common path
        groups by provider/model and needs no run join). Each distinct run is
        fetched once within the tenant scope; a missing run or a run with no
        ``agent_name`` defaults to ``"unknown"`` so the dimension is never dropped.
        """
        if Dimension.AGENT_NAME not in plan.group_by:
            return {}
        if self._run_repo is None:
            # No run repo wired: every event's agent is unresolvable, so they all
            # bucket under "unknown" rather than collapsing the grouping.
            return {}
        resolved: dict[RunId, str] = {}
        for run_id in {e.run_id for e in events}:
            run = self._run_repo.get(tenant_id, run_id)
            resolved[run_id] = (
                run.agent_name if run is not None and run.agent_name is not None else _UNKNOWN_AGENT
            )
        return resolved

    def _resolve_entities(
        self, tenant_id: TenantId, plan: QueryPlan, events: Sequence[CostEvent]
    ) -> dict[RunId, Mapping[str, str]]:
        """Each run's entity keys, for grouping by one of the customer's own ids.

        Only fetched when an ``entity:`` dimension is grouped on, the same way agent
        names are — the common metric needs no run join at all, and paying for one
        on every query to support a dimension nobody asked for would be a tax on the
        fast path.
        """
        if not any(entity_dimension_name(d) is not None for d in plan.group_by):
            return {}
        if self._run_repo is None:
            return {}
        resolved: dict[RunId, Mapping[str, str]] = {}
        for run_id in {event.run_id for event in events}:
            run = self._run_repo.get(tenant_id, run_id)
            resolved[run_id] = dict(run.entity_keys) if run is not None else {}
        return resolved

    def _group_keys(
        self,
        plan: QueryPlan,
        events: Sequence[CostEvent],
        outcomes: Sequence[OutcomeEvent],
        agent_by_run: Mapping[RunId, str],
        tenant_value: str,
        run_starts: Mapping[RunId, datetime],
        entity_by_run: Mapping[RunId, Mapping[str, str]],
    ) -> list[tuple[tuple[str, str], ...]]:
        """The ordered, de-duplicated set of group keys present (empty key if ungrouped)."""
        if not plan.group_by:
            return [()]
        keys: list[tuple[tuple[str, str], ...]] = []
        seen: set[tuple[tuple[str, str], ...]] = set()
        for event in events:
            key = _cost_group_key(event, plan.group_by, agent_by_run, tenant_value, entity_by_run)
            if key and key not in seen:
                seen.add(key)
                keys.append(key)
        for outcome in outcomes:
            key = _outcome_group_key(outcome, plan.group_by, run_starts)
            if key and key not in seen:
                seen.add(key)
                keys.append(key)
        return keys or [()]

    def _build_cell(
        self,
        plan: QueryPlan,
        key: tuple[tuple[str, str], ...],
        events: Sequence[CostEvent],
        outcomes: Sequence[OutcomeEvent],
        agent_by_run: Mapping[RunId, str],
        tenant_value: str,
        tenant_id: TenantId,
        aliases: Sequence[EntityAlias],
        share_by_run: Mapping[RunId, Decimal],
        overlapping: Mapping[RunId, int],
        run_starts: Mapping[RunId, datetime],
        entity_by_run: Mapping[RunId, Mapping[str, str]],
    ) -> MetricCell:
        cell_events = [
            e
            for e in events
            if _matches_key(
                _cost_group_key(e, plan.group_by, agent_by_run, tenant_value, entity_by_run), key
            )
        ]
        cell_outcomes = [
            o
            for o in outcomes
            if _matches_key(_outcome_group_key(o, plan.group_by, run_starts), key)
        ]
        cell_outcomes = _outcomes_produced_here(
            plan, cell_outcomes, cell_events, self._run_repo, tenant_id, aliases
        )
        cell_outcomes, uncosted = _split_uncosted(plan, cell_outcomes, cell_events)
        numerator_events = _numerator_events(
            plan, cell_events, cell_outcomes, self._run_repo, tenant_id, aliases
        )
        numerator = _numerator_value(plan.numerator, numerator_events, cell_outcomes, share_by_run)
        breakdown = denominator_outcomes(cell_outcomes)
        denominator = _denominator_value(plan.denominator, cell_events, cell_outcomes, breakdown)
        value = _ratio(numerator, denominator, unknown=_cost_is_unknown(plan, numerator_events))
        confidence = _confidence(breakdown.tier_distribution)
        causal = propagate_causal_evidence(o.binding.causal_evidence for o in cell_outcomes)
        return MetricCell(
            group_key=key,
            numerator_value=numerator,
            denominator_value=denominator,
            value=value,
            confidence=confidence,
            advisory_excluded_count=breakdown.advisory_excluded_count,
            retracted_excluded_count=breakdown.retracted_excluded_count,
            uncosted_excluded_count=uncosted,
            # Read from `overlapping`, not `share_by_run`: the split is suppressed for
            # an ungrouped metric (where it would delete half the invoice), but the
            # ambiguity it signals is just as real there and must stay visible.
            shared_attribution_count=sum(1 for e in numerator_events if e.run_id in overlapping),
            causal_evidence=causal,
        )


def _matches_key(
    record_key: tuple[tuple[str, str], ...], cell_key: tuple[tuple[str, str], ...]
) -> bool:
    """True iff the record's (sub)key covers every pair in the cell key.

    An outcome key may be empty for a cost-dimension grouping (and vice versa); an
    empty record key matches any cell (the record contributes to every cell of the
    complementary dimension).
    """
    if not record_key:
        return True
    record = dict(record_key)
    return all(record.get(field) == value for field, value in cell_key if field in record)


def _outcomes_produced_here(
    plan: QueryPlan,
    outcomes: Sequence[OutcomeEvent],
    cell_events: Sequence[CostEvent],
    run_repo: RunRepository | None,
    tenant_id: TenantId,
    aliases: Sequence[EntityAlias],
) -> Sequence[OutcomeEvent]:
    """Narrow a cell's outcomes to the ones its own spend produced.

    Cost-per-outcome is a unit cost, and :func:`_numerator_events` already narrows
    the numerator to the runs that succeeded. The denominator has to be narrowed the
    same way and was not: an outcome carries no provider, model, agent or call site
    of its own, so it matched EVERY cell of those dimensions. Two workloads with two
    outcomes between them both reported two, and each therefore looked twice as
    cheap per outcome as it is.

    Only applies where a cell is a SUBSET of spend. Ungrouped — or grouped only by
    outcome name, or by time, where outcomes key themselves — every outcome already
    belongs where it landed and nothing is removed.

    An outcome whose producing run has no cost in this cell is left out of it. That
    under-counts a denominator rather than over-counting it, which raises the
    reported unit cost: overshooting is caught the first time anyone reconciles
    against the invoice, while undershooting looks like good news and is believed.
    """
    if not any(dimension in _PARTITIONING_DIMENSIONS for dimension in plan.group_by):
        return outcomes
    cell_runs = {event.run_id for event in cell_events}
    if not cell_runs:
        return []
    direct = [o for o in outcomes if o.binding.run_id in cell_runs]
    # An outcome that names only an ENTITY is the delayed-CRM shape — a meeting
    # booked days later carries `lead_id`, never a run id. Resolve those the same
    # way the numerator does rather than discarding them.
    entity_bound = [o for o in outcomes if o.binding.run_id is None]
    if not entity_bound:
        return direct
    resolved = _runs_for_entities(run_repo, tenant_id, entity_bound, aliases)
    if not resolved & cell_runs:
        return direct
    return [*direct, *entity_bound]


def _split_uncosted(
    plan: QueryPlan,
    outcomes: Sequence[OutcomeEvent],
    cell_events: Sequence[CostEvent],
) -> tuple[Sequence[OutcomeEvent], int]:
    """Split outcomes into ones whose cost we captured and ones we did not.

    An outcome bound to a run with no captured spend cannot have its unit cost
    measured, and leaving it in the denominator asserts that it cost nothing.
    Three real outcomes with cost for two reported the total over three, understating
    the unit cost by a third — and it read as a billing-grade `exact` figure, so
    nothing about it invited doubt.

    Non-zero here is usually an outcome whose run id does not match the one its
    calls carried, or whose spans have not landed yet. Either way the answer is the
    same: measure what we can see, and say how much we could not.

    Only a COST ratio is affected. "How many outcomes did we see" is answerable with
    no spend at all.
    """
    if plan.numerator is not Measure.TOTAL_COST_USD:
        return outcomes, 0
    costed_runs = {event.run_id for event in cell_events}
    kept: list[OutcomeEvent] = []
    dropped = 0
    for outcome in outcomes:
        run_id = outcome.binding.run_id
        # Only exclude where we can actually TELL. An outcome that names no run is
        # the entity-bound or unbound shape — advisory by construction, and already
        # handled by tier — and its silence is not evidence that cost is missing.
        # `_numerator_events` makes the same degrade for the same reason.
        if run_id is None or run_id in costed_runs:
            kept.append(outcome)
        else:
            dropped += 1
    return kept, dropped


def _numerator_events(
    plan: QueryPlan,
    events: Sequence[CostEvent],
    outcomes: Sequence[OutcomeEvent],
    run_repo: RunRepository | None,
    tenant_id: TenantId,
    aliases: Sequence[EntityAlias] = (),
) -> Sequence[CostEvent]:
    """Narrow the numerator to the runs that actually produced the denominator.

    Cost-per-outcome is a UNIT cost: the spend on the runs that succeeded, over the
    number that succeeded. Dividing the window's ENTIRE spend by the verified count
    is a portfolio ratio — it silently charges failed and in-flight runs to the
    successes, and it moves whenever traffic mix changes even if per-unit cost is
    flat. Only cost-over-verified-outcomes is affected: an attempt/outcome count
    numerator has no per-run cost to attribute.

    The narrowing needs run ids on both sides. When NO verified outcome carries one
    (an entity-bound or unbound outcome — advisory by construction), there is
    nothing to join on, so we return every event rather than an empty set: the
    honest degrade is the ratio the metric always reported, not a null that reads
    as "no data" when the real answer is "cannot attribute at this tier".
    """
    if plan.numerator is not Measure.TOTAL_COST_USD:
        return events
    if plan.denominator is not Measure.VERIFIED_OUTCOME_COUNT:
        return events

    counted = [
        outcome
        for outcome in outcomes
        if outcome.signal_class is SignalClass.OUTCOME_CONFIRMED
        and outcome.binding.tier is not None
        and is_billing_grade(outcome.binding.tier)
    ]
    producing_runs = {o.binding.run_id for o in counted if o.binding.run_id is not None}
    # An outcome that names only an ENTITY is the delayed-CRM shape: a meeting booked
    # days later carries `lead_id`, never the run id. Those runs ARE resolvable — they
    # carry the same entity key — so resolve them rather than falling back to the whole
    # window, which would charge every unrelated run to the successes.
    producing_runs |= _runs_for_entities(
        run_repo, tenant_id, (o for o in counted if o.binding.run_id is None), aliases
    )
    if not producing_runs:
        return events
    return [event for event in events if event.run_id in producing_runs]


def _attribution_shares(
    plan: QueryPlan,
    outcomes: Sequence[OutcomeEvent],
    run_repo: RunRepository | None,
    tenant_id: TenantId,
    aliases: Sequence[EntityAlias] = (),
) -> dict[RunId, Decimal]:
    """Each producing run's share of its own cost: 1/(outcomes it produced).

    A single run can produce several outcomes — one vibechk run both finalises an alt
    and completes an interview. Grouped by outcome_name each cell narrows to that
    outcome's producing runs, so without a share the run's FULL cost lands in every
    cell it touches and the columns sum to more than was actually spent. Summing past
    the provider invoice is the one error a buyer checks first, so split the run's
    cost evenly across the outcomes it produced; the columns then reconcile.

    Runs with a single outcome get share 1 and are unaffected.

    The split applies ONLY when the metric groups by outcome_name, because that is
    the only shape where one run's cost reaches more than one cell. Ungrouped, both
    outcomes land in a single cell where the run's cost already appears exactly once
    — halving it there deletes half the invoice. Under-reporting is the worse
    direction: overshooting the provider bill is caught the first time anyone
    reconciles, while undershooting looks like good news and is believed.
    """
    if Dimension.OUTCOME_NAME.value not in plan.group_by:
        return {}
    return {
        run_id: Decimal(1) / Decimal(n)
        for run_id, n in _outcomes_per_run(plan, outcomes, run_repo, tenant_id, aliases).items()
    }


def _outcomes_per_run(
    plan: QueryPlan,
    outcomes: Sequence[OutcomeEvent],
    run_repo: RunRepository | None,
    tenant_id: TenantId,
    aliases: Sequence[EntityAlias] = (),
) -> dict[RunId, int]:
    """Runs that produced MORE THAN ONE billing-grade outcome, and how many.

    Separate from the share because the two answer different questions. The share is
    an arithmetic correction applied only where a run's cost spans several cells; this
    is the fact that the run is shared at all, which stays true — and must stay
    visible — in every shape of the metric.
    """
    if plan.numerator is not Measure.TOTAL_COST_USD:
        return {}
    if plan.denominator is not Measure.VERIFIED_OUTCOME_COUNT:
        return {}
    counts: Counter[RunId] = Counter()
    for outcome in outcomes:
        if outcome.signal_class is not SignalClass.OUTCOME_CONFIRMED:
            continue
        if outcome.binding.tier is None or not is_billing_grade(outcome.binding.tier):
            continue
        if outcome.binding.run_id is not None:
            counts[outcome.binding.run_id] += 1
            continue
        for run_id in _runs_for_entities(run_repo, tenant_id, [outcome], aliases):
            counts[run_id] += 1
    return {run_id: n for run_id, n in counts.items() if n > 1}


def _runs_for_entities(
    run_repo: RunRepository | None,
    tenant_id: TenantId,
    outcomes: Iterable[OutcomeEvent],
    aliases: Sequence[EntityAlias] = (),
) -> set[RunId]:
    """Run ids reachable from the entity keys of outcomes that carry no run id.

    Without a run repository there is nothing to resolve against, which is the
    pure-sequence test shape; the caller then degrades to the window total.
    """
    if run_repo is None:
        return set()
    resolved: set[RunId] = set()
    for outcome in outcomes:
        for entity_key in outcome.entity_keys:
            # An outcome names the entity as it is known NOW; the runs may have been
            # captured under an earlier key. Resolve the closure so the anonymous
            # half of the story is not orphaned.
            for key in resolve_aliases(entity_key, aliases):
                resolved.update(run.id for run in run_repo.list_by_entity(tenant_id, key))
    return resolved


def _numerator_value(
    measure: Measure,
    events: Sequence[CostEvent],
    outcomes: Sequence[OutcomeEvent],
    share_by_run: Mapping[RunId, Decimal] | None = None,
) -> Decimal:
    """Compute a numerator measure as a ``Decimal`` (a count is an integral Decimal)."""
    if measure is Measure.TOTAL_COST_USD:
        total = Decimal("0")
        for event in events:
            if event.cost_usd is not None:
                share = (
                    Decimal(1)
                    if share_by_run is None
                    else share_by_run.get(event.run_id, Decimal(1))
                )
                total += event.cost_usd * share
        return total
    if measure is Measure.ATTEMPT_COUNT:
        return Decimal(len(events))
    # Measure.OUTCOME_COUNT
    return Decimal(_confirmed_count(outcomes))


def _denominator_value(
    measure: Measure,
    events: Sequence[CostEvent],
    outcomes: Sequence[OutcomeEvent],
    breakdown: DenominatorBreakdown,
) -> int:
    """Compute a denominator measure as an integer count (H8 for verified)."""
    if measure is Measure.VERIFIED_OUTCOME_COUNT:
        return breakdown.verified_count
    if measure is Measure.OUTCOME_COUNT:
        return _confirmed_count(outcomes)
    # Measure.ATTEMPT_COUNT
    return len(events)


def _confirmed_count(outcomes: Sequence[OutcomeEvent]) -> int:
    """Count outcomes that are confirmed (retracted/attempted are not outcomes)."""
    return sum(1 for o in outcomes if o.signal_class is SignalClass.OUTCOME_CONFIRMED)


def _cost_is_unknown(plan: QueryPlan, numerator_events: Sequence[CostEvent]) -> bool:
    """True when a COST ratio has no spend to divide, so its value is not zero.

    An outcome POSTs immediately while cost spans are batched, so the attribution
    layer registers a caller-asserted run on first sight to keep binding
    order-independent — and deliberately cannot tell an EARLY run id from a
    DANGLING one. Both bind at ``exact``.

    The consequence surfaces here. A cell with outcomes and no attributable spend
    would otherwise report ``$0.00 per outcome`` carrying ``minimum_tier: exact`` —
    a confident, billing-grade zero, which is the single worst number this product
    can print. A customer whose run-id plumbing is wrong reads "your outcomes cost
    nothing" and believes it, precisely because of the label.

    Zero attributable spend means the cost is not known yet. Only a cost NUMERATOR
    is affected: counting outcomes over attempts is a perfectly good zero.
    """
    if plan.numerator is not Measure.TOTAL_COST_USD:
        return False
    return not any(_is_measured(event) for event in numerator_events)


def _is_measured(event: CostEvent) -> bool:
    """True when this attempt's cost was actually read, rather than merely recorded.

    A provider error carries no usage block, so the gateway records the attempt with
    zero tokens and ``partial_recovered=True``. It records it deliberately — dropping
    failed attempts would leave the error-rate rollback signal seeing only successful
    traffic — but that flag means "we could not read the usage", which is cost
    UNKNOWN, not cost zero. Dividing by it printed `0E-10 per outcome` under an
    `exact` tier.

    ``partial_recovered`` ALONE is not enough to disqualify an event: a client that
    hangs up mid-stream often still yields a terminal usage block, and that is a real
    measurement. It is the combination — flagged AND no tokens at all — that means
    nothing was read.
    """
    tokens = event.tokens
    return not event.partial_recovered or tokens.total_input > 0 or tokens.output > 0


def _ratio(numerator: Decimal, denominator: int, *, unknown: bool = False) -> Decimal | None:
    """Return the exact decimal ratio, or ``None`` when it cannot be computed.

    ``None`` on a zero denominator, and on a cost ratio with nothing to divide (see
    :func:`_cost_is_unknown`) — the caller renders that as "insufficient", never as
    free.

    Presentation layers may format this value for humans, but the metric contract
    must retain sub-cent LLM costs instead of irreversibly rounding them to zero.
    """
    if denominator == 0 or unknown:
        return None
    return numerator / Decimal(denominator)


def _confidence(tier_distribution: Counter[BindingTier]) -> RollupConfidence:
    """Build the H7 confidence from the tier distribution (empty -> a LIKELY advisory)."""
    tiers: list[BindingTier] = []
    for tier, count in tier_distribution.items():
        tiers.extend([tier] * count)
    if not tiers:
        # No bound outcomes contributed: the cell is purely advisory. Represent it
        # at the least-trusted tier so it can never read as billing-grade.
        return RollupConfidence(
            minimum_tier=BindingTier.LIKELY,
            confidence_distribution={BindingTier.LIKELY: 1},
        )
    return RollupConfidence.propagate(tiers)


__all__ = ["MetricExecutor", "MetricWindow", "handled_dimensions"]
