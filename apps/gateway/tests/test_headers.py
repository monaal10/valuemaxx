"""The gateway's request contract — what a caller can say with headers alone.

Ported case-for-case from the TypeScript gateway. Two behaviours here are subtle
enough to be worth stating plainly:

**Variant assignment is a pure function of (experiment, run id).** A unit of work
is many calls. A run that draws arm A on its first call and arm B on its second has
been served by both models, so its outcome belongs to neither and the experiment
measures a blend instead of a comparison. Hashing gives stability with no state and
no coordination between processes.

**The experiment name is folded into the hash.** Sharing one hash across experiments
would put the same runs in the first arm of every one of them, silently inheriting
each experiment's selection effects into the next.
"""

from __future__ import annotations

from valuemaxx.gateway.headers import (
    CaptureIntent,
    assign_variant,
    forwardable_headers,
    read_intent,
    with_assigned_variant,
)


def _intent(headers: dict[str, str], minted: str = "run_minted") -> CaptureIntent:
    return read_intent(headers, mint_id=lambda: minted)


# ---- reading intent ---------------------------------------------------------------


def test_an_explicit_run_id_is_used_as_given() -> None:
    intent = _intent({"x-vmx-run-id": "  order_991  "})

    assert intent.run_id == "order_991"
    assert intent.run_id_was_minted is False


def test_a_missing_run_id_is_minted_and_flagged_for_echo() -> None:
    intent = _intent({})

    assert intent.run_id == "run_minted"
    assert intent.run_id_was_minted is True


def test_w3c_baggage_supplies_the_run_id_when_the_header_is_absent() -> None:
    """Existing tracing setups already carry it; we should not ask twice."""
    intent = _intent({"baggage": "other=1,valuemaxx.run_id=order_42,more=2"})

    assert intent.run_id == "order_42"
    assert intent.run_id_was_minted is False


def test_baggage_properties_are_stripped_and_the_value_is_decoded() -> None:
    intent = _intent({"baggage": "valuemaxx.run_id=order%2F42;prop=x"})

    assert intent.run_id == "order/42"


def test_an_explicit_header_beats_baggage() -> None:
    intent = _intent({"x-vmx-run-id": "explicit", "baggage": "valuemaxx.run_id=from_baggage"})

    assert intent.run_id == "explicit"


def test_entity_headers_become_keys_with_underscores() -> None:
    intent = _intent({"x-vmx-entity-customer-id": "cus_9F2a", "x-vmx-entity-lead": "8172"})

    assert intent.entity_keys == {"customer_id": "cus_9F2a", "lead": "8172"}


def test_an_empty_entity_header_is_ignored() -> None:
    """An empty value is a missing id, not an id of empty string."""
    assert _intent({"x-vmx-entity-customer-id": ""}).entity_keys == {}


def test_truthy_flags_accept_the_three_spellings_people_actually_use() -> None:
    for raw in ("1", "true", "TRUE", "on", "On"):
        assert _intent({"x-vmx-bypass": raw}).bypass_optimization is True
    for raw in ("0", "false", "no", "", "yes"):
        assert _intent({"x-vmx-bypass": raw}).bypass_optimization is False


def test_content_capture_is_off_unless_explicitly_asked_for() -> None:
    assert _intent({}).capture_content is False
    assert _intent({"x-vmx-capture-content": "true"}).capture_content is True


def test_variants_are_trimmed_and_blanks_dropped() -> None:
    intent = _intent({"x-vmx-variants": " control , haiku ,, "})

    assert intent.variants == ("control", "haiku")


def test_no_key_means_no_capture_but_the_request_still_flows() -> None:
    assert _intent({}).key is None
    assert _intent({"x-vmx-key": " vmx_abc "}).key == "vmx_abc"


# ---- forwarding -------------------------------------------------------------------


def test_every_vmx_header_is_stripped_before_forwarding() -> None:
    out = forwardable_headers(
        {
            "authorization": "Bearer sk-provider",
            "content-type": "application/json",
            "x-vmx-key": "vmx_abc",
            "x-vmx-run-id": "order_1",
            "X-VMX-Agent": "support-bot",
        }
    )

    assert "authorization" in out
    assert not any(k.lower().startswith("x-vmx-") for k in out)


def test_host_and_content_length_are_dropped() -> None:
    """Host names the gateway; forwarding it routes the request somewhere unintended."""
    out = forwardable_headers({"host": "gw.valuemaxx.com", "content-length": "42", "a": "b"})

    lowered = {k.lower() for k in out}
    assert "host" not in lowered
    assert "content-length" not in lowered
    assert "a" in lowered


def test_accept_encoding_is_dropped_so_the_body_arrives_readable() -> None:
    """We must read the response to count tokens; a compressed body defeats that."""
    out = forwardable_headers({"accept-encoding": "gzip, br", "a": "b"})

    assert "accept-encoding" not in {k.lower() for k in out}


# ---- variant assignment -----------------------------------------------------------


def test_assignment_is_stable_for_a_run() -> None:
    arms = ("control", "haiku")
    first = assign_variant("order_991", "haiku-vs-opus", arms)

    assert first is not None
    for _ in range(20):
        assert assign_variant("order_991", "haiku-vs-opus", arms) == first


def test_two_experiments_do_not_correlate() -> None:
    """Sharing one hash would inherit each experiment's selection effects."""
    arms = ("a", "b")
    runs = [f"run_{i}" for i in range(400)]
    same = sum(
        1 for r in runs if assign_variant(r, "exp-one", arms) == assign_variant(r, "exp-two", arms)
    )
    # Independent assignments agree about half the time. Perfect agreement would
    # mean the experiment name is not in the hash at all.
    assert 0.35 < same / len(runs) < 0.65


def test_assignment_spreads_across_the_arms() -> None:
    arms: tuple[str, ...] = ("a", "b", "c")
    counts: dict[str, int] = dict.fromkeys(arms, 0)
    for i in range(600):
        arm = assign_variant(f"run_{i}", "exp", arms)
        assert arm is not None
        counts[arm] += 1

    assert all(count > 120 for count in counts.values())


def test_nothing_to_assign_yields_nothing() -> None:
    assert assign_variant("run", "", ("a",)) is None
    assert assign_variant("run", "exp", ()) is None


# ---- the assignment rules ---------------------------------------------------------


def test_a_host_supplied_variant_always_wins() -> None:
    """The host ran the model. Relabelling would make the record disagree with reality."""
    intent = _intent(
        {"x-vmx-experiment": "exp", "x-vmx-variant": "host-chose", "x-vmx-variants": "a,b"}
    )
    assigned = with_assigned_variant(intent, intent.variants)

    assert assigned.variant == "host-chose"


def test_no_experiment_means_no_arm() -> None:
    """Stamping ordinary traffic would enrol it in a comparison nobody declared."""
    intent = _intent({"x-vmx-variants": "a,b"})

    assert with_assigned_variant(intent, intent.variants).variant is None


def test_otherwise_the_gateway_assigns() -> None:
    intent = _intent({"x-vmx-experiment": "exp", "x-vmx-variants": "a,b"})
    assigned = with_assigned_variant(intent, intent.variants)

    assert assigned.variant in {"a", "b"}


def test_an_experiment_with_no_declared_arms_assigns_nothing() -> None:
    intent = _intent({"x-vmx-experiment": "exp"})

    assert with_assigned_variant(intent, intent.variants).variant is None


# ---- cross-language contract ------------------------------------------------------


# Captured by running the TypeScript gateway's assignVariant verbatim. This is a
# WIRE CONTRACT, not an implementation detail: replacing the TS gateway with this
# one must not move a single run between arms. If it did, every in-flight
# experiment would have some units served by both models, and their outcomes would
# belong to neither — the experiment would silently start measuring a blend.
_TS_GOLDEN: list[str] = [
    "sonnet",
    "control",
    "haiku",
    "sonnet",
    "haiku",
    "sonnet",
    "haiku",
    "haiku",
    "control",
    "haiku",
    "control",
    "control",
    "sonnet",
    "haiku",
    "control",
    "sonnet",
    "haiku",
    "control",
    "haiku",
    "haiku",
    "haiku",
    "haiku",
    "control",
    "haiku",
    "sonnet",
    "control",
    "control",
    "haiku",
    "sonnet",
    "haiku",
    "haiku",
    "sonnet",
    "sonnet",
    "haiku",
    "control",
    "haiku",
    "control",
    "sonnet",
    "sonnet",
    "haiku",
    "haiku",
    "control",
    "haiku",
    "sonnet",
    "sonnet",
    "haiku",
    "control",
    "control",
    "sonnet",
    "control",
    "haiku",
    "sonnet",
    "haiku",
    "haiku",
    "sonnet",
    "haiku",
    "haiku",
    "control",
    "haiku",
    "sonnet",
]


def test_assignment_matches_the_typescript_gateway_exactly() -> None:
    arms = ("control", "haiku", "sonnet")
    ours = [assign_variant(f"run_{i}", "haiku-vs-opus", arms) for i in range(len(_TS_GOLDEN))]

    assert ours == _TS_GOLDEN
