"""Three directions for the console, on the screen that carries the most: Tasks.

Same data, same palette, same type. What differs is STRUCTURE, which is what the
console actually got wrong — it took the landing page's colours and fonts and
then arranged everything into the rounded cards the landing page never uses.
"""

import random

import _app as app

INK, DIM, FAINT, PASS, RUST = app.INK, app.DIM, app.FAINT, app.PASS, app.RUST
HAIR, RULE, PAPER, GROUND = app.HAIR, app.RULE, app.PAPER, app.GROUND

TASKS = [
    (
        "Support reply",
        "apps/api/support/reply.py:42",
        "$1.62",
        "$3,910",
        "2,412",
        "live · 100%",
        "live",
        3,
        -23,
    ),
    (
        "Invoice classifier",
        "workers/billing/classify.py:88",
        "$0.41",
        "$1,244",
        "3,041",
        "rolling out · 25%",
        "ramp",
        7,
        -14,
    ),
    (
        "Lead enrichment",
        "services/crm/enrich.ts:120",
        "$4.08",
        "$2,760",
        "676",
        "searching",
        "idle",
        11,
        0,
    ),
    (
        "Doc summariser",
        "apps/api/docs/summarise.py:31",
        "$0.94",
        "$806",
        "857",
        "live · 100%",
        "live",
        5,
        -9,
    ),
    (
        "Onboarding email",
        "workers/lifecycle/welcome.py:19",
        "—",
        "$412",
        "44",
        "not enough outcomes",
        "warn",
        2,
        0,
    ),
    (
        "Ticket triage",
        "apps/api/support/triage.py:77",
        "$0.28",
        "$390",
        "1,392",
        "live · 100%",
        "live",
        9,
        -31,
    ),
]


def spark(seed: int, falling: bool, w: int = 92, h: int = 26, colour: str | None = None) -> str:
    random.seed(seed)
    n = 24
    pts = []
    for i in range(n):
        base = 1 - (i / n) * (0.44 if falling else 0.03)
        pts.append(max(0.12, min(1.0, base + random.uniform(-0.1, 0.1))))
    d = " ".join(f"{i * (w / (n - 1)):.1f},{h - v * (h - 3):.1f}" for i, v in enumerate(pts))
    return (
        f'<svg viewBox="0 0 {w} {h + 2}" width="{w}" height="{h + 2}" style="overflow:visible;">'
        f'<polyline points="{d}" fill="none" stroke="{colour or (PASS if falling else FAINT)}" '
        f'stroke-width="1.4" stroke-linejoin="round"/></svg>'
    )
