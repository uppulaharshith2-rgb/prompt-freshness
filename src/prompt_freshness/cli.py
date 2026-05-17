"""prompt-freshness CLI.

Subcommands: init, check, mark-evaluated, status.
Exit codes:
  0  all fresh (and `init` succeeded)
  1  at least one stale or unevaluated prompt
  2  manifest / state / integration error
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

import click

from prompt_freshness import __version__
from prompt_freshness.checker import check as run_check
from prompt_freshness.integrations.dbt_eval import (
    DbtEvalIntegrationError,
    mark_evaluated_from_suite,
)
from prompt_freshness.manifest import Manifest, ManifestError, load_manifest
from prompt_freshness.reporter import render_markdown, render_terminal
from prompt_freshness.state import (
    State,
    StateError,
    load_state,
    save_state,
    state_path_for,
)


EXAMPLE_MANIFEST = """# prompts.yml -- prompt-freshness manifest.
# https://github.com/uppulaharshith2-rgb/prompt-freshness

defaults:
  warn_after: 30d
  error_after: 90d

prompts:
  # Add one entry per prompt template. Globs are allowed.
  - path: prompts/*.md
    model: claude-sonnet-4-6
    warn_after: 30d
    error_after: 60d
"""


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, "--version", "-V", prog_name="prompt-freshness")
def main() -> None:
    """dbt source freshness, ported to prompt templates."""


@main.command("init")
@click.argument("path", type=click.Path(file_okay=False), default=".")
@click.option("--force", is_flag=True, help="Overwrite an existing prompts.yml if present.")
def init_cmd(path: str, force: bool) -> None:
    """Create prompts.yml and an empty state directory in PATH."""
    base = Path(path).expanduser().resolve()
    base.mkdir(parents=True, exist_ok=True)
    manifest = base / "prompts.yml"
    state_dir = base / ".prompt-freshness"
    if manifest.exists() and not force:
        click.echo(f"prompts.yml already exists at {manifest}", err=True)
        click.echo("Pass --force to overwrite.", err=True)
        sys.exit(2)
    manifest.write_text(EXAMPLE_MANIFEST)
    state_dir.mkdir(exist_ok=True)
    (state_dir / ".gitkeep").touch()
    save_state(State(prompts={}, state_path=state_dir / "state.json"))
    click.echo(f"Initialized prompt-freshness in {base}")
    click.echo(f"  manifest: {manifest.relative_to(base)}")
    click.echo(f"  state:    {state_dir.relative_to(base)}/state.json")
    click.echo("")
    click.echo("Next: edit prompts.yml, then `prompt-freshness check`.")


@main.command("check")
@click.argument("path", type=click.Path(), default=".")
@click.option(
    "--markdown",
    type=click.Path(dir_okay=False, writable=True),
    default=None,
    help="Also write a Markdown report to this path.",
)
@click.option("--quiet", is_flag=True, help="Suppress the terminal report; only set exit code.")
def check_cmd(path: str, markdown: Optional[str], quiet: bool) -> None:
    """Read manifest + state, report freshness, exit 1 if any prompt is stale."""
    try:
        result = run_check(path)
    except ManifestError as exc:
        click.echo(f"manifest error: {exc}", err=True)
        sys.exit(2)
    except StateError as exc:
        click.echo(f"state error: {exc}", err=True)
        sys.exit(2)
    if not quiet:
        render_terminal(result)
    if markdown:
        Path(markdown).write_text(render_markdown(result))
        if not quiet:
            click.echo(f"wrote markdown report -> {markdown}")
    sys.exit(result.exit_code)


@main.command("status")
@click.argument("path", type=click.Path(), default=".")
def status_cmd(path: str) -> None:
    """Condensed per-prompt status. Never exits non-zero (use `check` for that)."""
    try:
        result = run_check(path)
    except (ManifestError, StateError) as exc:
        click.echo(f"error: {exc}", err=True)
        sys.exit(2)
    if not result.results:
        click.echo("(no prompts in manifest)")
        return
    width = max(len(r.path) for r in result.results)
    for r in result.results:
        click.echo(f"{r.path.ljust(width)}  {r.status.value}")
    click.echo("")
    click.echo(
        f"{result.total} prompts | {result.fresh_count} fresh | "
        f"{result.warning_count} warning | {result.stale_count} stale"
    )


@main.command("mark-evaluated")
@click.option(
    "--prompt", "prompt_path", type=str, default=None,
    help="Mark a single prompt as freshly evaluated. Path is manifest-relative.",
)
@click.option(
    "--suite", "suite_target", type=click.Path(), default=None,
    help="dbt-eval suite (file or directory) whose referenced prompts to mark.",
)
@click.option(
    "--model", "model_override", type=str, default=None,
    help="Model alias to record. Required for --prompt; overrides suite-declared model.",
)
@click.option(
    "--manifest", "manifest_path", type=click.Path(), default=".",
    help="Manifest directory or file. Defaults to current directory.",
)
def mark_evaluated_cmd(
    prompt_path: Optional[str],
    suite_target: Optional[str],
    model_override: Optional[str],
    manifest_path: str,
) -> None:
    """Record that a prompt has been evaluated against a given model now."""
    if not prompt_path and not suite_target:
        click.echo("error: pass --prompt or --suite", err=True)
        sys.exit(2)
    if prompt_path and suite_target:
        click.echo("error: pass only one of --prompt / --suite", err=True)
        sys.exit(2)

    try:
        manifest = load_manifest(manifest_path)
    except ManifestError as exc:
        click.echo(f"manifest error: {exc}", err=True)
        sys.exit(2)
    base_dir = manifest.manifest_path.parent if manifest.manifest_path else Path(manifest_path).resolve()

    try:
        state = load_state(base_dir)
    except StateError as exc:
        click.echo(f"state error: {exc}", err=True)
        sys.exit(2)

    updates: list[tuple[str, str]] = []
    if prompt_path:
        # Resolve the model: explicit > manifest entry > error.
        model = model_override or _model_from_manifest(manifest, prompt_path)
        if not model:
            click.echo(
                f"error: --model required for --prompt (not in manifest: {prompt_path})",
                err=True,
            )
            sys.exit(2)
        state.upsert(prompt_path, model)
        updates.append((prompt_path, model))
    else:
        try:
            updates = mark_evaluated_from_suite(
                state, suite_target,
                manifest_dir=base_dir, model_override=model_override,
            )
        except DbtEvalIntegrationError as exc:
            click.echo(f"dbt-eval integration error: {exc}", err=True)
            sys.exit(2)

    save_state(state, manifest_dir=base_dir)
    sp = state_path_for(base_dir)
    if not updates:
        click.echo("no prompts marked (suite referenced no resolvable prompts)")
        return
    click.echo(f"marked {len(updates)} prompt(s) evaluated -> {sp}")
    for path, model in updates:
        click.echo(f"  - {path}  ({model})")


def _model_from_manifest(manifest: Manifest, prompt_path: str) -> Optional[str]:
    for entry in manifest.prompts:
        if entry.path == prompt_path:
            return entry.model
    return None


if __name__ == "__main__":
    main()
