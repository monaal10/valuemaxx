"""image_installs_locked_versions -
an image that pip-installs our wheel pins every dependency to ``uv.lock`` (owner DEPLOY).

FOUND IN PRODUCTION: the app image ran ``pip install valuemaxx-*.whl[server]`` with no
constraints, so pip took the newest release inside each pyproject range. SQLAlchemy 2.1
changed its default Postgres driver from psycopg2 to psycopg, the URL normalizer kept a
driver nobody installs, and every deploy died in its migration step on
``No module named 'psycopg'``. Nothing in this repository changed; the tests passed
against the locked 2.0 while production built against 2.1.

The CLASS of bug is any image whose dependency versions are decided at build time
instead of by the lockfile the tests ran against. The guardrail: in every Dockerfile,
a ``pip install`` of a ``.whl`` must pass a constraints file (``-c``/``--constraint``),
which the build stage exports from ``uv.lock``. Images built with ``uv sync --frozen``
are already locked and are not ``pip install`` lines, so they pass untouched.
"""

from __future__ import annotations

import re
from typing import cast

from tests.conformance.astutil import REPO_ROOT
from tests.conformance.rulebase import Rule, RuleKind

_CONSTRAINT_FLAG = re.compile(r"(^|\s)(-c|--constraint)(\s|=)")


def _instructions(dockerfile: str) -> list[str]:
    """Join backslash continuations so one RUN reads as one line."""
    return dockerfile.replace("\\\n", " ").splitlines()


def _flags(subject: object) -> bool:
    assert isinstance(subject, dict)
    dockerfiles = cast("dict[str, str]", subject)
    for text in dockerfiles.values():
        for line in _instructions(text):
            if "pip install" in line and ".whl" in line and not _CONSTRAINT_FLAG.search(line):
                return True
    return False


def _negative_fixture() -> object:
    """The exact line the app image shipped with."""
    return {
        "Dockerfile": (
            "COPY --from=build /dist/*.whl /tmp/\n"
            'RUN pip install --no-cache-dir "$(ls /tmp/valuemaxx-*.whl)[server]" '
            "&& rm -rf /tmp/*.whl\n"
        )
    }


def _foundation_subject() -> object:
    found = {
        str(path.relative_to(REPO_ROOT)): path.read_text()
        for path in [REPO_ROOT / "Dockerfile", *sorted((REPO_ROOT / "fly").glob("*/Dockerfile"))]
        if path.exists()
    }
    # An empty scan would pass vacuously; the rule is only worth having if it reads them.
    assert "fly/app/Dockerfile" in found
    return found


RULE = Rule(
    name="image_installs_locked_versions",
    kind=RuleKind.STATIC,
    green_now=True,
    owner_task="DEPLOY",
    flags_violation=_flags,
    negative_fixture=_negative_fixture,
    foundation_subject=_foundation_subject,
)
