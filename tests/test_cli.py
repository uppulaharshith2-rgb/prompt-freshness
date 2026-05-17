"""CLI integration tests via click's CliRunner."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

from click.testing import CliRunner

from prompt_freshness.cli import main


def test_version_flag():
    runner = CliRunner()
    result = runner.invoke(main, ["--version"])
    assert result.exit_code == 0
    assert "prompt-freshness" in result.output


def test_init_creates_manifest_and_state(tmp_path: Path):
    runner = CliRunner()
    result = runner.invoke(main, ["init", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert (tmp_path / "prompts.yml").exists()
    assert (tmp_path / ".prompt-freshness" / "state.json").exists()
    payload = json.loads((tmp_path / ".prompt-freshness" / "state.json").read_text())
    assert payload["schema_version"] == 1
    assert payload["prompts"] == {}


def test_init_refuses_to_clobber(tmp_path: Path):
    runner = CliRunner()
    runner.invoke(main, ["init", str(tmp_path)])
    result = runner.invoke(main, ["init", str(tmp_path)])
    assert result.exit_code == 2
    assert "already exists" in result.output


def test_init_force_overwrites(tmp_path: Path):
    runner = CliRunner()
    runner.invoke(main, ["init", str(tmp_path)])
    result = runner.invoke(main, ["init", str(tmp_path), "--force"])
    assert result.exit_code == 0


def test_check_exits_1_when_unevaluated(tiny_project: Path):
    runner = CliRunner()
    result = runner.invoke(main, ["check", str(tiny_project)])
    assert result.exit_code == 1
    assert "prompts/a.md" in result.output
    assert "prompts/b.md" in result.output


def test_check_exits_0_after_mark(tiny_project: Path):
    runner = CliRunner()
    runner.invoke(
        main,
        [
            "mark-evaluated",
            "--prompt",
            "prompts/a.md",
            "--manifest",
            str(tiny_project),
        ],
    )
    runner.invoke(
        main,
        [
            "mark-evaluated",
            "--prompt",
            "prompts/b.md",
            "--manifest",
            str(tiny_project),
        ],
    )
    result = runner.invoke(main, ["check", str(tiny_project)])
    assert result.exit_code == 0, result.output


def test_check_writes_markdown(tiny_project: Path, tmp_path: Path):
    runner = CliRunner()
    md_path = tmp_path / "report.md"
    result = runner.invoke(
        main,
        ["check", str(tiny_project), "--markdown", str(md_path), "--quiet"],
    )
    assert result.exit_code == 1
    assert md_path.exists()
    body = md_path.read_text()
    assert "# prompt-freshness report" in body
    assert "prompts/a.md" in body


def test_mark_evaluated_requires_one_of_prompt_or_suite(tmp_path: Path, tiny_project: Path):
    runner = CliRunner()
    result = runner.invoke(
        main,
        ["mark-evaluated", "--manifest", str(tiny_project)],
    )
    assert result.exit_code == 2
    assert "prompt" in result.output or "suite" in result.output


def test_mark_evaluated_rejects_both_flags(tiny_project: Path):
    runner = CliRunner()
    result = runner.invoke(
        main,
        [
            "mark-evaluated",
            "--prompt",
            "prompts/a.md",
            "--suite",
            ".",
            "--manifest",
            str(tiny_project),
        ],
    )
    assert result.exit_code == 2


def test_mark_evaluated_unknown_prompt_needs_explicit_model(tiny_project: Path):
    runner = CliRunner()
    result = runner.invoke(
        main,
        [
            "mark-evaluated",
            "--prompt",
            "prompts/unknown.md",
            "--manifest",
            str(tiny_project),
        ],
    )
    assert result.exit_code == 2
    assert "--model" in result.output


def test_status_does_not_exit_nonzero(tiny_project: Path):
    runner = CliRunner()
    result = runner.invoke(main, ["status", str(tiny_project)])
    assert result.exit_code == 0
    assert "prompts/a.md" in result.output


def test_check_bad_manifest_exit_2(tmp_path: Path):
    (tmp_path / "prompts.yml").write_text(": not valid : yaml :")
    runner = CliRunner()
    result = runner.invoke(main, ["check", str(tmp_path)])
    assert result.exit_code == 2
    assert "manifest error" in result.output
