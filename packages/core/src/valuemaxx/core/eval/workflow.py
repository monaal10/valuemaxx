"""The one workflow filename shared by onboarding and the eval dispatch policy.

It lives in core because two packages must agree on it exactly: onboarding renders and
installs the file, and the dispatch authorization refuses any other workflow claiming a
token. A second copy is a place for those two to disagree, and the failure mode is a
workflow that installs fine and can never mint a token.
"""

from __future__ import annotations

from typing import Final

EVAL_WORKFLOW_FILENAME: Final[str] = "valuemaxx-eval.yml"

__all__ = ["EVAL_WORKFLOW_FILENAME"]
