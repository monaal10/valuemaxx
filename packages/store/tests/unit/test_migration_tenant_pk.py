"""Every hand-written migration must keep tenant_id in the primary key (§3.2).

This is the ratchet for a bug that reached production. Migration 0009 created
valuemaxx_connection with a primary key of (id) alone because its hand-written DDL
omitted `primary_key=True` on tenant_id. Two things broke: every upsert targeting
ON CONFLICT (tenant_id, id) was rejected by Postgres for having no matching unique
index, and the composite key that makes a cross-tenant id collision structurally
impossible was silently absent.

Nothing caught it, and the reason is worth keeping in mind when adding a migration:
on a FRESH database 0001 builds the whole schema from the live MetaData, where the
column is correct, and every later migration no-ops. Hand-written DDL in a migration
only ever executes against a database that already exists — production — so the test
suite never runs it.

A static check is therefore the only one that sees this before a deploy does.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

VERSIONS = Path(__file__).resolve().parents[2] / "src/valuemaxx/store/migrations/versions"


def _create_table_calls(tree: ast.AST) -> list[ast.Call]:
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "create_table"
    ]


def _tenant_column(call: ast.Call) -> ast.Call | None:
    for arg in call.args:
        if (
            isinstance(arg, ast.Call)
            and isinstance(arg.func, ast.Attribute)
            and arg.func.attr == "Column"
            and arg.args
            and isinstance(arg.args[0], ast.Constant)
            and arg.args[0].value == "tenant_id"
        ):
            return arg
    return None


@pytest.mark.parametrize("path", sorted(VERSIONS.glob("0*.py")), ids=lambda p: p.stem)
def test_a_created_table_keeps_tenant_id_in_its_primary_key(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for call in _create_table_calls(tree):
        column = _tenant_column(call)
        if column is None:
            continue
        declared = {
            kw.arg: kw.value for kw in column.keywords if isinstance(kw.value, ast.Constant)
        }
        primary_key = declared.get("primary_key")
        complaint = (
            f"{path.name} creates a table with a tenant_id that is not part of the "
            "primary key; every tenant-scoped table needs the composite (id, tenant_id) "
            "key, or its upserts fail and two tenants can collide on one id"
        )
        assert primary_key is not None, complaint
        assert primary_key.value is True, complaint
