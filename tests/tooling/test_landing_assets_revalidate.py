"""The landing page ships unhashed filenames, so its assets must revalidate.

`landing.js` imports `graph.js` by name. With no `Cache-Control`, browsers cache
heuristically, so after a deploy a returning visitor could hold a stale
`graph.js` beside a fresh `landing.js`; the import of a newly added export threw
and the module died, taking every animation on the page with it. It shipped that
way once.

The fix is a header, not a build step: `no-cache` means revalidate before use, so
the ETag turns each load into a 304 and the pair can never mismatch. This asserts
the header is still there, because nothing else would notice if it went.
"""

from __future__ import annotations

import re
from pathlib import Path

CADDYFILE = Path(__file__).resolve().parents[2] / "fly" / "landing" / "Caddyfile"
DOCKERFILE = Path(__file__).resolve().parents[2] / "fly" / "landing" / "Dockerfile"
LANDING = Path(__file__).resolve().parents[2] / "web" / "landing"


def test_scripts_and_styles_revalidate() -> None:
    config = CADDYFILE.read_text(encoding="utf-8")
    assert "@assets path *.js *.css" in config, "no matcher for the page's assets"
    assert re.search(r"header @assets Cache-Control \"no-cache\"", config), (
        "js and css must revalidate: unhashed filenames plus a heuristic cache "
        "let a stale module pair with a fresh one"
    )


def test_the_document_revalidates_too() -> None:
    config = CADDYFILE.read_text(encoding="utf-8")
    assert 'header /index.html Cache-Control "no-cache"' in config
    assert 'header /  Cache-Control "no-cache"' in config


def test_only_the_served_files_are_copied_into_the_image() -> None:
    """The type-check config and the geometry's test are not part of the site."""
    dockerfile = DOCKERFILE.read_text(encoding="utf-8")
    assert "COPY web/landing /srv" not in dockerfile, (
        "copying the directory ships graph.test.js, tsconfig.json and package.json"
    )
    for served in ("index.html", "styles.css", "landing.js", "graph.js"):
        assert f"web/landing/{served}" in dockerfile, f"{served} is not copied"
    for private in ("graph.test.js", "tsconfig.json", "package.json"):
        assert f"web/landing/{private}" not in dockerfile, f"{private} would be served"


def test_both_surfaces_declare_a_colour_scheme() -> None:
    """Undeclared, a browser picks one — and Chrome on Android picks dark.

    Auto Dark Theme rewrites the background of a page that has not opted out, so
    the same page is a different colour on a phone than on a laptop. The token
    file is shared, so one declaration covers both surfaces.
    """
    tokens = (Path(__file__).resolve().parents[2] / "web" / "shared" / "tokens.css").read_text(
        encoding="utf-8"
    )
    assert "color-scheme: light;" in tokens


def test_both_surfaces_tint_the_phone_toolbar() -> None:
    """Without theme-color the strip above the page is a default grey."""
    root = Path(__file__).resolve().parents[2] / "web"
    for page in (root / "landing" / "index.html", root / "console" / "index.html"):
        html = page.read_text(encoding="utf-8")
        assert 'name="theme-color"' in html, f"{page.name} does not tint the toolbar"
        assert "#d7d7d0" in html, f"{page.name}'s toolbar colour is not the page's ground"


def test_every_module_the_page_loads_is_shipped() -> None:
    """A module imported but not copied is a blank page, and only in production."""
    dockerfile = DOCKERFILE.read_text(encoding="utf-8")
    for source in LANDING.glob("*.js"):
        if source.name.endswith(".test.js"):
            continue
        assert f"web/landing/{source.name}" in dockerfile, (
            f"{source.name} is part of the page but never reaches the image"
        )
