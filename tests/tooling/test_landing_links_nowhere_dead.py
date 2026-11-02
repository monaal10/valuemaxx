"""The landing site stays up after the app and the API were taken down.

valuemaxx-app (app. and api.valuemaxx.dev) was deleted on 2026-11-02, and the
landing page kept running on its own. A "Start free" button that leads to a host
which no longer answers is worse than no button, so no served page may link there.
"""

from __future__ import annotations

from pathlib import Path

LANDING = Path(__file__).resolve().parents[2] / "web" / "landing"
DEAD_HOSTS = ("app.valuemaxx.dev", "api.valuemaxx.dev")


def test_no_served_page_links_to_the_retired_app() -> None:
    pages = [*LANDING.glob("*.html"), *(LANDING / "guides").glob("*.html")]
    assert pages, "no pages found; the glob is looking in the wrong place"
    for page in pages:
        html = page.read_text(encoding="utf-8")
        for host in DEAD_HOSTS:
            assert host not in html, f"{page.relative_to(LANDING)} still links to {host}"
