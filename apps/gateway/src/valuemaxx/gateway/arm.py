"""Arm addressing: which side of a comparison a request belongs to, read from its path.

The eval runner's only lever over a customer's harness is the ENVIRONMENT it launches
the command in. Every SDK reads its base URL from an env var (``OPENAI_BASE_URL``,
``ANTHROPIC_BASE_URL``, ...); none defines one for "attach this header to every
request", and promptfoo can set headers only inside the config file we promise not to
rewrite. So the arm rides in the URL, the one thing the runner can set without reaching
into code it does not own::

    https://<gateway>/x/<job_token>/<variant>/anthropic/v1/messages

``x-vmx-experiment`` / ``x-vmx-variant`` remain the mechanism for a host running its own
experiment inside its application, where it DOES control the client. The runner is the
one caller that cannot set them.

The token is short-lived and scoped to one experiment, so the address is also the
authorization — which is why a malformed arm segment returns ``None`` and the request is
refused, rather than falling through to a plain proxy that would serve it unmeasured.
"""

from __future__ import annotations

import re
from typing import Final, NamedTuple

# A plain identifier: no dots, no slashes, no escapes, so no traversal.
_SEGMENT: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9_-]+$")


class ArmAddress(NamedTuple):
    """The arm a request addressed, and the path provider routing should see."""

    job_token: str
    variant: str
    rest: str


def read_arm_address(path: str) -> ArmAddress | None:
    """Read ``/x/<token>/<variant>/<provider path>``; ``None`` for ordinary traffic."""
    if not path.startswith("/x/"):
        return None
    parts = path.split("/")
    if len(parts) < 5:
        return None
    job_token, variant = parts[2], parts[3]
    if not _SEGMENT.match(job_token) or not _SEGMENT.match(variant):
        return None
    rest = "/" + "/".join(parts[4:])
    if rest == "/":
        return None
    return ArmAddress(job_token=job_token, variant=variant, rest=rest)
