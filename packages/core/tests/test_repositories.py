"""The producer-side repository ABCs, and the boundary that keeps them shippable.

``valuemaxx.capture`` names these in type position and ships in the published wheel, so
they must resolve without the backend's model present. That is the whole reason the
repository ABCs were split by the type they persist rather than kept in one file.
"""

from __future__ import annotations

from abc import ABC

from valuemaxx.core import repositories as repo

_PRODUCER_ABCS: tuple[type, ...] = (
    repo.RunRepository,
    repo.CostEventRepository,
    repo.RawRecordRepository,
)


def test_core_defines_exactly_the_producer_repositories() -> None:
    """test_core_defines_exactly_the_producer_repositories: no backend repo leaked in."""
    assert set(repo.__all__) == {
        "CostEventRepository",
        "RawRecordRepository",
        "RunRepository",
    }


def test_the_backend_repositories_are_absent() -> None:
    """test_the_backend_repositories_are_absent: they persist domain types.

    If one of these ever appears in core it drags the backend model into the published
    wheel behind it — which is exactly what this split removed.
    """
    for absent in (
        "OutcomeEventRepository",
        "AttributionResultRepository",
        "ReconciliationRepository",
        "AllocationRepository",
    ):
        assert not hasattr(repo, absent), f"{absent} belongs in valuemaxx.domain"


def test_abcs_cannot_be_instantiated() -> None:
    """test_abcs_cannot_be_instantiated: they are contracts, not base implementations."""
    for cls in _PRODUCER_ABCS:
        assert issubclass(cls, ABC)
        abstract: frozenset[str] = getattr(cls, "__abstractmethods__", frozenset())
        assert abstract
