"""Executor tests — run a compiled plan against in-memory repo ABCs.

The executor consumes a :class:`~valuemaxx.metrics.compiler.QueryPlan`, reads cost
events from the injected :class:`~valuemaxx.core.CostEventRepository` over a window,
applies the H8 denominator semantics to the supplied outcomes, and produces a
:class:`~valuemaxx.metrics.schemas.MetricResult` carrying both H7 fields and the
H8 exclusion counts.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from _metrics_helpers import (
    InMemoryCostEventRepository,
    InMemoryOutcomeEventRepository,
    InMemoryRunRepository,
)
from valuemaxx.core import (
    AttemptId,
    BindingTier,
    CaptureGranularity,
    CostEvent,
    CostEventId,
    OutcomeEventId,
    Provenance,
    ProvenanceLabel,
    Run,
    RunId,
    SignalClass,
    TenantId,
    TokenVector,
)
from valuemaxx.domain import OutcomeBinding, OutcomeEvent, RollupConfidence
from valuemaxx.domain.alias import EntityAlias
from valuemaxx.metrics.compiler import compile_plan
from valuemaxx.metrics.executor import MetricExecutor, MetricWindow
from valuemaxx.metrics.grammar import Dimension
from valuemaxx.metrics.schemas import MetricCell, MetricResult

_TENANT = TenantId(uuid4())
_WINDOW = MetricWindow(
    start=datetime(2026, 6, 1, tzinfo=UTC),
    end=datetime(2026, 7, 1, tzinfo=UTC),
)


def _cost(run: str, *, usd: str, provider: str = "anthropic", model: str = "opus") -> CostEvent:
    return CostEvent(
        tenant_id=_TENANT,
        id=CostEventId(f"ce-{uuid4()}"),
        run_id=RunId(run),
        attempt_id=AttemptId(f"at-{uuid4()}"),
        provider=provider,
        model=model,
        tokens=TokenVector(
            input_uncached=10,
            cache_read=0,
            cache_write_5m=0,
            cache_write_1h=0,
            output=5,
            reasoning=0,
        ),
        capture_granularity=CaptureGranularity.PER_ATTEMPT,
        provenance=ProvenanceLabel(provenance=Provenance.MEASURED),
        cost_usd=Decimal(usd),
        is_streaming=False,
        partial_recovered=False,
        billing_uncertain_abort=False,
        provenance_warnings=(),
        occurred_at=datetime(2026, 6, 15, tzinfo=UTC),
    )


def _outcome(
    *,
    signal_class: SignalClass,
    tier: BindingTier | None,
    run: str | None = None,
    entity_keys: frozenset[tuple[str, str]] = frozenset(),
    name: str = "outcome",
) -> OutcomeEvent:
    return OutcomeEvent(
        tenant_id=_TENANT,
        id=OutcomeEventId(f"oe-{uuid4()}"),
        name=name,
        signal_class=signal_class,
        value=Decimal("1"),
        occurred_at=datetime(2026, 6, 15, tzinfo=UTC),
        binding=OutcomeBinding(
            run_id=RunId(run) if run else None, tier=tier, bound_by="t1" if tier else None
        ),
        entity_keys=entity_keys,
        correlation_id=None,
        source="test",
        raw={},
    )


def _run(run: str, *, agent_name: str | None) -> Run:
    return Run(
        tenant_id=_TENANT,
        id=RunId(run),
        agent_name=agent_name,
        started_at=datetime(2026, 6, 15, tzinfo=UTC),
        ended_at=None,
        entity_keys=frozenset(),
    )


def _executor() -> tuple[
    MetricExecutor,
    InMemoryCostEventRepository,
    InMemoryOutcomeEventRepository,
    InMemoryRunRepository,
]:
    costs = InMemoryCostEventRepository()
    outcomes = InMemoryOutcomeEventRepository()
    runs = InMemoryRunRepository()
    executor = MetricExecutor(cost_repo=costs, outcome_repo=outcomes, run_repo=runs)
    return executor, costs, outcomes, runs


def test_cost_per_outcome_end_to_end() -> None:
    """2 exact + 3 candidate confirmed outcomes -> denominator 2; cost summed."""
    executor, costs, outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-1", usd="6.00"))
    for tier in (BindingTier.EXACT, BindingTier.EXACT):
        outcomes.upsert(_TENANT, _outcome(signal_class=SignalClass.OUTCOME_CONFIRMED, tier=tier))
    for _ in range(3):
        outcomes.upsert(
            _TENANT,
            _outcome(signal_class=SignalClass.OUTCOME_CONFIRMED, tier=BindingTier.CANDIDATE),
        )

    plan = compile_plan_cost_per_outcome()
    result = executor.run(_TENANT, plan, _WINDOW, outcomes.list_all(_TENANT))

    assert isinstance(result, MetricResult)
    cell = result.cells[0]
    assert isinstance(cell, MetricCell)
    assert cell.numerator_value == Decimal("6.00")
    assert cell.denominator_value == 2
    assert cell.value == Decimal("3.00")  # 6.00 / 2 verified outcomes


def test_cost_per_outcome_counts_only_the_runs_that_produced_an_outcome() -> None:
    """A run with no verified outcome must not inflate the numerator.

    This is the difference between a UNIT cost and a portfolio ratio. Summing every
    cost event in the window and dividing by the outcomes that happened answers
    "what did we spend per success across everything we tried" — which reads as
    cost-per-outcome on a dashboard but silently charges failed and in-flight runs
    to the successes. Here run-2 produced nothing, so only run-1's $6 is a unit
    cost; including run-2 would report $16.
    """
    executor, costs, outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-1", usd="6.00"))
    costs.upsert(_TENANT, _cost("run-2", usd="10.00"))  # no outcome — a failure or in-flight
    outcomes.upsert(
        _TENANT,
        _outcome(signal_class=SignalClass.OUTCOME_CONFIRMED, tier=BindingTier.EXACT, run="run-1"),
    )

    plan = compile_plan_cost_per_outcome()
    result = executor.run(_TENANT, plan, _WINDOW, outcomes.list_all(_TENANT))

    cell = result.cells[0]
    assert cell.denominator_value == 1
    assert cell.numerator_value == Decimal("6.00")
    assert cell.value == Decimal("6.00")


def test_unbound_outcomes_do_not_strand_the_whole_numerator() -> None:
    """When NO outcome carries a run id, fall back to the window total.

    An unbound outcome is advisory and already excluded from the billing-grade
    denominator, so filtering the numerator to "runs that produced one" would leave
    zero cost over zero outcomes and report nothing at all. The honest degrade is
    the portfolio ratio the metric always used, not a silent null.
    """
    executor, costs, outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-1", usd="6.00"))
    outcomes.upsert(
        _TENANT, _outcome(signal_class=SignalClass.OUTCOME_CONFIRMED, tier=BindingTier.EXACT)
    )

    plan = compile_plan_cost_per_outcome()
    result = executor.run(_TENANT, plan, _WINDOW, outcomes.list_all(_TENANT))

    cell = result.cells[0]
    assert cell.numerator_value == Decimal("6.00")


def test_result_carries_both_h7_fields() -> None:
    """The result's confidence carries minimum_tier + confidence_distribution (H7)."""
    executor, costs, outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-1", usd="6.00"))
    outcomes.upsert(
        _TENANT, _outcome(signal_class=SignalClass.OUTCOME_CONFIRMED, tier=BindingTier.EXACT)
    )
    outcomes.upsert(
        _TENANT, _outcome(signal_class=SignalClass.OUTCOME_CONFIRMED, tier=BindingTier.CANDIDATE)
    )

    plan = compile_plan_cost_per_outcome()
    result = executor.run(_TENANT, plan, _WINDOW, outcomes.list_all(_TENANT))
    cell = result.cells[0]
    assert isinstance(cell.confidence, RollupConfidence)
    assert cell.confidence.minimum_tier is BindingTier.CANDIDATE
    assert cell.confidence.confidence_distribution[BindingTier.EXACT] == 1
    assert cell.confidence.confidence_distribution[BindingTier.CANDIDATE] == 1


def test_retracted_excluded_and_reemitted() -> None:
    """A retracted outcome is excluded from the denominator and flagged for re-emit (H8)."""
    executor, costs, outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-1", usd="6.00"))
    outcomes.upsert(
        _TENANT, _outcome(signal_class=SignalClass.OUTCOME_CONFIRMED, tier=BindingTier.EXACT)
    )
    outcomes.upsert(
        _TENANT, _outcome(signal_class=SignalClass.OUTCOME_RETRACTED, tier=BindingTier.EXACT)
    )

    plan = compile_plan_cost_per_outcome()
    result = executor.run(_TENANT, plan, _WINDOW, outcomes.list_all(_TENANT))
    cell = result.cells[0]
    assert cell.denominator_value == 1
    assert cell.retracted_excluded_count == 1
    assert result.requires_reemit is True


def test_no_reemit_when_nothing_retracted() -> None:
    """With no retractions the result does not request a re-emit."""
    executor, costs, outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-1", usd="6.00"))
    outcomes.upsert(
        _TENANT, _outcome(signal_class=SignalClass.OUTCOME_CONFIRMED, tier=BindingTier.EXACT)
    )
    plan = compile_plan_cost_per_outcome()
    result = executor.run(_TENANT, plan, _WINDOW, outcomes.list_all(_TENANT))
    assert result.requires_reemit is False


def test_zero_denominator_yields_none_value() -> None:
    """A zero billing-grade denominator yields no ratio (never a divide-by-zero)."""
    executor, costs, outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-1", usd="6.00"))
    # only a candidate (advisory) outcome -> denominator 0
    outcomes.upsert(
        _TENANT, _outcome(signal_class=SignalClass.OUTCOME_CONFIRMED, tier=BindingTier.CANDIDATE)
    )
    plan = compile_plan_cost_per_outcome()
    result = executor.run(_TENANT, plan, _WINDOW, outcomes.list_all(_TENANT))
    cell = result.cells[0]
    assert cell.denominator_value == 0
    assert cell.value is None


def test_small_cost_ratio_keeps_decimal_precision() -> None:
    """Sub-cent LLM costs stay visible instead of rounding down to zero."""
    executor, costs, outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-small", usd="0.002551"))
    outcomes.upsert(
        _TENANT,
        _outcome(
            signal_class=SignalClass.OUTCOME_CONFIRMED,
            tier=BindingTier.EXACT,
            run="run-small",
        ),
    )

    result = executor.run(
        _TENANT, compile_plan_cost_per_outcome(), _WINDOW, outcomes.list_all(_TENANT)
    )

    assert result.cells[0].value == Decimal("0.002551")


def test_filter_excludes_nonmatching_cost() -> None:
    """A provider filter excludes cost events from other providers."""
    executor, costs, outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-1", usd="6.00", provider="anthropic"))
    costs.upsert(_TENANT, _cost("run-2", usd="9.00", provider="openai"))
    outcomes.upsert(
        _TENANT, _outcome(signal_class=SignalClass.OUTCOME_CONFIRMED, tier=BindingTier.EXACT)
    )
    plan = compile_plan_filtered_cost()
    result = executor.run(_TENANT, plan, _WINDOW, outcomes.list_all(_TENANT))
    cell = result.cells[0]
    assert cell.numerator_value == Decimal("6.00")  # openai cost excluded


def test_group_by_provider_yields_one_cell_per_provider() -> None:
    """A provider group_by produces one cell per distinct provider in the costs."""
    executor, costs, outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-1", usd="6.00", provider="anthropic"))
    costs.upsert(_TENANT, _cost("run-2", usd="9.00", provider="openai"))
    outcomes.upsert(
        _TENANT, _outcome(signal_class=SignalClass.OUTCOME_CONFIRMED, tier=BindingTier.EXACT)
    )
    plan = compile_plan_grouped_attempts()
    result = executor.run(_TENANT, plan, _WINDOW, outcomes.list_all(_TENANT))

    by_provider = {dict(cell.group_key)["provider"]: cell for cell in result.cells}
    assert set(by_provider) == {"anthropic", "openai"}
    assert by_provider["anthropic"].numerator_value == Decimal("1")
    assert by_provider["openai"].numerator_value == Decimal("1")


def test_attempt_count_numerator() -> None:
    """An attempt_count numerator counts cost events (one per attempt)."""
    executor, costs, outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-1", usd="6.00"))
    costs.upsert(_TENANT, _cost("run-2", usd="3.00"))
    outcomes.upsert(
        _TENANT, _outcome(signal_class=SignalClass.OUTCOME_CONFIRMED, tier=BindingTier.EXACT)
    )
    plan = compile_plan_attempts_per_outcome()
    result = executor.run(_TENANT, plan, _WINDOW, outcomes.list_all(_TENANT))
    cell = result.cells[0]
    assert cell.numerator_value == Decimal("2")
    assert cell.denominator_value == 1


def test_outcome_count_numerator_over_attempt_count_denominator() -> None:
    """outcome_count / attempt_count: confirmed outcomes over cost-event attempts."""
    executor, costs, outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-1", usd="6.00"))
    costs.upsert(_TENANT, _cost("run-2", usd="3.00"))
    outcomes.upsert(
        _TENANT, _outcome(signal_class=SignalClass.OUTCOME_CONFIRMED, tier=BindingTier.EXACT)
    )
    plan = compile_plan_outcomes_per_attempt()
    result = executor.run(_TENANT, plan, _WINDOW, outcomes.list_all(_TENANT))
    cell = result.cells[0]
    assert cell.numerator_value == Decimal("1")  # one confirmed outcome
    assert cell.denominator_value == 2  # two attempts
    assert cell.value == Decimal("0.50")


def test_cost_none_event_is_skipped_in_total() -> None:
    """A cost event with cost_usd=None (PTU/billing-uncertain) is skipped, not fabricated."""
    executor, costs, outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-1", usd="6.00"))
    none_cost = _cost("run-2", usd="0").model_copy(update={"cost_usd": None})
    costs.upsert(_TENANT, none_cost)
    outcomes.upsert(
        _TENANT, _outcome(signal_class=SignalClass.OUTCOME_CONFIRMED, tier=BindingTier.EXACT)
    )
    plan = compile_plan_cost_per_outcome()
    result = executor.run(_TENANT, plan, _WINDOW, outcomes.list_all(_TENANT))
    cell = result.cells[0]
    assert cell.numerator_value == Decimal("6.00")  # the None-cost event contributes nothing


def test_only_attempted_outcomes_yield_advisory_confidence() -> None:
    """With no bound outcomes the cell confidence is purely advisory (LIKELY)."""
    executor, costs, outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-1", usd="6.00"))
    outcomes.upsert(_TENANT, _outcome(signal_class=SignalClass.ACTION_ATTEMPTED, tier=None))
    plan = compile_plan_attempts_per_outcome()
    result = executor.run(_TENANT, plan, _WINDOW, outcomes.list_all(_TENANT))
    cell = result.cells[0]
    assert cell.confidence.minimum_tier is BindingTier.LIKELY
    assert cell.denominator_value == 0  # no confirmed outcome
    assert cell.value is None


def test_group_by_agent_resolves_cost_through_the_run_repo() -> None:
    """cost-by-agent: each cost event's run resolves to an agent; one cell per agent."""
    executor, costs, _outcomes, runs = _executor()
    runs.upsert(_TENANT, _run("run-1", agent_name="researcher"))
    runs.upsert(_TENANT, _run("run-2", agent_name="writer"))
    costs.upsert(_TENANT, _cost("run-1", usd="6.00"))
    costs.upsert(_TENANT, _cost("run-2", usd="4.00"))

    plan = compile_plan_grouped_by_agent_cost()
    result = executor.run(_TENANT, plan, _WINDOW, ())

    by_agent = {dict(cell.group_key)["agent_name"]: cell for cell in result.cells}
    assert set(by_agent) == {"researcher", "writer"}
    assert by_agent["researcher"].numerator_value == Decimal("6.00")
    assert by_agent["writer"].numerator_value == Decimal("4.00")


def test_group_by_agent_buckets_unresolved_runs_under_unknown() -> None:
    """A cost event whose run has no agent (or no run row) falls into an 'unknown' bucket.

    The grouping is never silently dropped: a missing/agent-less run is surfaced as
    a distinct ``unknown`` agent cell rather than vanishing into an ungrouped total.
    """
    executor, costs, _outcomes, runs = _executor()
    runs.upsert(_TENANT, _run("run-1", agent_name="researcher"))
    runs.upsert(_TENANT, _run("run-2", agent_name=None))  # a run with no agent
    costs.upsert(_TENANT, _cost("run-1", usd="6.00"))
    costs.upsert(_TENANT, _cost("run-2", usd="4.00"))
    costs.upsert(_TENANT, _cost("run-3", usd="1.00"))  # no run row at all

    plan = compile_plan_grouped_by_agent_cost()
    result = executor.run(_TENANT, plan, _WINDOW, ())

    by_agent = {dict(cell.group_key)["agent_name"]: cell for cell in result.cells}
    assert set(by_agent) == {"researcher", "unknown"}
    assert by_agent["researcher"].numerator_value == Decimal("6.00")
    # the agent-less run AND the run with no row both land in 'unknown' (4.00 + 1.00)
    assert by_agent["unknown"].numerator_value == Decimal("5.00")


def test_group_by_agent_without_a_run_repo_buckets_everything_under_unknown() -> None:
    """No run repo wired: agent-grouped cost all buckets under 'unknown', never dropped.

    The executor stays honest about an unresolvable join rather than silently
    collapsing the agent dimension into one ungrouped total.
    """
    costs = InMemoryCostEventRepository()
    outcomes = InMemoryOutcomeEventRepository()
    executor = MetricExecutor(cost_repo=costs, outcome_repo=outcomes)  # no run_repo
    costs.upsert(_TENANT, _cost("run-1", usd="6.00"))
    costs.upsert(_TENANT, _cost("run-2", usd="4.00"))

    plan = compile_plan_grouped_by_agent_cost()
    result = executor.run(_TENANT, plan, _WINDOW, ())

    by_agent = {dict(cell.group_key)["agent_name"]: cell for cell in result.cells}
    assert set(by_agent) == {"unknown"}
    assert by_agent["unknown"].numerator_value == Decimal("10.00")  # 6.00 + 4.00


def test_group_by_agent_ships_both_h7_fields_per_cell() -> None:
    """Each per-agent cost cell still carries the H7 confidence (minimum_tier + distribution)."""
    executor, costs, _outcomes, runs = _executor()
    runs.upsert(_TENANT, _run("run-1", agent_name="researcher"))
    costs.upsert(_TENANT, _cost("run-1", usd="6.00"))

    plan = compile_plan_grouped_by_agent_cost()
    result = executor.run(_TENANT, plan, _WINDOW, ())
    cell = result.cells[0]
    assert isinstance(cell.confidence, RollupConfidence)
    assert cell.confidence.minimum_tier is BindingTier.LIKELY  # no bound outcome -> advisory
    assert cell.confidence.confidence_distribution[BindingTier.LIKELY] == 1


def test_group_by_tenant_yields_one_cell_for_the_scoped_tenant() -> None:
    """A tenant group_by is honoured (one cell): the query is already tenant-scoped."""
    executor, costs, _outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-1", usd="6.00"))
    costs.upsert(_TENANT, _cost("run-2", usd="4.00"))

    plan = compile_plan_grouped_by_tenant()
    result = executor.run(_TENANT, plan, _WINDOW, ())

    assert len(result.cells) == 1
    cell = result.cells[0]
    assert dict(cell.group_key)["tenant"] == str(_TENANT)
    assert cell.numerator_value == Decimal("10.00")


def test_every_grammar_dimension_is_handled_by_the_executor() -> None:
    """Ratchet (§5a): every grammar Dimension is honoured by the executor, none dropped.

    The grammar's allowlist and the executor's grouping must not drift: a dimension
    the DSL accepts but the executor ignores would silently mis-group (collapse into
    an ungrouped total). Adding a new ``Dimension`` without wiring it into the
    executor fails this guard.
    """
    from valuemaxx.metrics.executor import handled_dimensions
    from valuemaxx.metrics.grammar import Dimension

    assert set(Dimension) == handled_dimensions(), (
        "every grammar Dimension must be resolved by the executor (cost-keyed or "
        "outcome-keyed); a new dimension was added without wiring it in"
    )


# --- plan builders (kept here so each test reads independently) ---


def compile_plan_cost_per_outcome(group_by: list[Dimension] | None = None):
    from valuemaxx.domain import MetricDefinition

    return compile_plan(
        MetricDefinition(
            name="cost_per_outcome",
            numerator="total_cost_usd",
            denominator="verified_outcome_count",
            filters={},
            group_by=tuple(d.value for d in (group_by or [])),
        )
    )


def compile_plan_filtered_cost():
    from valuemaxx.domain import MetricDefinition

    return compile_plan(
        MetricDefinition(
            name="cost_per_outcome",
            numerator="total_cost_usd",
            denominator="verified_outcome_count",
            filters={"provider": "anthropic"},
            group_by=(),
        )
    )


def compile_plan_attempts_per_outcome():
    from valuemaxx.domain import MetricDefinition

    return compile_plan(
        MetricDefinition(
            name="attempts_per_outcome",
            numerator="attempt_count",
            denominator="outcome_count",
            filters={},
            group_by=(),
        )
    )


def compile_plan_grouped_attempts():
    from valuemaxx.domain import MetricDefinition

    return compile_plan(
        MetricDefinition(
            name="attempts_per_outcome",
            numerator="attempt_count",
            denominator="outcome_count",
            filters={},
            group_by=("provider",),
        )
    )


def compile_plan_outcomes_per_attempt():
    from valuemaxx.domain import MetricDefinition

    return compile_plan(
        MetricDefinition(
            name="outcomes_per_attempt",
            numerator="outcome_count",
            denominator="attempt_count",
            filters={},
            group_by=(),
        )
    )


def compile_plan_grouped_by_agent_cost():
    from valuemaxx.domain import MetricDefinition

    return compile_plan(
        MetricDefinition(
            name="cost_by_agent",
            numerator="total_cost_usd",
            denominator="verified_outcome_count",
            filters={},
            group_by=("agent_name",),
        )
    )


def compile_plan_grouped_by_tenant():
    from valuemaxx.domain import MetricDefinition

    return compile_plan(
        MetricDefinition(
            name="cost_by_tenant",
            numerator="total_cost_usd",
            denominator="verified_outcome_count",
            filters={},
            group_by=("tenant",),
        )
    )


def test_entity_bound_outcome_narrows_cost_to_that_entitys_runs() -> None:
    """An outcome that names only an ENTITY still gets a unit cost, not portfolio spend.

    This is the delayed-CRM shape and the reason the product exists: a meeting is
    booked days later carrying `lead_id`, never the run id. Until now the numerator
    could only narrow when the outcome carried a run id, so this case silently fell
    back to ALL cost in the window — "cost per meeting" became total spend divided by
    meetings, charging every unrelated run to the successes.

    The runs are resolvable: they carry the same entity key, and the executor already
    holds a RunRepository that can list by it.
    """
    executor, costs, outcomes, runs = _executor()
    lead = ("lead_id", "8172")
    runs.upsert(_TENANT, _run("run-lead", agent_name="sdr"))
    runs.upsert(_TENANT, _run("run-other", agent_name="sdr"))
    # Only run-lead touched this lead.
    runs.upsert(
        _TENANT,
        Run(
            tenant_id=_TENANT,
            id=RunId("run-lead"),
            agent_name="sdr",
            started_at=datetime(2026, 6, 15, tzinfo=UTC),
            ended_at=None,
            entity_keys=frozenset({lead}),
        ),
    )
    costs.upsert(_TENANT, _cost("run-lead", usd="3.00"))
    costs.upsert(_TENANT, _cost("run-other", usd="97.00"))  # unrelated traffic
    outcomes.upsert(
        _TENANT,
        _outcome(
            signal_class=SignalClass.OUTCOME_CONFIRMED,
            tier=BindingTier.DETERMINISTIC,
            entity_keys=frozenset({lead}),
        ),
    )

    plan = compile_plan_cost_per_outcome()
    result = executor.run(_TENANT, plan, _WINDOW, outcomes.list_all(_TENANT))

    cell = result.cells[0]
    assert cell.denominator_value == 1
    # $3.00, not $100.00.
    assert cell.numerator_value == Decimal("3.00")


def test_unresolvable_outcome_still_reports_the_window_total() -> None:
    """With neither a run id nor a resolvable entity there is nothing to join on.

    Returning an empty numerator would read as "no spend" — a confident zero. The
    honest degrade is the portfolio ratio the metric always reported.
    """
    executor, costs, outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-1", usd="6.00"))
    outcomes.upsert(
        _TENANT,
        _outcome(signal_class=SignalClass.OUTCOME_CONFIRMED, tier=BindingTier.EXACT),
    )

    plan = compile_plan_cost_per_outcome()
    result = executor.run(_TENANT, plan, _WINDOW, outcomes.list_all(_TENANT))

    assert result.cells[0].numerator_value == Decimal("6.00")


def test_a_run_serving_two_outcome_names_splits_its_cost_between_them() -> None:
    """Grouped by outcome_name, a shared run must not be charged in full to each cell.

    One vibechk run both finalises an alt and completes an interview. Charging its
    whole $10 to `alt_created` AND its whole $10 to `interview_taken` reports $20 of
    spend from $10 of tokens — summing the columns of the dashboard exceeds the
    provider invoice, which is the fastest way for a buyer to stop trusting every
    other number on the page.

    The honest split is per-outcome share: $5 each.
    """
    executor, costs, outcomes, runs = _executor()
    runs.upsert(_TENANT, _run("run-shared", agent_name="builder"))
    costs.upsert(_TENANT, _cost("run-shared", usd="10.00"))
    outcomes.upsert(
        _TENANT,
        _outcome(
            signal_class=SignalClass.OUTCOME_CONFIRMED,
            tier=BindingTier.EXACT,
            run="run-shared",
            name="alt_created",
        ),
    )
    outcomes.upsert(
        _TENANT,
        _outcome(
            signal_class=SignalClass.OUTCOME_CONFIRMED,
            tier=BindingTier.EXACT,
            run="run-shared",
            name="interview_taken",
        ),
    )

    plan = compile_plan_cost_per_outcome(group_by=[Dimension.OUTCOME_NAME])
    result = executor.run(_TENANT, plan, _WINDOW, outcomes.list_all(_TENANT))

    by_name = {dict(c.group_key)["outcome_name"]: c for c in result.cells}
    assert by_name["alt_created"].numerator_value == Decimal("5.00")
    assert by_name["interview_taken"].numerator_value == Decimal("5.00")
    # The whole point: the columns sum back to what was actually spent.
    assert sum(c.numerator_value for c in result.cells) == Decimal("10.00")


def test_cell_reports_its_causal_evidence() -> None:
    """The axis has to reach the cell, or nothing can render it beside the number."""
    from valuemaxx.core import CausalEvidence

    executor, costs, outcomes, runs = _executor()
    runs.upsert(_TENANT, _run("run-1", agent_name="a"))
    costs.upsert(_TENANT, _cost("run-1", usd="1.00"))
    outcomes.upsert(
        _TENANT,
        _outcome(signal_class=SignalClass.OUTCOME_CONFIRMED, tier=BindingTier.EXACT, run="run-1"),
    )

    plan = compile_plan_cost_per_outcome()
    result = executor.run(_TENANT, plan, _WINDOW, outcomes.list_all(_TENANT))

    assert result.cells[0].causal_evidence is CausalEvidence.OBSERVATIONAL


def test_a_shared_run_is_flagged_as_overlapping_not_silently_divided() -> None:
    """A run producing two outcomes splits its cost — and SAYS that it did.

    The split itself is right: without it the run's full cost lands in both cells and
    the columns sum past the provider invoice. But a divided number that looks like a
    measured one is the dishonesty the honesty axes exist to prevent — a buyer reading
    "$2.50 per alt" deserves to know it is half of a run shared with an interview.
    """
    executor, costs, outcomes, runs = _executor()
    runs.upsert(_TENANT, _run("run-shared", agent_name="builder"))
    costs.upsert(_TENANT, _cost("run-shared", usd="5.00"))
    for name in ("alt_created", "interview_taken"):
        outcomes.upsert(
            _TENANT,
            _outcome(
                signal_class=SignalClass.OUTCOME_CONFIRMED,
                tier=BindingTier.EXACT,
                run="run-shared",
                name=name,
            ),
        )

    plan = compile_plan_cost_per_outcome(group_by=[Dimension.OUTCOME_NAME])
    result = executor.run(_TENANT, plan, _WINDOW, outcomes.list_all(_TENANT))

    assert len(result.cells) == 2
    for cell in result.cells:
        # Half of $5.00 — the columns reconcile against the invoice.
        assert cell.numerator_value == Decimal("2.50")
        # ...and the cell admits the number is a split, not a measurement.
        assert cell.shared_attribution_count == 1

    unshared = compile_plan_cost_per_outcome()
    solo = executor.run(_TENANT, unshared, _WINDOW, outcomes.list_all(_TENANT))
    assert solo.cells[0].shared_attribution_count == 1


def test_an_alias_re_joins_cost_spent_under_an_anonymous_key() -> None:
    """The A4 payoff: traffic captured before the entity was known still costs out.

    A session spends real money answering questions while anonymous. It becomes a
    known lead later, and the outcome — booked days after — names only the lead. With
    no alias the anonymous spend is orphaned: the run is invisible to the entity
    lookup, so the numerator falls back to the window total. The alias makes the two
    keys one entity at QUERY time, without rewriting the span that recorded what the
    caller actually sent.
    """
    executor, costs, outcomes, runs = _executor()
    session = ("session_id", "abc")
    lead = ("lead_id", "8172")
    runs.upsert(
        _TENANT,
        Run(
            tenant_id=_TENANT,
            id=RunId("run-anon"),
            agent_name="sdr",
            started_at=datetime(2026, 6, 15, tzinfo=UTC),
            ended_at=None,
            entity_keys=frozenset({session}),
        ),
    )
    runs.upsert(_TENANT, _run("run-unrelated", agent_name="sdr"))
    costs.upsert(_TENANT, _cost("run-anon", usd="4.00"))
    costs.upsert(_TENANT, _cost("run-unrelated", usd="96.00"))
    outcomes.upsert(
        _TENANT,
        _outcome(
            signal_class=SignalClass.OUTCOME_CONFIRMED,
            tier=BindingTier.DETERMINISTIC,
            entity_keys=frozenset({lead}),
        ),
    )

    plan = compile_plan_cost_per_outcome()
    aliases = [EntityAlias(source=session, target=lead)]
    result = executor.run(_TENANT, plan, _WINDOW, outcomes.list_all(_TENANT), aliases=aliases)

    # $4.00 — the anonymous session's spend — not $100.00.
    assert result.cells[0].numerator_value == Decimal("4.00")


def test_without_an_alias_the_anonymous_spend_stays_unjoined() -> None:
    """The same shape with no alias must NOT silently claim the join."""
    executor, costs, outcomes, runs = _executor()
    runs.upsert(
        _TENANT,
        Run(
            tenant_id=_TENANT,
            id=RunId("run-anon"),
            agent_name="sdr",
            started_at=datetime(2026, 6, 15, tzinfo=UTC),
            ended_at=None,
            entity_keys=frozenset({("session_id", "abc")}),
        ),
    )
    costs.upsert(_TENANT, _cost("run-anon", usd="4.00"))
    outcomes.upsert(
        _TENANT,
        _outcome(
            signal_class=SignalClass.OUTCOME_CONFIRMED,
            tier=BindingTier.DETERMINISTIC,
            entity_keys=frozenset({("lead_id", "8172")}),
        ),
    )

    plan = compile_plan_cost_per_outcome()
    result = executor.run(_TENANT, plan, _WINDOW, outcomes.list_all(_TENANT))

    # Nothing resolved, so the honest degrade is the window total — never a
    # confident join we did not earn.
    assert result.cells[0].numerator_value == Decimal("4.00")


def test_a_shared_run_is_not_halved_when_both_outcomes_land_in_one_cell() -> None:
    """The split prevents double-counting ACROSS cells; within one cell there is none.

    Splitting a shared run's cost exists so that grouping by outcome_name does not
    charge the same $5.00 to both the alt_created and interview_taken columns —
    together they would sum past the provider invoice. An UNGROUPED metric puts both
    outcomes in a single cell, where the run's cost appears exactly once, so applying
    the share there under-reports real spend by half: $2.50 of a $5.00 invoice simply
    vanishes.

    Under-reporting is the more dangerous direction. Summing past the invoice is
    caught immediately by a buyer reconciling against their provider bill; summing
    UNDER it looks like good news and is believed.
    """
    executor, costs, outcomes, runs = _executor()
    runs.upsert(_TENANT, _run("run-shared", agent_name="builder"))
    costs.upsert(_TENANT, _cost("run-shared", usd="5.00"))
    for name in ("alt_created", "interview_taken"):
        outcomes.upsert(
            _TENANT,
            _outcome(
                signal_class=SignalClass.OUTCOME_CONFIRMED,
                tier=BindingTier.EXACT,
                run="run-shared",
                name=name,
            ),
        )

    plan = compile_plan_cost_per_outcome()
    result = executor.run(_TENANT, plan, _WINDOW, outcomes.list_all(_TENANT))

    cell = result.cells[0]
    assert cell.denominator_value == 2
    # The whole invoice, counted once.
    assert cell.numerator_value == Decimal("5.00")
    # Still flagged: the per-outcome figure below is a shared run's cost.
    assert cell.shared_attribution_count == 1


# --- adversarial audit (Phase C) --------------------------------------------
# Each of these is an attempt to make the metric state something untrue. Per the
# repo's ratchet rule every dishonesty class found becomes a permanent guard, so
# these stay as tests rather than as a one-off audit report.


def test_a_caller_cannot_promote_its_own_outcome_into_the_denominator() -> None:
    """A candidate-tier outcome must never count, however it is labelled.

    The whole billing-grade distinction collapses if a caller can assert its way in:
    cost per outcome would silently include guesses, and the number would drop
    exactly when attribution got WEAKER — the most flattering possible lie.
    """
    executor, costs, outcomes, runs = _executor()
    runs.upsert(_TENANT, _run("run-1", agent_name="bot"))
    costs.upsert(_TENANT, _cost("run-1", usd="9.00"))
    outcomes.upsert(
        _TENANT,
        _outcome(
            signal_class=SignalClass.OUTCOME_CONFIRMED,
            tier=BindingTier.CANDIDATE,
            run="run-1",
        ),
    )

    result = executor.run(
        _TENANT, compile_plan_cost_per_outcome(), _WINDOW, outcomes.list_all(_TENANT)
    )

    cell = result.cells[0]
    assert cell.denominator_value == 0
    # No denominator means NO ratio — never a fabricated one.
    assert cell.value is None
    assert cell.advisory_excluded_count == 1


def test_a_retracted_outcome_cannot_keep_inflating_the_denominator() -> None:
    """A refunded deal must leave the denominator, and say the metric needs re-emitting.

    Otherwise every retraction permanently improves the reported unit cost: the spend
    stays, the outcome silently stays counted, and cost-per-outcome looks better the
    more customers churn.
    """
    executor, costs, outcomes, runs = _executor()
    runs.upsert(_TENANT, _run("run-1", agent_name="bot"))
    costs.upsert(_TENANT, _cost("run-1", usd="4.00"))
    outcomes.upsert(
        _TENANT,
        _outcome(
            signal_class=SignalClass.OUTCOME_RETRACTED,
            tier=BindingTier.EXACT,
            run="run-1",
        ),
    )

    result = executor.run(
        _TENANT, compile_plan_cost_per_outcome(), _WINDOW, outcomes.list_all(_TENANT)
    )

    assert result.cells[0].denominator_value == 0
    assert result.cells[0].retracted_excluded_count == 1
    assert result.requires_reemit is True


def test_an_alias_cannot_merge_two_different_entities_spend() -> None:
    """Aliasing must not become a way to pull unrelated cost into a unit.

    The closure is the one place where a caller-supplied claim widens what counts as
    "this entity's spend". If an unrelated key resolved through it, a customer could
    make any outcome look arbitrarily cheap by asserting enough aliases.
    """
    executor, costs, outcomes, runs = _executor()
    lead, stranger = ("lead_id", "8172"), ("lead_id", "9999")
    for run_id, key, usd in (("run-lead", lead, "2.00"), ("run-stranger", stranger, "98.00")):
        runs.upsert(
            _TENANT,
            Run(
                tenant_id=_TENANT,
                id=RunId(run_id),
                agent_name="sdr",
                started_at=datetime(2026, 6, 15, tzinfo=UTC),
                ended_at=None,
                entity_keys=frozenset({key}),
            ),
        )
        costs.upsert(_TENANT, _cost(run_id, usd=usd))
    outcomes.upsert(
        _TENANT,
        _outcome(
            signal_class=SignalClass.OUTCOME_CONFIRMED,
            tier=BindingTier.DETERMINISTIC,
            entity_keys=frozenset({lead}),
        ),
    )

    # An alias between two OTHER keys must not drag the stranger's run in.
    unrelated = [EntityAlias(source=("session_id", "s1"), target=("session_id", "s2"))]
    result = executor.run(
        _TENANT,
        compile_plan_cost_per_outcome(),
        _WINDOW,
        outcomes.list_all(_TENANT),
        aliases=unrelated,
    )

    assert result.cells[0].numerator_value == Decimal("2.00")


def test_an_alias_cycle_cannot_hang_or_inflate_a_metric() -> None:
    """Mutually-asserted aliases must terminate and must not multiply the join.

    The closure walk is the one unbounded loop in the query path, and it walks
    caller-supplied data. A cycle that hung would take the dashboard down; a cycle
    that re-counted a run per traversal would inflate the numerator without any
    invalid input ever being rejected.
    """
    executor, costs, outcomes, runs = _executor()
    a, b = ("session_id", "a"), ("lead_id", "b")
    runs.upsert(
        _TENANT,
        Run(
            tenant_id=_TENANT,
            id=RunId("run-a"),
            agent_name="sdr",
            started_at=datetime(2026, 6, 15, tzinfo=UTC),
            ended_at=None,
            entity_keys=frozenset({a}),
        ),
    )
    costs.upsert(_TENANT, _cost("run-a", usd="7.00"))
    outcomes.upsert(
        _TENANT,
        _outcome(
            signal_class=SignalClass.OUTCOME_CONFIRMED,
            tier=BindingTier.DETERMINISTIC,
            entity_keys=frozenset({b}),
        ),
    )

    cyclic = [
        EntityAlias(source=a, target=b),
        EntityAlias(source=b, target=a),
        EntityAlias(source=a, target=b),  # asserted twice for good measure
    ]
    result = executor.run(
        _TENANT,
        compile_plan_cost_per_outcome(),
        _WINDOW,
        outcomes.list_all(_TENANT),
        aliases=cyclic,
    )

    # Counted ONCE despite three edges and a cycle.
    assert result.cells[0].numerator_value == Decimal("7.00")


def test_an_entity_resolving_to_many_runs_counts_each_run_once() -> None:
    """Several runs working one lead sum once each — never once per outcome key.

    The entity path resolves runs per outcome; a naive implementation that appended
    instead of unioning would count a run again for every entity key an outcome
    carries, quietly multiplying the numerator by the width of the key set.
    """
    executor, costs, outcomes, runs = _executor()
    lead, email = ("lead_id", "8172"), ("email", "a@b.c")
    for run_id in ("run-1", "run-2"):
        runs.upsert(
            _TENANT,
            Run(
                tenant_id=_TENANT,
                id=RunId(run_id),
                agent_name="sdr",
                started_at=datetime(2026, 6, 15, tzinfo=UTC),
                ended_at=None,
                entity_keys=frozenset({lead, email}),
            ),
        )
        costs.upsert(_TENANT, _cost(run_id, usd="1.50"))
    outcomes.upsert(
        _TENANT,
        _outcome(
            signal_class=SignalClass.OUTCOME_CONFIRMED,
            tier=BindingTier.DETERMINISTIC,
            entity_keys=frozenset({lead, email}),
        ),
    )

    result = executor.run(
        _TENANT, compile_plan_cost_per_outcome(), _WINDOW, outcomes.list_all(_TENANT)
    )

    # $3.00 total, not $6.00 (two runs x two matching keys).
    assert result.cells[0].numerator_value == Decimal("3.00")


def test_another_tenants_runs_are_never_reachable_through_an_entity() -> None:
    """Entity resolution must not cross the tenant boundary.

    Entity keys are caller-chosen strings, so two customers can easily both use
    `lead_id=1`. If the entity path reached across tenants, one customer's outcome
    would attribute another customer's spend — a cost error and a data leak in the
    same query.
    """
    executor, costs, outcomes, runs = _executor()
    other = TenantId(uuid4())
    lead = ("lead_id", "1")
    for tenant, run_id in ((_TENANT, "mine"), (other, "theirs")):
        runs.upsert(
            tenant,
            Run(
                tenant_id=tenant,
                id=RunId(run_id),
                agent_name="sdr",
                started_at=datetime(2026, 6, 15, tzinfo=UTC),
                ended_at=None,
                entity_keys=frozenset({lead}),
            ),
        )
    costs.upsert(_TENANT, _cost("mine", usd="2.00"))
    outcomes.upsert(
        _TENANT,
        _outcome(
            signal_class=SignalClass.OUTCOME_CONFIRMED,
            tier=BindingTier.DETERMINISTIC,
            entity_keys=frozenset({lead}),
        ),
    )

    result = executor.run(
        _TENANT, compile_plan_cost_per_outcome(), _WINDOW, outcomes.list_all(_TENANT)
    )

    assert result.cells[0].numerator_value == Decimal("2.00")


# ---- call_site -----------------------------------------------------------------------
#
# The dimension the optimization loop is organised around. A call site is one stable
# agent-and-prompt workload, and it is the unit a policy configures, an experiment
# ramps and a deployment is authorised for — so "what does this call site cost per
# outcome" is the question the workload screen exists to answer.


def _cost_at_site(run: str, *, usd: str, call_site_id: str | None) -> CostEvent:
    return _cost(run, usd=usd).model_copy(update={"call_site_id": call_site_id})


def _plan_by_call_site():  # noqa: ANN202 — QueryPlan, inferred
    from valuemaxx.domain import MetricDefinition

    return compile_plan(
        MetricDefinition(
            name="cost_by_call_site",
            numerator="total_cost_usd",
            denominator="verified_outcome_count",
            filters={},
            group_by=("call_site_id",),
        )
    )


def test_group_by_call_site_splits_cost_per_workload() -> None:
    executor, costs, _outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost_at_site("run-1", usd="6.00", call_site_id="cs_triage"))
    costs.upsert(_TENANT, _cost_at_site("run-2", usd="4.00", call_site_id="cs_reply"))

    result = executor.run(_TENANT, _plan_by_call_site(), _WINDOW, ())

    by_site = {dict(cell.group_key)["call_site_id"]: cell for cell in result.cells}
    assert set(by_site) == {"cs_triage", "cs_reply"}
    assert by_site["cs_triage"].numerator_value == Decimal("6.00")
    assert by_site["cs_reply"].numerator_value == Decimal("4.00")


def test_spend_with_no_call_site_is_surfaced_rather_than_dropped() -> None:
    """Most traffic carries no call site until someone declares one, and that spend
    is exactly what a workload screen is for: it is the pool of work not yet under
    optimization. Dropping it would make the page look complete while hiding the
    part with the most left to win."""
    executor, costs, _outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost_at_site("run-1", usd="6.00", call_site_id="cs_triage"))
    costs.upsert(_TENANT, _cost_at_site("run-2", usd="4.00", call_site_id=None))

    result = executor.run(_TENANT, _plan_by_call_site(), _WINDOW, ())

    by_site = {dict(cell.group_key)["call_site_id"]: cell for cell in result.cells}
    assert by_site["unassigned"].numerator_value == Decimal("4.00")


def test_call_site_is_a_grammar_dimension() -> None:
    from valuemaxx.metrics.grammar import ALLOWED_DIMENSIONS

    assert "call_site_id" in ALLOWED_DIMENSIONS


# ---- time buckets --------------------------------------------------------------------
#
# Every trend line depends on these, and there is one trap that makes a naive
# implementation quietly wrong.
#
# Cost-per-outcome is a UNIT cost: the spend on the runs that succeeded, over the
# number that succeeded. An outcome routinely lands days after the run that earned
# it — that lag is the reason this product exists. So if cost buckets by the cost
# event's own time and outcomes bucket by theirs, a run on Monday whose deal closes
# on Thursday produces two wrong cells: Monday with spend and no outcome (an
# infinite unit cost, or a null), and Thursday with an outcome and no spend (a free
# one). Both are worse than not drawing the line.
#
# So an outcome is bucketed by the time of the RUN it bound to. The unit cost then
# lands in the period the work happened, which is the period a reader is deciding
# about.

from datetime import timedelta  # noqa: E402


def _cost_at(run: str, *, usd: str, when: datetime) -> CostEvent:
    return _cost(run, usd=usd).model_copy(update={"occurred_at": when})


def _confirmed_outcome(run: str, *, when: datetime) -> OutcomeEvent:
    return _outcome(
        signal_class=SignalClass.OUTCOME_CONFIRMED, tier=BindingTier.EXACT, run=run
    ).model_copy(update={"occurred_at": when})


def _plan_by_day():  # noqa: ANN202 — QueryPlan, inferred
    from valuemaxx.domain import MetricDefinition

    return compile_plan(
        MetricDefinition(
            name="cost_per_outcome_by_day",
            numerator="total_cost_usd",
            denominator="verified_outcome_count",
            filters={},
            group_by=("day",),
        )
    )


_MONDAY = datetime(2026, 6, 1, 9, 30, tzinfo=UTC)


def test_cost_buckets_into_the_day_it_was_spent() -> None:
    executor, costs, _outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost_at("run-1", usd="6.00", when=_MONDAY))
    costs.upsert(_TENANT, _cost_at("run-2", usd="4.00", when=_MONDAY + timedelta(days=1)))

    result = executor.run(_TENANT, _plan_by_day(), _WINDOW, ())

    by_day = {dict(cell.group_key)["day"]: cell for cell in result.cells}
    assert set(by_day) == {"2026-06-01", "2026-06-02"}
    assert by_day["2026-06-01"].numerator_value == Decimal("6.00")


def test_a_late_outcome_is_counted_in_the_day_its_work_happened() -> None:
    """The trap. A run on Monday whose outcome lands on Thursday must produce ONE
    cell — Monday, with both the spend and the outcome. Bucketing the outcome by
    its own timestamp would give Monday an infinite unit cost and Thursday a free
    one, and both numbers would be believed."""
    executor, costs, _outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost_at("run-1", usd="6.00", when=_MONDAY))
    late = _confirmed_outcome("run-1", when=_MONDAY + timedelta(days=3))

    result = executor.run(_TENANT, _plan_by_day(), _WINDOW, [late])

    by_day = {dict(cell.group_key)["day"]: cell for cell in result.cells}
    assert set(by_day) == {"2026-06-01"}
    assert by_day["2026-06-01"].denominator_value == 1
    assert by_day["2026-06-01"].value == Decimal("6.00")


def test_an_outcome_whose_run_is_outside_the_window_uses_its_own_day() -> None:
    """The honest degrade. With no cost event to anchor it, the outcome's own time
    is the only thing we know — better a cell in roughly the right place than the
    event vanishing from every bucket."""
    executor, _costs, _outcomes, _runs = _executor()
    orphan = _confirmed_outcome("run-elsewhere", when=_MONDAY)

    result = executor.run(_TENANT, _plan_by_day(), _WINDOW, [orphan])

    assert {dict(cell.group_key)["day"] for cell in result.cells} == {"2026-06-01"}


def test_weeks_start_on_monday() -> None:
    """ISO weeks. A week that starts on Sunday shifts every point by a day against
    every other tool the reader has open."""
    executor, costs, _outcomes, _runs = _executor()
    from valuemaxx.domain import MetricDefinition

    # Monday 1 June 2026 and the Sunday after it are the same ISO week.
    costs.upsert(_TENANT, _cost_at("run-1", usd="6.00", when=_MONDAY))
    costs.upsert(_TENANT, _cost_at("run-2", usd="4.00", when=_MONDAY + timedelta(days=6)))
    plan = compile_plan(
        MetricDefinition(
            name="cost_by_week",
            numerator="total_cost_usd",
            denominator="verified_outcome_count",
            filters={},
            group_by=("week",),
        )
    )

    result = executor.run(_TENANT, plan, _WINDOW, ())

    by_week = {dict(cell.group_key)["week"]: cell for cell in result.cells}
    assert set(by_week) == {"2026-W23"}
    assert by_week["2026-W23"].numerator_value == Decimal("10.00")


def test_months_bucket_by_calendar_month() -> None:
    executor, costs, _outcomes, _runs = _executor()
    from valuemaxx.domain import MetricDefinition

    costs.upsert(_TENANT, _cost_at("run-1", usd="6.00", when=_MONDAY))
    costs.upsert(_TENANT, _cost_at("run-2", usd="4.00", when=_MONDAY + timedelta(days=40)))
    wide = MetricWindow(
        start=datetime(2026, 6, 1, tzinfo=UTC), end=datetime(2026, 8, 1, tzinfo=UTC)
    )
    plan = compile_plan(
        MetricDefinition(
            name="cost_by_month",
            numerator="total_cost_usd",
            denominator="verified_outcome_count",
            filters={},
            group_by=("month",),
        )
    )

    result = executor.run(_TENANT, plan, wide, ())

    assert {dict(c.group_key)["month"] for c in result.cells} == {"2026-06", "2026-07"}


def test_a_bucket_composes_with_another_dimension() -> None:
    """A trend line per model is the actual shape of the question."""
    executor, costs, _outcomes, _runs = _executor()
    from valuemaxx.domain import MetricDefinition

    costs.upsert(
        _TENANT, _cost_at("run-1", usd="6.00", when=_MONDAY).model_copy(update={"model": "opus"})
    )
    costs.upsert(
        _TENANT, _cost_at("run-2", usd="1.00", when=_MONDAY).model_copy(update={"model": "haiku"})
    )
    plan = compile_plan(
        MetricDefinition(
            name="cost_by_day_and_model",
            numerator="total_cost_usd",
            denominator="verified_outcome_count",
            filters={},
            group_by=("day", "model"),
        )
    )

    result = executor.run(_TENANT, plan, _WINDOW, ())

    keyed = {(dict(c.group_key)["day"], dict(c.group_key)["model"]): c for c in result.cells}
    assert keyed[("2026-06-01", "opus")].numerator_value == Decimal("6.00")
    assert keyed[("2026-06-01", "haiku")].numerator_value == Decimal("1.00")


# ---- a cell's denominator belongs to that cell ---------------------------------------
#
# Cost-per-outcome is a unit cost: the spend on the runs that succeeded, over the
# number that succeeded. `_numerator_events` already narrows the numerator to the
# producing runs. The denominator has to be narrowed the same way, and it was not.
#
# Grouping by any dimension that PARTITIONS SPEND — a call site, an agent — gave
# every cell the whole window's outcome count, because an outcome carries no call
# site of its own and so matched every cell. Two workloads, four outcomes between
# them, and both cells reported four. The cheap workload then looks four times
# cheaper per outcome than it is, and the expensive one four times cheaper too.
#
# Found by rendering the workloads screen against real data, not by a test.


def _plan_by_call_site_with_outcomes():  # noqa: ANN202 — QueryPlan, inferred
    from valuemaxx.domain import MetricDefinition

    return compile_plan(
        MetricDefinition(
            name="cost_per_outcome_by_call_site",
            numerator="total_cost_usd",
            denominator="verified_outcome_count",
            filters={},
            group_by=("call_site_id",),
        )
    )


def test_each_call_site_counts_only_its_own_outcomes() -> None:
    executor, costs, _outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost_at_site("run-a", usd="6.00", call_site_id="cs_triage"))
    costs.upsert(_TENANT, _cost_at_site("run-b", usd="2.00", call_site_id="cs_reply"))
    produced = [
        _confirmed_outcome("run-a", when=_MONDAY),
        _confirmed_outcome("run-b", when=_MONDAY),
    ]

    result = executor.run(_TENANT, _plan_by_call_site_with_outcomes(), _WINDOW, produced)

    by_site = {dict(c.group_key)["call_site_id"]: c for c in result.cells}
    assert by_site["cs_triage"].denominator_value == 1
    assert by_site["cs_reply"].denominator_value == 1
    # And therefore the unit cost is each workload's own, not a blend.
    assert by_site["cs_triage"].value == Decimal("6.00")
    assert by_site["cs_reply"].value == Decimal("2.00")


def test_the_same_holds_for_agents() -> None:
    """Not a call-site quirk: any dimension that partitions spend had it."""
    executor, costs, _outcomes, runs = _executor()
    runs.upsert(_TENANT, _run("run-a", agent_name="researcher"))
    runs.upsert(_TENANT, _run("run-b", agent_name="writer"))
    costs.upsert(_TENANT, _cost("run-a", usd="6.00"))
    costs.upsert(_TENANT, _cost("run-b", usd="2.00"))
    produced = [
        _confirmed_outcome("run-a", when=_MONDAY),
        _confirmed_outcome("run-b", when=_MONDAY),
    ]

    result = executor.run(_TENANT, compile_plan_grouped_by_agent_cost(), _WINDOW, produced)

    by_agent = {dict(c.group_key)["agent_name"]: c for c in result.cells}
    assert by_agent["researcher"].denominator_value == 1
    assert by_agent["writer"].denominator_value == 1


def test_an_outcome_with_no_captured_cost_leaves_the_denominator() -> None:
    """Dividing by it assumes it cost nothing, which understates the unit cost —
    the direction that looks like good news and gets believed.

    Two outcomes and cost for one run: the honest unit cost is what the ONE
    measurable outcome cost, with the other reported as unmeasured. Dividing $6 by
    two says $3 each, and that is a number nobody can reconcile."""
    executor, costs, _outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-a", usd="6.00"))
    produced = [
        _confirmed_outcome("run-a", when=_MONDAY),
        _confirmed_outcome("run-orphan", when=_MONDAY),
    ]

    result = executor.run(_TENANT, compile_plan_cost_per_outcome(), _WINDOW, produced)

    cell = result.cells[0]
    assert cell.denominator_value == 1
    assert cell.value == Decimal("6.00")
    # Excluded, never hidden: the gap is the interesting part.
    assert cell.uncosted_excluded_count == 1


def test_grouping_by_outcome_name_alone_is_unaffected() -> None:
    """Outcomes key themselves by name, so those cells were always their own."""
    executor, costs, _outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-a", usd="6.00"))
    produced = [
        _confirmed_outcome("run-a", when=_MONDAY).model_copy(update={"name": "resolved"}),
        _confirmed_outcome("run-a", when=_MONDAY).model_copy(update={"name": "escalated"}),
    ]

    result = executor.run(
        _TENANT, compile_plan_cost_per_outcome([Dimension.OUTCOME_NAME]), _WINDOW, produced
    )

    by_name = {dict(c.group_key)["outcome_name"]: c for c in result.cells}
    assert by_name["resolved"].denominator_value == 1
    assert by_name["escalated"].denominator_value == 1


# ---- filters are applied, or refused ------------------------------------------------
#
# The grammar used to accept EVERY dimension as a filter field while the executor
# implemented two of them. A caller filtering by outcome_name got the whole
# window's data back and no indication that their filter had been dropped — the
# worst shape a bug can take here, because the number looks like an answer to the
# question that was asked.
#
# Now the allowlist is exactly what the executor applies, held by a parity guard,
# so anything else is a loud grammar error instead of a quiet wrong answer.


def test_every_allowed_filter_field_is_applied_by_the_executor() -> None:
    """The parity contract. Widening the grammar without teaching the executor is
    how the silent-drop returns."""
    from valuemaxx.metrics.executor import handled_filters
    from valuemaxx.metrics.grammar import ALLOWED_FILTER_FIELDS

    assert {field.value for field in handled_filters()} == ALLOWED_FILTER_FIELDS


def test_a_filter_the_executor_cannot_apply_is_refused() -> None:
    import pytest
    from valuemaxx.domain import MetricDefinition
    from valuemaxx.metrics.errors import MetricGrammarError

    with pytest.raises(MetricGrammarError, match="filter"):
        compile_plan(
            MetricDefinition(
                name="by_week",
                numerator="total_cost_usd",
                denominator="verified_outcome_count",
                filters={"week": "2026-W23"},
                group_by=(),
            )
        )


def _plan_filtered(field: str, value: str):  # noqa: ANN202 — QueryPlan, inferred
    from valuemaxx.domain import MetricDefinition

    return compile_plan(
        MetricDefinition(
            name="filtered",
            numerator="total_cost_usd",
            denominator="verified_outcome_count",
            filters={field: value},
            group_by=(),
        )
    )


def test_filtering_by_call_site_narrows_the_spend() -> None:
    executor, costs, _outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost_at_site("run-a", usd="6.00", call_site_id="cs_triage"))
    costs.upsert(_TENANT, _cost_at_site("run-b", usd="2.00", call_site_id="cs_reply"))

    result = executor.run(_TENANT, _plan_filtered("call_site_id", "cs_triage"), _WINDOW, ())

    assert result.cells[0].numerator_value == Decimal("6.00")


def test_filtering_by_outcome_name_narrows_both_sides() -> None:
    """Both sides, or the ratio is a numerator for one outcome over a denominator
    for all of them."""
    executor, costs, _outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-a", usd="6.00"))
    costs.upsert(_TENANT, _cost("run-b", usd="2.00"))
    produced = [
        _confirmed_outcome("run-a", when=_MONDAY).model_copy(update={"name": "resolved"}),
        _confirmed_outcome("run-b", when=_MONDAY).model_copy(update={"name": "escalated"}),
    ]

    result = executor.run(_TENANT, _plan_filtered("outcome_name", "resolved"), _WINDOW, produced)

    cell = result.cells[0]
    assert cell.denominator_value == 1
    assert cell.numerator_value == Decimal("6.00")


# ---- a unit cost with no cost is unknown, not zero -----------------------------------
#
# An outcome POSTs immediately; cost spans are batched. So the attribution layer
# registers a caller-asserted run on first sight, which makes binding
# order-independent — and, deliberately, cannot tell an EARLY run id from a
# DANGLING one. Both bind at `exact`.
#
# The consequence landed here: a cell with outcomes and no attributable spend
# reported `$0.00 per outcome` with `minimum_tier: exact`. That is a confident,
# billing-grade zero — the single worst number this product can print. A customer
# whose run-id plumbing is wrong reads "your outcomes cost nothing" and believes
# it, because of the label.
#
# Zero attributable cost means the cost is not known yet, so the value is null and
# the console renders "insufficient" rather than a free lunch. Found by posting an
# outcome for a run that was never captured and reading the dashboard.


def test_outcomes_with_no_attributable_spend_report_no_unit_cost() -> None:
    """The whole cell is unmeasurable: the only outcome names a run nothing was ever
    captured for. It leaves the denominator as uncosted, and the value is null —
    NOT Decimal(0), which would read as a free lunch carrying an `exact` label."""
    executor, _costs, _outcomes, _runs = _executor()
    produced = [_confirmed_outcome("run-never-captured", when=_MONDAY)]

    result = executor.run(_TENANT, compile_plan_cost_per_outcome(), _WINDOW, produced)

    cell = result.cells[0]
    assert cell.denominator_value == 0
    assert cell.uncosted_excluded_count == 1
    assert cell.value is None


def test_a_genuinely_measured_zero_is_still_reported() -> None:
    """The narrow case this must not swallow: spend WAS attributed and it rounds to
    zero. That is a measurement, and hiding it would be its own dishonesty."""
    executor, costs, _outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-a", usd="0.00"))
    produced = [_confirmed_outcome("run-a", when=_MONDAY)]

    result = executor.run(_TENANT, compile_plan_cost_per_outcome(), _WINDOW, produced)

    assert result.cells[0].value == Decimal(0)


def test_a_count_metric_is_unaffected() -> None:
    """Only a COST ratio is meaningless without cost. Counting outcomes over
    attempts is a perfectly good zero."""
    from valuemaxx.domain import MetricDefinition

    executor, _costs, _outcomes, _runs = _executor()
    plan = compile_plan(
        MetricDefinition(
            name="volume",
            numerator="outcome_count",
            denominator="attempt_count",
            filters={},
            group_by=(),
        )
    )

    result = executor.run(_TENANT, plan, _WINDOW, [])

    assert result.cells[0].value is None  # zero denominator, not the new rule


def test_uncosted_outcomes_are_zero_when_everything_is_measured() -> None:
    """The ordinary case must stay ordinary — no phantom exclusions."""
    executor, costs, _outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-a", usd="6.00"))
    produced = [_confirmed_outcome("run-a", when=_MONDAY)]

    result = executor.run(_TENANT, compile_plan_cost_per_outcome(), _WINDOW, produced)

    assert result.cells[0].uncosted_excluded_count == 0
    assert result.cells[0].value == Decimal("6.00")


def test_a_count_metric_keeps_counting_uncosted_outcomes() -> None:
    """ "How many outcomes did we see" is answerable without any cost at all. Only a
    COST ratio needs the spend to exist."""
    from valuemaxx.domain import MetricDefinition

    executor, _costs, _outcomes, _runs = _executor()
    plan = compile_plan(
        MetricDefinition(
            name="volume",
            numerator="outcome_count",
            denominator="attempt_count",
            filters={},
            group_by=(),
        )
    )
    produced = [_confirmed_outcome("run-orphan", when=_MONDAY)]

    result = executor.run(_TENANT, plan, _WINDOW, produced)

    assert result.cells[0].numerator_value == Decimal(1)


# ---- an attempt whose usage could not be read is not a free attempt ------------------
#
# The third route to the same confident zero, found by driving a real call through
# the gateway into the backend and reading the metric.
#
# A provider error carries no usage block, so the gateway records the attempt with
# zero tokens and `partial_recovered=True` — deliberately, because dropping failed
# attempts would leave the error-rate rollback signal seeing only successful
# traffic. That flag means "we could not read the usage", which is exactly cost
# UNKNOWN. The metric ignored the label and divided by it, printing `0E-10 per
# outcome` under an `exact` tier.


def _unmeasured(run: str) -> CostEvent:
    """An attempt the gateway captured but could not price — a provider error."""
    return _cost(run, usd="0").model_copy(
        update={
            "partial_recovered": True,
            "tokens": TokenVector(
                input_uncached=0,
                cache_read=0,
                cache_write_5m=0,
                cache_write_1h=0,
                output=0,
                reasoning=0,
            ),
        }
    )


def test_an_outcome_backed_only_by_unreadable_attempts_has_no_unit_cost() -> None:
    executor, costs, _outcomes, _runs = _executor()
    costs.upsert(_TENANT, _unmeasured("run-a"))
    produced = [_confirmed_outcome("run-a", when=_MONDAY)]

    result = executor.run(_TENANT, compile_plan_cost_per_outcome(), _WINDOW, produced)

    assert result.cells[0].value is None


def test_one_readable_attempt_is_enough_to_measure() -> None:
    """A run that retried — one failure, one success — has a real, measurable cost.
    The failure adds nothing and takes nothing away."""
    executor, costs, _outcomes, _runs = _executor()
    costs.upsert(_TENANT, _unmeasured("run-a"))
    costs.upsert(_TENANT, _cost("run-a", usd="6.00"))
    produced = [_confirmed_outcome("run-a", when=_MONDAY)]

    result = executor.run(_TENANT, compile_plan_cost_per_outcome(), _WINDOW, produced)

    assert result.cells[0].value == Decimal("6.00")


def test_a_partial_recovery_that_did_recover_usage_still_counts() -> None:
    """`partial_recovered` on its own is not "unmeasured" — a client disconnect
    often still yields a terminal usage block, and that is a real measurement."""
    executor, costs, _outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-a", usd="6.00").model_copy(update={"partial_recovered": True}))
    produced = [_confirmed_outcome("run-a", when=_MONDAY)]

    result = executor.run(_TENANT, compile_plan_cost_per_outcome(), _WINDOW, produced)

    assert result.cells[0].value == Decimal("6.00")


# ---- grouping by a customer's own entity ---------------------------------------------
#
# "What does one form cost?" is the first question a real customer asked, and it
# could not be answered. The gateway already carries `x-vmx-entity-form_id` onto
# every span and the Run stores it — but there was no dimension to group by, so
# the data went in and nothing could read it back out.
#
# Entity names are the CUSTOMER's vocabulary, so this cannot be an enum. The
# closed allowlist is preserved where it matters: the `entity:` prefix is a
# membership check, and the name after it is charset-validated, so nothing
# user-supplied reaches a query as anything but a compared value.


def _plan_by_entity(name: str = "entity:form_id"):  # noqa: ANN202 — QueryPlan, inferred
    from valuemaxx.domain import MetricDefinition

    return compile_plan(
        MetricDefinition(
            name="cost_per_form",
            numerator="total_cost_usd",
            denominator="verified_outcome_count",
            filters={},
            group_by=(name,),
        )
    )


def test_cost_splits_by_the_customers_own_entity() -> None:
    executor, costs, _outcomes, runs = _executor()
    runs.upsert(
        _TENANT,
        _run("run-a", agent_name=None).model_copy(
            update={"entity_keys": frozenset({("form_id", "fdef_alpha")})}
        ),
    )
    runs.upsert(
        _TENANT,
        _run("run-b", agent_name=None).model_copy(
            update={"entity_keys": frozenset({("form_id", "fdef_beta")})}
        ),
    )
    costs.upsert(_TENANT, _cost("run-a", usd="6.00"))
    costs.upsert(_TENANT, _cost("run-b", usd="2.00"))
    produced = [
        _confirmed_outcome("run-a", when=_MONDAY),
        _confirmed_outcome("run-b", when=_MONDAY),
    ]

    result = executor.run(_TENANT, _plan_by_entity(), _WINDOW, produced)

    by_form = {dict(c.group_key)["entity:form_id"]: c for c in result.cells}
    assert by_form["fdef_alpha"].value == Decimal("6.00")
    assert by_form["fdef_beta"].value == Decimal("2.00")


def test_spend_carrying_no_such_entity_is_surfaced_not_dropped() -> None:
    """Same call as `call_site_id`: work that never named a form is exactly what a
    per-form view is missing, so hiding it would make the page look complete."""
    executor, costs, _outcomes, runs = _executor()
    runs.upsert(
        _TENANT,
        _run("run-a", agent_name=None).model_copy(
            update={"entity_keys": frozenset({("form_id", "fdef_alpha")})}
        ),
    )
    costs.upsert(_TENANT, _cost("run-a", usd="6.00"))
    costs.upsert(_TENANT, _cost("run-b", usd="2.00"))

    result = executor.run(_TENANT, _plan_by_entity(), _WINDOW, ())

    by_form = {dict(c.group_key)["entity:form_id"] for c in result.cells}
    assert by_form == {"fdef_alpha", "unassigned"}


def test_an_entity_name_that_is_not_a_plain_token_is_refused() -> None:
    """The value space is customer data; the NAME space is not. Anything outside a
    plain token would be a caller shaping the query rather than filtering it."""
    import pytest
    from valuemaxx.metrics.errors import MetricGrammarError

    for bad in ("entity:", "entity:Form Id", "entity:form-id;drop", "entity:" + "x" * 64):
        with pytest.raises(MetricGrammarError):
            _plan_by_entity(bad)


def test_a_fixed_dimension_is_unaffected() -> None:
    executor, costs, _outcomes, _runs = _executor()
    costs.upsert(_TENANT, _cost("run-a", usd="6.00", model="opus"))

    result = executor.run(_TENANT, compile_plan_cost_per_outcome([Dimension.MODEL]), _WINDOW, ())

    assert dict(result.cells[0].group_key)["model"] == "opus"
