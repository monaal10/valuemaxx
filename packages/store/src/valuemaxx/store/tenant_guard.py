"""The tenant-scope chokepoint — every read filters on tenant_id (§3.2).

There is no API to query the store without a tenant scope: every repository routes
its ``select`` through :func:`require_tenant`, which appends a
``WHERE table.c.tenant_id == tenant_id`` predicate. Routing through one named
function (rather than inlining ``.where(...)`` at each call site) is what lets the
``tenant_scoping`` conformance scan prove, by AST, that no read path omits the scope
— isolation is structural, not disciplinary.

The same function scopes UPDATE. A write that forgets its tenant predicate is
strictly worse than a read that does: it changes another tenant's rows rather than
merely showing them.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeVar, overload

if TYPE_CHECKING:
    from sqlalchemy import Select, Table, Update
    from valuemaxx.core.ids import TenantId

_T = TypeVar("_T", bound="tuple[object, ...]")


@overload
def require_tenant(stmt: Select[_T], tenant_id: TenantId, table: Table) -> Select[_T]: ...


@overload
def require_tenant(stmt: Update, tenant_id: TenantId, table: Table) -> Update: ...


def require_tenant(
    stmt: Select[_T] | Update, tenant_id: TenantId, table: Table
) -> Select[_T] | Update:
    """Scope a statement to one tenant by appending ``WHERE table.tenant_id == tenant_id``.

    UPDATE as well as SELECT: a write that forgets its tenant predicate is strictly
    worse than a read that does, because it changes another tenant's rows instead of
    merely showing them.

    Args:
        stmt: the select being built.
        tenant_id: the mandatory tenant scope (no query runs without it).
        table: the table whose ``tenant_id`` column is filtered.

    Returns:
        The statement with the tenant predicate appended.
    """
    return stmt.where(table.c.tenant_id == tenant_id)


__all__ = ["require_tenant"]
