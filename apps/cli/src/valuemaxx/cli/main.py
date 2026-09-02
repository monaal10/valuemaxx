"""The ``valuemaxx`` CLI — a thin projection plus the three operator commands.

``build_app`` assembles the typer app: it mounts every ``Surface.CLI`` capability as
a command (thin projection of the registry) and adds the three operator commands,
implemented for real:

* ``valuemaxx up`` — boot the backend. Builds the assembly app via
  :func:`~valuemaxx.server.app.create_app` and serves it with uvicorn (the store
  opens + migrations run on ASGI startup). Honors ``--db`` / ``DATABASE_URL`` and
  ``--host`` / ``--port`` (default ``127.0.0.1:8000``); prints the served URL. This is
  the ``pip install -> valuemaxx up -> it works`` path.
* ``valuemaxx init`` — detect the host framework, then EMIT the SDK ``init()``
  scaffold as a reviewable unified diff (review-only by default). ``--apply`` writes
  the wiring via the reversible SDK scaffolder
  (:mod:`valuemaxx.sdk.scaffold`) — never an unconfirmed auto-edit.
* ``valuemaxx onboard`` — run the real onboarding pipeline
  (:func:`~valuemaxx.onboarding.scan.scan_codebase` ->
  :func:`~valuemaxx.onboarding.propose.build_proposal` ->
  :func:`~valuemaxx.onboarding.render.render_outcomes_yaml` +
  :func:`~valuemaxx.onboarding.diff.build_reviewable_diff`), printing the proposed
  ``outcomes.yaml`` and the hunks-only reviewable diff. The candidate rules are
  UNCONFIRMED until a human reviews the diff.

Every capability command prints its rollup output with ``minimum_tier`` (H7) via
:mod:`valuemaxx.cli.render`; capability commands require ``--tenant``.
"""

from __future__ import annotations

import difflib
import json
import os
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, cast

import typer
from valuemaxx.eval.promptfoo import (
    ImportedSuite,
    import_promptfoo_config,
    import_promptfoo_tests,
)
from valuemaxx.onboarding.diff import build_reviewable_diff
from valuemaxx.onboarding.eval_scan import (
    base_url_envs_for,
    discover_eval_suites,
    providers_in,
)
from valuemaxx.onboarding.propose import build_proposal
from valuemaxx.onboarding.render import render_outcomes_yaml
from valuemaxx.onboarding.scan import scan_codebase
from valuemaxx.sdk import scaffold

# The BACKEND deps (uvicorn / fastapi / the server assembly + the capability registry) are
# imported LAZILY inside the ``up``/query commands that need them, NOT at module top — so
# `valuemaxx onboard` (and `init`) run from the light base install (`pip install valuemaxx`),
# and only ``up`` requires the heavy `[cli]` extra. Onboarding + the SDK scaffolder above are
# light (tree-sitter/pyyaml/pydantic), so they stay eager.

if TYPE_CHECKING:
    from collections.abc import Sequence

    from fastapi import FastAPI
    from valuemaxx.eval.criteria import EvalCriterion
    from valuemaxx.onboarding.capabilities import EvalSuiteCandidate, ReviewableDiff

# Frameworks the init scaffolder can detect, by a marker file in the target repo.
# The marker file doubles as the entry file the SDK ``init()`` call is injected into
# (Python entrypoints only; an Express ``package.json`` is detected but not injected).
_FRAMEWORK_MARKERS: tuple[tuple[str, str], ...] = (
    ("fastapi", "main.py"),
    ("django", "manage.py"),
    ("express", "package.json"),
)

# The env-var names the scaffolded ``init()`` reads its credentials from. These match
# the SDK's documented bootstrap variables; the wiring never embeds a literal secret.
_TENANT_ENV = "VALUEMAXX_TENANT_ID"
_INGEST_ENV = "VALUEMAXX_INGEST_KEY"

# Module-level typer Option singletons (typer evaluates these as defaults; defining
# them once avoids the B008 "call in argument default" pitfall).
_REPO_OPTION = typer.Option(Path(), "--repo", help="The target repository.")
_DB_OPTION = typer.Option(
    None,
    "--db",
    help="Backend store URL (default: embedded SQLite; or set DATABASE_URL).",
)
_HOST_OPTION = typer.Option("127.0.0.1", "--host", help="Bind host for the server.")
_PORT_OPTION = typer.Option(8000, "--port", help="Bind port for the server.")
_APPLY_OPTION = typer.Option(
    False,
    "--apply",
    help="Write the scaffold into the entry file (default: emit a review-only diff).",
)


def _detect_framework(repo: Path) -> str:
    """Best-effort framework detection from marker files (stub heuristic)."""
    for framework, marker in _FRAMEWORK_MARKERS:
        if (repo / marker).exists():
            return framework
    return "unknown"


def _entry_file(repo: Path) -> Path | None:
    """The Python entry file the SDK ``init()`` is injected into, if one is present.

    Returns the first ``.py`` marker file that exists (``main.py`` / ``manage.py``);
    a non-Python marker (Express ``package.json``) yields ``None`` — the Python SDK
    scaffolder only edits Python entrypoints.
    """
    for _framework, marker in _FRAMEWORK_MARKERS:
        candidate = repo / marker
        if marker.endswith(".py") and candidate.exists():
            return candidate
    return None


def _scaffold_preview(entry: Path) -> str:
    """The scaffolded text the SDK injector WOULD produce, without touching ``entry``.

    Copies the entry file into a throwaway temp dir, runs the real
    :func:`valuemaxx.sdk.scaffold.inject` on the copy, and reads it back — so the diff
    is exactly what ``--apply`` would write, with zero risk to the user's file.
    """
    original = entry.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / entry.name
        probe.write_text(original, encoding="utf-8")
        scaffold.inject(probe, tenant_env=_TENANT_ENV, ingest_env=_INGEST_ENV)
        return probe.read_text(encoding="utf-8")


def _unified_diff(*, path: str, before: str, after: str) -> str:
    """A unified diff between ``before`` and ``after`` for ``path`` (empty if identical)."""
    diff = difflib.unified_diff(
        before.splitlines(keepends=True),
        after.splitlines(keepends=True),
        fromfile=f"a/{path}",
        tofile=f"b/{path}",
    )
    return "".join(diff)


def init(repo: Path = _REPO_OPTION, *, apply: bool = _APPLY_OPTION) -> None:
    """Scaffold the SDK init: detect the framework and emit a reviewable diff.

    Detects the host framework, then renders the ``valuemaxx.init()`` injection as a
    unified diff against the entry file (review-only by default — never an unconfirmed
    auto-edit). With ``--apply`` the reversible SDK scaffolder writes the wiring in
    place (undo with ``valuemaxx.sdk.scaffold.revert``).
    """
    framework = _detect_framework(repo)
    typer.echo(f"valuemaxx init: detected framework={framework}")
    entry = _entry_file(repo)
    if entry is None:
        typer.echo(
            "init: no Python entrypoint found to scaffold; "
            "add a main.py/manage.py or wire `valuemaxx.init()` by hand."
        )
        return

    rel = entry.name
    before = entry.read_text(encoding="utf-8")
    if apply:
        scaffold.inject(entry, tenant_env=_TENANT_ENV, ingest_env=_INGEST_ENV)
        typer.echo(f"init: scaffolded `valuemaxx.init()` into {rel} (reversible).")
        return

    after = _scaffold_preview(entry)
    diff = _unified_diff(path=rel, before=before, after=after)
    if not diff:
        typer.echo(f"init: {rel} is already scaffolded (no changes).")
        return
    typer.echo(f"init: reviewable diff for {rel} (apply with --apply):")
    typer.echo(diff)


def _serve(app: FastAPI, *, host: str, port: int) -> None:  # pragma: no cover - binds a socket
    """Serve ``app`` with uvicorn until interrupted (the real socket bind).

    Factored out as a seam so the ``up`` command's wiring (settings -> create_app ->
    serve) is unit-testable without binding a socket; tests patch this function.
    """
    import uvicorn  # lazy: only ``up`` needs the backend deps ([cli] extra)

    uvicorn.Server(uvicorn.Config(app, host=host, port=port)).run()


def _resolve_database_url(db: str | None) -> str | None:
    """The store URL for ``up``: explicit ``--db`` wins, else ``DATABASE_URL`` env.

    Returns ``None`` to let :class:`~valuemaxx.server.settings.ServerSettings` apply
    its embedded-SQLite default (``VALUEMAXX_DATABASE_URL`` / the field default).
    """
    if db is not None:
        return db
    return os.environ.get("DATABASE_URL")


def up(
    db: str | None = _DB_OPTION,
    *,
    host: str = _HOST_OPTION,
    port: int = _PORT_OPTION,
) -> None:
    """Start the backend: build the assembly app and serve it with uvicorn.

    Resolves the store URL (``--db`` > ``DATABASE_URL`` env > embedded SQLite),
    builds the FastAPI assembly via :func:`~valuemaxx.server.app.create_app` (the
    store opens and migrations run on ASGI startup), prints the served URL, and serves
    it on ``host``/``port`` (default ``127.0.0.1:8000``).
    """
    # Lazy: the backend assembly is the heavy [cli] extra. Import here so the module (and
    # thus `valuemaxx onboard`/`init`) loads from the light base install; a missing backend
    # dep becomes a friendly install hint, never a raw traceback.
    try:
        from valuemaxx.server.app import create_app
        from valuemaxx.server.settings import ServerSettings
    except ModuleNotFoundError as exc:
        typer.echo(
            f"valuemaxx up: the backend needs the '[cli]' extra (missing '{exc.name}'). "
            f'Install it with:  pip install "valuemaxx[cli]"\n'
            f"(or run the backend with Docker: docker run -p 8000:8000 valuemaxx-backend)",
            err=True,
        )
        raise typer.Exit(code=1) from exc

    database_url = _resolve_database_url(db)
    settings = (
        ServerSettings(database_url=database_url) if database_url is not None else ServerSettings()
    )
    app = create_app(settings)
    typer.echo(f"valuemaxx up: serving on http://{host}:{port} (db={settings.database_url})")
    if settings.is_using_dev_fallback():
        # Zero-config: no VALUEMAXX_INGEST_KEYS set, so a deterministic dev key was
        # synthesized. Print it (loud, never silent) so the operator can authenticate;
        # it is STABLE across restarts, so data persisted under it stays readable. Set
        # VALUEMAXX_INGEST_KEYS to use your own key(s) and turn this off.
        from valuemaxx.server.settings import DEV_INGEST_KEY

        typer.echo(
            f'valuemaxx up: no ingest key configured — using dev key "{DEV_INGEST_KEY}" '
            f'(send header "X-API-Key: {DEV_INGEST_KEY}"). '
            f"Set VALUEMAXX_INGEST_KEYS for your own keys."
        )
    _serve(app, host=host, port=port)


class _OnboardingSignalMapper:
    """System-owned :class:`~valuemaxx.core.SignalClassMapper` for onboarding scans.

    Maps an onboarding scan-site match kind to its signal class. The signal class is
    SYSTEM-owned, never user-set (``declared`` is advisory only, ignored): a webhook
    or an in-process status/ORM write may confirm an outcome, but a bare external
    write is only ``action_attempted`` — a function attempt can never masquerade as a
    confirmed outcome (honesty axis §4).
    """

    _CONFIRMING = frozenset({"status_setter", "mark_function", "orm_write", "webhook"})

    def map_signal(self, *, match_kind: str, declared: str) -> str:
        """Return the system-assigned signal class for an onboarding match kind."""
        _ = declared  # advisory only; the system owns the result
        if match_kind in self._CONFIRMING:
            return "outcome_confirmed"
        return "action_attempted"


def _render_diff(diff: ReviewableDiff) -> str:
    """Render a hunks-only :class:`ReviewableDiff` as reviewable text."""
    lines: list[str] = []
    for hunk in diff.hunks:
        lines.append(f"--- {hunk.file}")
        lines.append(f"+++ {hunk.file}")
        lines.append(hunk.header)
        lines.extend(hunk.lines)
    return "\n".join(lines)


def onboard(repo: Path = _REPO_OPTION) -> None:
    """Run the onboarding pipeline: scan -> propose -> render -> diff (reviewable).

    Scans the repo for run boundaries and outcome sites, builds an UNCONFIRMED
    proposal, and prints the rendered ``outcomes.yaml`` plus a hunks-only reviewable
    diff (the ``init()`` inserts + the generated config). The candidate outcome rules
    are UNCONFIRMED until a human reviews the diff — they are never auto-applied.
    """
    typer.echo(f"valuemaxx onboard: scanning {repo} -> propose -> render -> diff.")
    scan = scan_codebase(repo)
    proposal = build_proposal(scan, signal_mapper=_OnboardingSignalMapper())
    outcomes_yaml = render_outcomes_yaml(proposal)
    diff = build_reviewable_diff(proposal, scan)

    typer.echo("\n# --- proposed outcomes.yaml ---")
    typer.echo(outcomes_yaml)
    typer.echo("# --- reviewable diff ---")
    typer.echo(_render_diff(diff))
    typer.echo("\nonboard: candidate outcome rules are UNCONFIRMED until you review the diff.")


_EVAL_JSON_OPTION = typer.Option(
    False, "--json", help="Print the confirm_eval_suite body instead of a summary."
)


def _confirm_payloads(suites: Sequence[EvalSuiteCandidate], repo: Path) -> list[dict[str, object]]:
    """Shape each discovered suite as the confirm capability's input.

    `repository` and `call_site_id` are deliberately empty: this command reads a working
    tree, and neither the repository's full name nor which call site the suite measures
    is knowable from it. Emitting them blank asks the operator for exactly what we do
    not have, rather than inventing either.

    The repository's NUMERIC id and default branch are not asked for at all — the
    confirm resolves both from what the GitHub App installation reported, because an
    operator does not know them and a guess produces a binding that can never dispatch.
    """
    payloads: list[dict[str, object]] = []
    for suite in suites:
        if suite.command is None:
            continue
        # Which provider the suite calls is readable from its own config, so it is
        # proposed rather than left for an operator to look up the env-var convention.
        routes: list[str] = []
        for config in suite.config_files:
            # config_files are repo-relative, so they are resolved against the repo
            # rather than the working directory the command happened to run in.
            for route in providers_in((repo / config).read_text(encoding="utf-8", errors="ignore")):
                if route not in routes:
                    routes.append(route)
        payloads.append(
            {
                "call_site_id": "",
                "repository": "",
                "command": list(suite.command),
                "output_path": "valuemaxx-eval-out.json",
                "output_format": suite.harness if suite.harness == "promptfoo" else "valuemaxx",
                "base_urls": [
                    {"env_var": env, "provider": route} for env, route in base_url_envs_for(routes)
                ],
                "timeout_seconds": 1800,
            }
        )
    return payloads


_EVAL_REPO_ARGUMENT = typer.Argument(
    Path("."), help="Repository root to search for existing eval suites."
)


def find_evals(
    repo: Path = _EVAL_REPO_ARGUMENT,
    as_json: bool = _EVAL_JSON_OPTION,
) -> None:
    """Report the eval suites this repo already has, and the command that runs them.

    Runs HERE rather than server-side because it needs the code: our backend has no
    checkout of your repository. Every result is UNCONFIRMED - discovery proposes the
    suite and the command, and a human confirms before either is used.

    ``--json`` prints the body `confirm_eval_suite` takes, with the two things this
    machine cannot know left blank: the numeric GitHub repository id and the call site
    the suite belongs to. Emitting the confirm shape directly is what stops the proposal
    and the confirmation drifting into two descriptions of the same suite.
    """
    suites = discover_eval_suites(repo)
    if as_json:
        typer.echo(json.dumps(_confirm_payloads(suites, repo), indent=2))
        return
    if not suites:
        typer.echo(f"find-evals: no eval suite found under {repo}.")
        return
    for suite in suites:
        command = " ".join(suite.command) if suite.command else "(no runnable script found)"
        typer.echo(f"{suite.harness}: {suite.evidence}")
        typer.echo(f"  run with: {command}")
        for config in suite.config_files[:5]:
            typer.echo(f"    {config}")
        if len(suite.config_files) > 5:
            typer.echo(f"    ... and {len(suite.config_files) - 5} more")
    typer.echo("\nfind-evals: UNCONFIRMED until you confirm the suite and its command.")


_BUILD_SUITE_ARGUMENT = typer.Argument(
    ..., help="Path to the eval suite directory to pack and upload."
)
_BUILD_API_OPTION = typer.Option(
    "http://localhost:8080", "--api", help="The valuemaxx API to upload to."
)
_BUILD_TENANT_OPTION = typer.Option(..., "--tenant", help="Your tenant id.")
_BUILD_KEY_OPTION = typer.Option(
    "",
    "--api-key",
    envvar="VALUEMAXX_API_KEY",
    help="Your valuemaxx ingest key. Reads VALUEMAXX_API_KEY if unset.",
)
_BUILD_CALL_SITE_OPTION = typer.Option(
    ..., "--call-site", help="The call site this suite measures."
)
_BUILD_COMMAND_OPTION = typer.Option(
    ..., "--command", help="The command that runs the suite, e.g. 'bun run eval'."
)
_BUILD_OUTPUT_OPTION = typer.Option(
    "out.json", "--output-path", help="Where the suite writes its results, inside the suite dir."
)
_BUILD_INSTALL_OPTION = typer.Option(
    "", "--install", help="Command that installs dependencies, e.g. 'bun install'."
)
_BUILD_HOST_OPTION = typer.Option(
    None, "--allow-host", help="A hostname the suite must reach. Repeatable."
)
_BUILD_DRY_RUN_OPTION = typer.Option(
    False, "--dry-run", help="Show what would be uploaded and stop."
)
_BUILD_NO_CHECK_OPTION = typer.Option(
    False, "--no-check", help="Load the suite without running it once. Not recommended."
)


def eval_build(
    suite: Path = _BUILD_SUITE_ARGUMENT,
    tenant: str = _BUILD_TENANT_OPTION,
    api_key: str = _BUILD_KEY_OPTION,
    call_site: str = _BUILD_CALL_SITE_OPTION,
    command: str = _BUILD_COMMAND_OPTION,
    api: str = _BUILD_API_OPTION,
    output_path: str = _BUILD_OUTPUT_OPTION,
    install: str = _BUILD_INSTALL_OPTION,
    allow_host: list[str] | None = _BUILD_HOST_OPTION,
    dry_run: bool = _BUILD_DRY_RUN_OPTION,
    no_check: bool = _BUILD_NO_CHECK_OPTION,
) -> None:
    """Pack an eval suite, upload it, and run it once in its sandbox.

    Packing happens HERE and uploading is explicit, because this is the step where a
    copy of your suite reaches us. Only the directory you name is sent - not your
    repository - and the packer refuses rather than redacts: if it finds something
    secret-shaped it names the file and stops, because a suite we quietly edited is not
    the suite you wrote. Credential-shaped filenames (.env, *.pem, id_rsa) are skipped
    before they are read at all.

    `--dry-run` prints exactly what would be sent without sending it.

    After loading, the suite RUNS ONCE under the same egress policy it will run under
    later. That check is the point of the command. Your suite reaches the valuemaxx
    gateway and nothing else by default, so anything it fetches at run time - packages,
    fixtures, an internal API - works on your machine and fails here. Better to see
    that now than during an unattended experiment, in a sandbox that no longer exists.
    """
    import json as _json
    import urllib.error
    import urllib.request
    from base64 import b64encode

    from valuemaxx.onboarding.eval_pack import BundlePackError, pack_suite

    try:
        bundle = pack_suite(suite)
    except BundlePackError as exc:
        typer.echo(f"eval build: {exc}")
        raise typer.Exit(code=1) from exc

    total = sum(f.size_bytes for f in bundle.manifest_files)
    typer.echo(
        f"eval build: packed {len(bundle.manifest_files)} files ({total} bytes) from {suite}"
    )
    if dry_run:
        for file in bundle.manifest_files:
            typer.echo(f"  {file.path} ({file.size_bytes} bytes)")
        typer.echo("eval build: --dry-run, nothing was uploaded.")
        return

    hosts = tuple(allow_host or ())
    payload = {
        "tenant_id": tenant,
        "call_site_id": call_site,
        "files": [
            {
                "path": f.path,
                "contents_base64": b64encode(bundle.contents[f.path]).decode("ascii"),
                "sha256": f.sha256,
            }
            for f in bundle.manifest_files
        ],
        "command": command.split(),
        "output_path": output_path,
        "output_format": "promptfoo",
        "base_url_env_vars": [env for env, _ in base_url_envs_for(("anthropic",))],
        "base_url_providers": ["anthropic"],
        "egress": "declared_hosts" if hosts else "gateway_only",
        "allowed_hosts": list(hosts),
        "install_command": install.split(),
        "check": not no_check,
    }
    request = urllib.request.Request(
        f"{api.rstrip('/')}/upload_eval_bundle",
        data=_json.dumps(payload).encode(),
        method="POST",
        headers={"content-type": "application/json", "x-api-key": api_key},
    )
    try:
        with urllib.request.urlopen(request, timeout=1200) as response:
            body = _json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        # The whole message, not a 400-character prefix. When an install fails this
        # body carries the install's own output, and the useful part is the END of it —
        # truncating the front showed nothing but deprecation warnings while the actual
        # error sat just past the cut.
        typer.echo(f"eval build: upload failed ({exc.code})")
        typer.echo(_readable_detail(exc.read().decode(errors="replace")))
        raise typer.Exit(code=1) from exc
    except OSError as exc:
        typer.echo(f"eval build: could not reach {api}: {exc}")
        raise typer.Exit(code=1) from exc

    typer.echo(f"eval build: loaded as {body['sprite']} @ {body['checkpoint']}")
    if not body.get("checked"):
        typer.echo("eval build: NOT CHECKED - the suite was loaded but never run.")
        return
    passed = body.get("check_passed")
    detail = body.get("check_detail", "")
    if passed is True:
        typer.echo(f"eval build: check passed - {detail}")
        return
    # An unknown check is reported as unknown, never as a pass: "we could not tell" and
    # "it works" are different facts and only one means it is ready to run unattended.
    label = "check FAILED" if passed is False else "check INCONCLUSIVE"
    typer.echo(f"eval build: {label} - {detail}")
    raise typer.Exit(code=1)


def _readable_detail(body: str) -> str:
    """The server's message, unescaped, with the sandbox's stream framing stripped.

    A JSON error body escapes every newline, so an install log arrives as one long
    line. Sprites also prefixes stream chunks with a control byte, which renders as
    noise in a terminal.
    """
    import json as _json

    try:
        parsed: object = _json.loads(body)
    except ValueError:
        return body
    fields = cast("dict[str, object]", parsed) if isinstance(parsed, dict) else {}
    detail = fields.get("detail")
    text = detail if isinstance(detail, str) else body
    return "".join(ch for ch in text if ch >= " " or ch == "\n")


_SUITE_ARGUMENT = typer.Argument(
    ..., help="Path to a promptfoo test file (JSONL), or a directory to search."
)


def import_evals(suite: Path = _SUITE_ARGUMENT) -> None:
    """Import an existing promptfoo suite as eval criteria (read-only, nothing applied).

    Reads the suite LOCALLY and prints what it maps to: `llm-rubric` assertions become
    judge-scored criteria carrying your exact wording, `contains`/`not-contains` become
    checks decided without an LLM (so they cost nothing to run). Anything we cannot
    honour — javascript, python, similar, custom graders — is listed as skipped rather
    than approximated: a suite that quietly passes here while failing in promptfoo
    would be worse than one that tells you what it left out.

    The file is never uploaded by this command and no assertion code is executed; this
    is a parser, not a runner.
    """
    if suite.is_dir():
        paths = sorted({*suite.rglob("*.jsonl"), *suite.rglob("*.yaml"), *suite.rglob("*.yml")})
    else:
        paths = [suite]

    lines: list[str] = []
    criteria: list[EvalCriterion] = []
    unsupported: list[str] = []
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            typer.echo(f"import-evals: could not read {path}: {exc}")
            continue
        if path.suffix in {".yaml", ".yml"}:
            # A YAML config carries inline assertions; a `tests: file://…` reference is
            # REPORTED by the parser rather than silently importing nothing.
            config = import_promptfoo_config(text)
            criteria.extend(config.criteria)
            unsupported.extend(config.unsupported)
        else:
            lines.extend(text.splitlines())

    if not lines and not criteria and not unsupported:
        typer.echo(f"import-evals: no promptfoo tests or configs found under {suite}.")
        return

    from_jsonl = import_promptfoo_tests(lines)
    imported = ImportedSuite(
        criteria=(*criteria, *from_jsonl.criteria),
        unsupported=(*unsupported, *from_jsonl.unsupported),
    )
    judged = [c for c in imported.criteria if c.judge_required]
    exact = [c for c in imported.criteria if not c.judge_required]

    typer.echo(f"import-evals: read {len(paths)} file(s).\n")
    typer.echo(f"{len(imported.criteria)} criteria imported:")
    typer.echo(f"  {len(judged)} judge-scored (an LLM grades these against your rubric)")
    typer.echo(f"  {len(exact)} exact checks (decided without an LLM — no tokens spent)")

    for criterion in imported.criteria[:10]:
        marker = "judge" if criterion.judge_required else "exact"
        typer.echo(f"    [{marker}] {criterion.text[:88]}")
    if len(imported.criteria) > 10:
        typer.echo(f"    … and {len(imported.criteria) - 10} more")

    if imported.unsupported:
        counts: dict[str, int] = {}
        for kind in imported.unsupported:
            counts[kind] = counts.get(kind, 0) + 1
        typer.echo("\nSKIPPED (unsupported here, still valid in promptfoo):")
        for kind, count in sorted(counts.items()):
            typer.echo(f"  {count}x {kind}")

    typer.echo(
        "\nimport-evals: nothing was applied. Pass a criterion to `run_eval_funnel` to "
        "grade a candidate against it."
    )


def build_app() -> typer.Typer:
    """Build the ``valuemaxx`` typer app: init/up/onboard + the projected capability commands.

    ``init``/``up``/``onboard`` are always registered (onboard + init run on the light base
    install; up lazy-imports the backend). The capability-projected query commands
    (``run-metric``/``cost-breakdown``/…) require the backend registry, which pulls the heavy
    ``[cli]`` deps — so they are mounted only when those deps import. On the base install that
    projection is skipped (the query commands simply aren't present), and ``valuemaxx onboard``
    still works. ``valuemaxx up`` then prints the ``[cli]`` install hint when actually run.
    """
    app = typer.Typer(
        name="valuemaxx",
        help="valuemaxx — AI margin intelligence: cost-per-outcome with confidence.",
        no_args_is_help=True,
        add_completion=False,
    )
    app.command(name="init")(init)
    app.command(name="up")(up)
    app.command(name="onboard")(onboard)
    app.command(name="import-evals")(import_evals)
    app.command(name="find-evals")(find_evals)
    app.command(name="eval-build")(eval_build)
    try:
        from valuemaxx.agent_integrability.discovery import build_default_registry
        from valuemaxx.cli.projection import mount_capabilities

        # build_default_registry() imports EVERY capability module (incl. valuemaxx.store ->
        # sqlalchemy), so the heavy [cli] deps are pulled here — inside the guard — not by
        # importing this module. On the base install that raises ModuleNotFoundError and we
        # return the app with only init/up/onboard; `up` then prints the [cli] hint when run.
        mount_capabilities(app, build_default_registry())
    except ModuleNotFoundError:
        return app  # base install: no backend registry -> only init/up/onboard are present
    return app


app = build_app()


def main() -> None:
    """Console-script entry point for the ``valuemaxx`` CLI."""
    app()


__all__ = ["app", "build_app", "init", "main", "onboard", "up"]
