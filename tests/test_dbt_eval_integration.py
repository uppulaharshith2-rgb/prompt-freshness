"""dbt-eval integration tests — exercises the file-based suite parser without
importing dbt-eval itself."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from prompt_freshness.integrations.dbt_eval import (
    DbtEvalIntegrationError,
    discover_suites,
    mark_evaluated_from_suite,
    parse_suite,
)
from prompt_freshness.state import State, state_path_for


def _make_project(tmp_path: Path) -> Path:
    """Build a tiny project mirroring `examples/`: prompts/ + evals/."""
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "support.md").write_text("# support\n")
    (tmp_path / "prompts" / "extract.md").write_text("# extract\n")
    (tmp_path / "evals").mkdir()
    (tmp_path / "evals" / "support.yml").write_text(
        textwrap.dedent(
            """
            name: support
            prompt: ../prompts/support.md
            model: claude-sonnet-4-6
            cases:
              - id: case_a
                input: hi
            """
        )
    )
    return tmp_path


def test_discover_suites_in_evals_dir(tmp_path: Path):
    project = _make_project(tmp_path)
    found = discover_suites(project)
    assert len(found) == 1
    assert found[0].name == "support.yml"


def test_discover_suites_accepts_file_directly(tmp_path: Path):
    project = _make_project(tmp_path)
    found = discover_suites(project / "evals" / "support.yml")
    assert len(found) == 1


def test_parse_suite_extracts_top_level_prompt(tmp_path: Path):
    project = _make_project(tmp_path)
    resolution = parse_suite(project / "evals" / "support.yml")
    assert resolution.model == "claude-sonnet-4-6"
    assert resolution.name == "support"
    assert len(resolution.prompt_paths) == 1
    assert resolution.prompt_paths[0].name == "support.md"


def test_parse_suite_handles_per_case_prompts(tmp_path: Path):
    project = _make_project(tmp_path)
    (project / "evals" / "multi.yml").write_text(
        textwrap.dedent(
            """
            name: multi
            model: claude-haiku-4-5
            cases:
              - id: one
                prompt: ../prompts/support.md
              - id: two
                prompt: ../prompts/extract.md
            """
        )
    )
    resolution = parse_suite(project / "evals" / "multi.yml")
    assert {p.name for p in resolution.prompt_paths} == {"support.md", "extract.md"}


def test_parse_suite_prompts_list_form(tmp_path: Path):
    project = _make_project(tmp_path)
    (project / "evals" / "multi.yml").write_text(
        textwrap.dedent(
            """
            name: multi
            model: claude-haiku-4-5
            prompts:
              - ../prompts/support.md
              - ../prompts/extract.md
            """
        )
    )
    resolution = parse_suite(project / "evals" / "multi.yml")
    assert len(resolution.prompt_paths) == 2


def test_parse_suite_falls_back_to_convention(tmp_path: Path):
    # No `prompt:` / `prompts:` / per-case prompt; we should resolve by name.
    project = _make_project(tmp_path)
    (project / "evals" / "support.yml").write_text(
        textwrap.dedent(
            """
            name: support
            model: claude-sonnet-4-6
            cases:
              - id: case_a
                input: hi
            """
        )
    )
    resolution = parse_suite(project / "evals" / "support.yml")
    assert resolution.prompt_paths[0].name == "support.md"


def test_parse_suite_missing_prompt_is_error(tmp_path: Path):
    project = _make_project(tmp_path)
    (project / "evals" / "broken.yml").write_text(
        textwrap.dedent(
            """
            name: broken
            prompt: ../prompts/does-not-exist.md
            model: m
            """
        )
    )
    with pytest.raises(DbtEvalIntegrationError):
        parse_suite(project / "evals" / "broken.yml")


def test_mark_evaluated_from_suite_updates_state(tmp_path: Path):
    project = _make_project(tmp_path)
    state = State(prompts={}, state_path=state_path_for(project))
    updates = mark_evaluated_from_suite(
        state, project / "evals", manifest_dir=project, when=12345.0
    )
    assert ("prompts/support.md", "claude-sonnet-4-6") in updates
    assert state.prompts["prompts/support.md"].last_evaluated_at == 12345.0
    assert state.prompts["prompts/support.md"].source == "dbt-eval"


def test_model_override_wins(tmp_path: Path):
    project = _make_project(tmp_path)
    state = State(prompts={}, state_path=state_path_for(project))
    updates = mark_evaluated_from_suite(
        state,
        project / "evals" / "support.yml",
        manifest_dir=project,
        model_override="claude-opus-4-2",
        when=1.0,
    )
    assert updates == [("prompts/support.md", "claude-opus-4-2")]


def test_no_model_anywhere_is_error(tmp_path: Path):
    project = _make_project(tmp_path)
    (project / "evals" / "support.yml").write_text(
        textwrap.dedent(
            """
            name: support
            prompt: ../prompts/support.md
            cases:
              - id: x
                input: y
            """
        )
    )
    state = State(prompts={}, state_path=state_path_for(project))
    with pytest.raises(DbtEvalIntegrationError):
        mark_evaluated_from_suite(state, project / "evals", manifest_dir=project)
