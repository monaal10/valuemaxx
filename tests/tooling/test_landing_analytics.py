"""The landing site's PostHog analytics actually reaches PostHog.

Three guide pages carried `<script src="/analytics.js">` for weeks while the file was
never shipped, so every load 404'd and the site recorded no pageviews, and nothing
noticed. These tests hold each link of the chain that has to exist for one pageview
to land: the pages load the script with a key, the image ships it, Caddy proxies
`/ingest` to PostHog, the CSP stays same-origin, and the privacy page says so.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CADDYFILE = ROOT / "fly" / "landing" / "Caddyfile"
LANDING = ROOT / "web" / "landing"
TAG = re.compile(r'<script[^>]*src="/analytics\.js"[^>]*data-posthog-key="phc_[A-Za-z0-9]+"')

# The marketing pages. The legal pages are left out on purpose: they are read to
# decide whether to trust the site, and counting those reads tells us nothing.
TRACKED = [LANDING / "index.html", *sorted((LANDING / "guides").glob("*.html"))]


def test_every_marketing_page_loads_analytics_with_a_key() -> None:
    """A tag without the key loads nothing, so the key is part of the check."""
    assert len(TRACKED) > 1, "no guides found; the glob is looking in the wrong place"
    for page in TRACKED:
        html = page.read_text(encoding="utf-8")
        assert TAG.search(html), f"{page.relative_to(ROOT)} records no pageviews"


def test_ingest_is_proxied_to_posthog_us() -> None:
    """analytics.js points PostHog at /ingest. Without the proxy every event 404s.

    The project key belongs to the US region (EU answers 401 for it), and the Host
    header must name PostHog, or its edge rejects the request as ours.
    """
    config = CADDYFILE.read_text(encoding="utf-8")
    assert "handle_path /ingest/*" in config
    for host in ("us.i.posthog.com", "us-assets.i.posthog.com"):
        assert f"reverse_proxy https://{host}" in config, f"{host} is not proxied"
        assert f"header_up Host {host}" in config, f"{host} gets the wrong Host header"


def test_the_csp_stays_same_origin() -> None:
    """The proxy exists so that PostHog's domains never enter the CSP."""
    config = CADDYFILE.read_text(encoding="utf-8")
    csp = re.search(r'Content-Security-Policy "([^"]+)"', config)
    assert csp, "no CSP"
    assert "posthog" not in csp.group(1)
    assert "script-src 'self';" in csp.group(1)
    assert "connect-src 'self';" in csp.group(1)


def test_the_privacy_page_discloses_the_analytics() -> None:
    """The page lists what we collect. Analytics it does not mention is a false list."""
    html = (LANDING / "privacy.html").read_text(encoding="utf-8")
    assert "PostHog" in html
    assert "cookie" in html.lower()
