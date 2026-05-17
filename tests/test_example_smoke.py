"""End-to-end smoke test running the shipped `examples/` directory.

If this fails, the example is broken and the README walkthrough lies to users.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from click.testing import CliRunner

from prompt_freshness.cli import main


REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = REPO_ROOT / "examples"


def _copy_examples(tmp_path: Path) -> Path:
    """Copy examples/ to tmp_path so we don't pollute the repo's state file."""
    dest = tmp_path / "examples"
    shutil.copytree(EXAMPLES, dest)
    return dest


def test_examples_check_starts_stale(tmp_path: Path):
    project = _copy_examples(tmp_path)
    runner = CliRunner()
    result = runner.invoke(main, ["check", str(project)])
    # No state file shipped -> all UNEVALUATED -> exit 1.
    assert result.exit_code == 1
    assert "prompts/support_triage.md" in result.output
    assert "prompts/extract_invoice.md" in result.output


def test_examples_mark_via_dbt_eval_suite_then_partial_stale(tmp_path: Path):
    project = _copy_examples(tmp_path)
    runner = CliRunner()

    # Run the dbt-eval integration over the suite; this marks support_triage
    # but leaves extract_invoice unevaluated.
    marked = runner.invoke(
        main,
        ["mark-evaluated", "--suite", str(project), "--manifest", str(project)],
    )
    assert marked.exit_code == 0, marked.output
    assert "prompts/support_triage.md" in marked.output

    result = runner.invoke(main, ["check", str(project)])
    # One fresh, one unevaluated -> still exit 1.
    assert result.exit_code == 1
    assert "prompts/extract_invoice.md" in result.output


def test_examples_fully_green_after_marking_both(tmp_path: Path):
    project = _copy_examples(tmp_path)
    runner = CliRunner()
    for prompt in ("prompts/support_triage.md", "prompts/extract_invoice.md"):
        r = runner.invoke(
            main,
            ["mark-evaluated", "--prompt", prompt, "--manifest", str(project)],
        )
        assert r.exit_code == 0, r.output

    result = runner.invoke(main, ["check", str(project)])
    assert result.exit_code == 0, result.output


def test_examples_alias_drift_demo(tmp_path: Path):
    """Mark fresh, then mutate prompts.yml to bump the model alias. Check
    should flip to STALE with the drift message even though wall-clock is 0s."""
    project = _copy_examples(tmp_path)
    runner = CliRunner()
    runner.invoke(
        main,
        ["mark-evaluated", "--prompt", "prompts/support_triage.md", "--manifest", str(project)],
    )
    runner.invoke(
        main,
        ["mark-evaluated", "--prompt", "prompts/extract_invoice.md", "--manifest", str(project)],
    )

    # Bump the model alias on support_triage from sonnet-4-6 -> sonnet-4-7.
    manifest = (project / "prompts.yml").read_text()
    manifest = manifest.replace("claude-sonnet-4-6", "claude-sonnet-4-7", 1)
    (project / "prompts.yml").write_text(manifest)

    result = runner.invoke(main, ["check", str(project)])
    assert result.exit_code == 1
    assert "model alias drifted" in result.output
    assert "claude-sonnet-4-6" in result.output
    assert "claude-sonnet-4-7" in result.output
