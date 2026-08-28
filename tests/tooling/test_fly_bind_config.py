"""Both deployed fly configs must ask for the dual-stack bind, not a single family."""

import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("config", "key"),
    [("fly/app/fly.toml", "VALUEMAXX_HOST"), ("fly/gateway/fly.toml", "VALUEMAXX_GATEWAY_HOST")],
)
def test_fly_configs_bind_dual_stack(config: str, key: str) -> None:
    text = (_ROOT / config).read_text(encoding="utf-8")
    match = re.search(rf'^\s*{key}\s*=\s*"([^"]*)"', text, re.MULTILINE)
    assert match is not None, f"{config} does not set {key}"
    assert match.group(1) == "::", (
        f"{config} binds {key}={match.group(1)!r}; a single-family bind serves the edge "
        "or `.internal` but never both, and the half that breaks does so silently"
    )
