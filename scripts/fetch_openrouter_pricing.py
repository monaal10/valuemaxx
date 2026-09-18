"""Regenerate the OpenRouter price-card snapshot from OpenRouter's own models API.

OpenRouter fronts hundreds of models whose prices move, so these cards are a dated
snapshot of LIST prices, not what anybody was billed. That distinction is the whole
reason the server binds the default pricebook with ``default_provenance=ESTIMATED``:
a card-computed cost is ``estimated`` and must never render as ``measured`` or
``provider_reconciled`` (AGENTS.md, the estimate->measured ratchet).

When a response carries OpenRouter's authoritative ``usage.cost``, the gateway reads
it via ``read_inline_cost`` and that path wins outright -- these cards are the
fallback for callers who have not enabled usage accounting.

    python scripts/fetch_openrouter_pricing.py \
        > packages/capture/src/valuemaxx/capture/openrouter_pricing.py
"""

from __future__ import annotations

import json
import sys
import urllib.request
from datetime import UTC, datetime
from decimal import Decimal
from typing import cast

API = "https://openrouter.ai/api/v1/models"

# OpenRouter's pricing key -> our TokenClass member name. Keys we do not model
# (web_search, image, audio, request) are dropped rather than folded into a token
# class they are not: a per-image charge is not a per-token rate.
FIELDS = {
    "prompt": "INPUT_UNCACHED",
    "completion": "OUTPUT",
    "input_cache_read": "CACHE_READ",
    "input_cache_write": "CACHE_WRITE_5M",
    "input_cache_write_1h": "CACHE_WRITE_1H",
    "internal_reasoning": "REASONING",
}


def per_mtok(raw: object) -> Decimal | None:
    """OpenRouter quotes USD per token; our cards are USD per million."""
    if not isinstance(raw, str):
        return None
    try:
        value = Decimal(raw)
    except Exception:
        return None
    if value < 0:
        return None
    return value * Decimal(1_000_000)


def main() -> None:
    with urllib.request.urlopen(API, timeout=30) as response:
        payload = cast("dict[str, object]", json.load(response))

    rows: list[tuple[str, dict[str, Decimal]]] = []
    entries = payload.get("data")
    if not isinstance(entries, list):
        raise SystemExit("openrouter: expected a data list")
    for entry in cast("list[object]", entries):
        if not isinstance(entry, dict):
            continue
        model = cast("dict[str, object]", entry)
        model_id = model.get("id")
        raw_pricing = model.get("pricing")
        pricing = cast("dict[str, object]", raw_pricing) if isinstance(raw_pricing, dict) else {}
        if not isinstance(model_id, str) or not pricing:
            continue
        rates: dict[str, Decimal] = {}
        for key, member in FIELDS.items():
            value = per_mtok(pricing.get(key))
            if value is not None:
                rates[member] = value
        # A card with no input and no output rate prices nothing; leaving it out keeps
        # the model honestly unpriced rather than silently free.
        if "INPUT_UNCACHED" not in rates or "OUTPUT" not in rates:
            continue
        rows.append((model_id, rates))
    rows.sort(key=lambda r: r[0])

    stamp = datetime.now(UTC).date().isoformat()
    out = sys.stdout
    out.write('"""OpenRouter list prices, snapshotted from its models API.\n\n')
    out.write("GENERATED FILE -- do not hand-edit. Regenerate with:\n")
    out.write("    python scripts/fetch_openrouter_pricing.py > <this file>\n\n")
    out.write("These are LIST prices and therefore ESTIMATES. A cost computed from them is\n")
    out.write("``estimated`` provenance, never ``measured``. OpenRouter's own ``usage.cost``,\n")
    out.write("when the caller enables usage accounting, is authoritative and wins instead.\n")
    out.write(f'\nSnapshot taken {stamp} from {API}; {len(rows)} models.\n"""\n\n')
    out.write("from __future__ import annotations\n\n")
    out.write("from decimal import Decimal\n\n")
    out.write("from valuemaxx.core.enums import TokenClass\n\n")
    out.write(f'OPENROUTER_RULE_VERSION = "openrouter-list-{stamp}"\n')
    out.write(f'OPENROUTER_SNAPSHOT_DATE = "{stamp}"\n\n')
    out.write("# model id -> {TokenClass: USD per million tokens}\n")
    out.write("OPENROUTER_RATES: dict[str, dict[TokenClass, Decimal]] = {\n")
    for model_id, rates in rows:
        out.write(f'    "{model_id}": {{\n')
        for member, value in rates.items():
            out.write(f'        TokenClass.{member}: Decimal("{value.normalize():f}"),\n')
        out.write("    },\n")
    out.write("}\n\n")
    out.write(
        '__all__ = ["OPENROUTER_RATES", "OPENROUTER_RULE_VERSION", "OPENROUTER_SNAPSHOT_DATE"]\n'
    )


if __name__ == "__main__":
    main()
