"""github_dispatch_envelope — dispatch reaches one workflow on one ref (green; owner ONBOARDING).

Installing the eval workflow moved the onboarding GitHub App from *reading and
proposing* to *starting jobs in a customer's repository*. That is the largest new
power in the customer-eval substrate, and it is bounded structurally rather than by
care: :meth:`~valuemaxx.onboarding.github_app.ReadOnlyGithubApp.dispatch_eval_workflow`
refuses any workflow but :data:`EVAL_WORKFLOW_FILE`, any ref but the repository's
default branch, and any input outside :data:`DISPATCH_INPUTS`.

Without those guards, a dispatch call is a way to run anything already present in the
customer's repository on our say-so — their deploy workflow, on a branch someone else
pushed. That is a categorically larger grant than "run the eval we installed", and it
is not one anybody agreed to.

``flags_violation`` looks for a source that posts to the Actions ``/dispatches``
endpoint WITHOUT both guards present. The negative fixture is such a source; the
foundation subject is the real GitHub App, which carries them.
"""

from __future__ import annotations

from tests.conformance.astutil import package_src
from tests.conformance.rulebase import Rule, RuleKind

_DISPATCH_MARKER = "/dispatches"
_GUARDS: tuple[str, ...] = (
    "workflow != EVAL_WORKFLOW_FILE",
    "ref != self._default_branch",
    "set(inputs) - DISPATCH_INPUTS",
)


def _flags(subject: object) -> bool:
    assert isinstance(subject, str)
    if _DISPATCH_MARKER not in subject:
        return False
    return not all(guard in subject for guard in _GUARDS)


def _negative_fixture() -> object:
    # A dispatch that will start whatever it is handed, on whatever ref it is handed.
    return (
        "def dispatch(repo, workflow, ref, inputs, post):\n"
        '    post(f"https://api.github.com/repos/{repo}/actions/workflows/'
        '{workflow}/dispatches", {"ref": ref, "inputs": inputs})\n'
    )


def _foundation_subject() -> object:
    # the real GitHub App: one workflow, the default branch, a closed input set.
    return (package_src("onboarding") / "github_app.py").read_text()


RULE = Rule(
    name="github_dispatch_envelope",
    kind=RuleKind.STATIC,
    green_now=True,
    owner_task="ONBOARDING",
    flags_violation=_flags,
    negative_fixture=_negative_fixture,
    foundation_subject=_foundation_subject,
)
