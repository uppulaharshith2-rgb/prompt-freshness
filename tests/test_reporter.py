"""Reporter rendering tests. Plain-ASCII only — color is best verified by eye."""

from __future__ import annotations

from pathlib import Path

from prompt_freshness.checker import check_with
from prompt_freshness.manifest import load_manifest
from prompt_freshness.reporter import render_markdown, render_plain
from prompt_freshness.state import State, state_path_for


def _setup(tmp_path: Path) -> tuple[State, float]:
    return State(prompts={}, state_path=state_path_for(tmp_path)), 10_000_000.0


def test_render_plain_includes_each_path(tiny_project: Path):
    state, now = _setup(tiny_project)
    state.upsert("prompts/a.md", "claude-sonnet-4-6", when=now - 1)
    state.upsert("prompts/b.md", "claude-haiku-4-5", when=now - 1)
    result = check_with(load_manifest(tiny_project), state, now=now)
    out = render_plain(result)
    assert "prompts/a.md" in out
    assert "prompts/b.md" in out
    assert "PASS" in out
    assert "exit 0" in out


def test_render_plain_drift_message_visible(tiny_project: Path):
    state, now = _setup(tiny_project)
    state.upsert("prompts/a.md", "claude-sonnet-4-5", when=now - 1)
    result = check_with(load_manifest(tiny_project), state, now=now)
    out = render_plain(result)
    assert "model alias drifted" in out
    assert "claude-sonnet-4-5" in out
    assert "claude-sonnet-4-6" in out
    assert "STALE" in out
    assert "exit 1" in out


def test_render_plain_empty(tmp_path: Path):
    (tmp_path / "prompts.yml").write_text("prompts: []\n")
    state, now = _setup(tmp_path)
    result = check_with(load_manifest(tmp_path), state, now=now)
    out = render_plain(result)
    assert "no prompts found" in out
    assert "0 prompts checked" in out


def test_render_markdown_table_present(tiny_project: Path):
    state, now = _setup(tiny_project)
    state.upsert("prompts/a.md", "claude-sonnet-4-6", when=now - 1)
    result = check_with(load_manifest(tiny_project), state, now=now)
    md = render_markdown(result)
    assert "# prompt-freshness report" in md
    assert "| Status | Prompt | Model |" in md
    assert "`prompts/a.md`" in md


def test_render_markdown_drift_section(tiny_project: Path):
    state, now = _setup(tiny_project)
    state.upsert("prompts/a.md", "claude-sonnet-4-5", when=now - 1)
    state.upsert("prompts/b.md", "claude-haiku-4-5", when=now - 1)
    result = check_with(load_manifest(tiny_project), state, now=now)
    md = render_markdown(result)
    assert "## Model-alias drift" in md
    assert "claude-sonnet-4-5" in md
    assert "claude-sonnet-4-6" in md


def test_summary_line_pluralization(tmp_path: Path):
    (tmp_path / "p.md").write_text("x")
    (tmp_path / "prompts.yml").write_text(
        "prompts:\n  - {path: p.md, model: m}\n"
    )
    state, now = _setup(tmp_path)
    state.upsert("p.md", "m", when=now - 1)
    result = check_with(load_manifest(tmp_path), state, now=now)
    out = render_plain(result)
    assert "1 prompt checked" in out
