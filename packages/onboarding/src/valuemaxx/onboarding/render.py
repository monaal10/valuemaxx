"""RENDER — deterministic YAML/markdown rendering of a proposal (design §7).

Renders a reviewed :class:`~valuemaxx.onboarding.capabilities.Proposal` to the config
artifacts the SDK reads:

* :func:`render_outcomes_yaml` — the ``outcomes.yaml`` body. Deterministic: rules are
  stable-sorted by name and keys are emitted in a fixed order, with **no timestamps**,
  so the same proposal always renders byte-identical (a clean diff). Round-trips
  through :func:`yaml.safe_load`.
* :func:`render_shared_costs_yaml` — the ``shared_costs.yaml`` body, or ``None`` when
  the proposal has no Tier-2/3 inputs (M6 — an omitted file, never a fabricated zero).
* :func:`render_agents_md_snippet` — a short ``AGENTS.md`` note pointing the user's
  coding agent at the generated config.
* :func:`render_eval_workflow` — the ``.github/workflows/valuemaxx-eval.yml`` stub that
  makes a customer's eval suite dispatchable.

Every rendered string is passed through :func:`~valuemaxx.onboarding.redact.redact`
so no secret can reach the YAML, even if one slipped through an upstream field.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import yaml
from valuemaxx.onboarding.redact import redact

if TYPE_CHECKING:
    from valuemaxx.onboarding.capabilities import OutcomeRuleCandidate, Proposal


def _rule_mapping(rule: OutcomeRuleCandidate) -> dict[str, object]:
    """The ordered, redacted mapping for one outcome rule (deterministic key order)."""
    mapping: dict[str, object] = {
        "name": redact(rule.name),
        "match_kind": rule.match_kind,
        "match_target": redact(rule.match_target),
        "when": redact(rule.when),
        "signal": rule.signal.value,
        "tier": rule.tier.value,
    }
    if rule.run_id_injection is not None:
        inj = rule.run_id_injection
        mapping["run_id_injection"] = {
            "system": redact(inj.system),
            "target_field": redact(inj.target_field),
            "write_site": redact(inj.write_site),
        }
    if rule.warnings:
        mapping["warnings"] = [redact(w) for w in rule.warnings]
    return mapping


def _dump(payload: object) -> str:
    """Deterministic YAML dump: sorted keys, block style, no timestamps, redacted."""
    text = yaml.safe_dump(payload, sort_keys=True, default_flow_style=False, allow_unicode=True)
    return redact(text)


def render_outcomes_yaml(proposal: Proposal) -> str:
    """Render the ``outcomes.yaml`` body for ``proposal`` (deterministic, secret-free).

    Rules are stable-sorted by name so re-rendering an unchanged proposal yields a
    byte-identical document (a clean review diff). Round-trips via ``yaml.safe_load``.
    """
    rules = sorted(proposal.rules, key=lambda r: r.name)
    payload: dict[str, object] = {
        "version": 1,
        "outcomes": [_rule_mapping(rule) for rule in rules],
        "entity_ids": sorted(redact(e) for e in proposal.entity_ids),
    }
    return _dump(payload)


def render_shared_costs_yaml(proposal: Proposal) -> str | None:
    """Render ``shared_costs.yaml``, or ``None`` when the proposal has no Tier-2/3 inputs.

    Absent inputs means no file (M6): we publish Tier-1 measured only and never emit a
    placeholder that could read as a complete allocation.
    """
    if not proposal.shared_costs_present:
        return None
    payload: dict[str, object] = {
        "version": 1,
        "shared_costs": [],
        "note": "operator-supplied Tier-2/3 inputs (GPU seconds, monthly bills) go here",
    }
    return _dump(payload)


def render_agents_md_snippet(proposal: Proposal) -> str:
    """Render a short AGENTS.md note pointing the user's coding agent at the config."""
    names = ", ".join(sorted(redact(r.name) for r in proposal.rules)) or "(none)"
    return (
        "## valuemaxx outcomes\n\n"
        "This repo declares cost-per-outcome rules in `outcomes.yaml` (read by the "
        "valuemaxx SDK at `init()`). Proposed outcomes: "
        f"{names}.\n\n"
        "These rules are UNCONFIRMED until a human reviews the generated diff.\n"
    )


__all__ = [
    "render_agents_md_snippet",
    "render_outcomes_yaml",
    "render_shared_costs_yaml",
]


# The reusable workflow that holds everything real. Their repo gets a stub that calls
# it, so the job protocol, gateway routing and result schema can all be revised without
# a second PR into every customer repository. Without this indirection, every protocol
# change is a fleet-wide migration.
_RUNNER_WORKFLOW = "monaal10/valuemaxx/.github/workflows/eval-runner.yml"


def render_eval_workflow(*, runner_ref: str) -> str:
    """Render the workflow stub that makes a customer's eval suite dispatchable.

    ``workflow_dispatch`` fires only a file that ALREADY exists on the default branch
    and declares that trigger. There is no GitHub API that runs an arbitrary command in
    a runner, which is why setup needs this file merged once and why it is worth keeping
    to a few lines that never change.

    Args:
        runner_ref: the tag of our reusable workflow to pin to.

    Returns:
        The YAML body of ``.github/workflows/valuemaxx-eval.yml``.

    Raises:
        ValueError: ``runner_ref`` is a branch rather than a pinned tag. A floating ref
            means our next push silently changes what runs inside their CI, on their
            runner, spending their money.
    """
    if not runner_ref.startswith("v") or runner_ref in {"main", "master"}:
        raise ValueError(f"runner_ref must be a pinned tag (e.g. 'v1'), got {runner_ref!r}")
    workflow = {
        "name": "valuemaxx eval",
        # Quoted so YAML 1.1's boolean `on` does not parse as True.
        "on": {
            "workflow_dispatch": {
                "inputs": {
                    "experiment_id": {"required": True, "type": "string"},
                    "job_token": {"required": True, "type": "string"},
                }
            }
        },
        "jobs": {
            "eval": {
                "uses": f"{_RUNNER_WORKFLOW}@{runner_ref}",
                "with": {
                    "experiment_id": "${{ inputs.experiment_id }}",
                    "job_token": "${{ inputs.job_token }}",
                },
                # Their provider keys stay theirs: inherited by the job, used by their
                # own code, never sent to us.
                "secrets": "inherit",
            }
        },
    }
    return redact(_dump(workflow))
