"""Checker / freshness-evaluation tests."""

from __future__ import annotations

from pathlib import Path

from prompt_freshness.checker import Status, check, check_with
from prompt_freshness.manifest import load_manifest
from prompt_freshness.state import State, state_path_for


def _state_for(tmp_path: Path) -> State:
    return State(prompts={}, state_path=state_path_for(tmp_path))


def test_unevaluated_is_stale_for_exit_code(tiny_project: Path):
    result = check(tiny_project)
    assert result.total == 2
    assert {r.status for r in result.results} == {Status.UNEVALUATED}
    assert result.has_failures is True
    assert result.exit_code == 1


def test_fresh_within_warn_window(tiny_project: Path):
    manifest = load_manifest(tiny_project)
    state = _state_for(tiny_project)
    now = 10_000_000.0
    # All evaluated 1 day ago, against the correct models.
    state.upsert("prompts/a.md", "claude-sonnet-4-6", when=now - 86400)
    state.upsert("prompts/b.md", "claude-haiku-4-5", when=now - 86400)
    result = check_with(manifest, state, now=now)
    assert all(r.status is Status.FRESH for r in result.results)
    assert result.exit_code == 0


def test_warning_between_warn_and_error(tiny_project: Path):
    manifest = load_manifest(tiny_project)
    state = _state_for(tiny_project)
    now = 10_000_000.0
    # a.md: warn=14d, error=30d -> 20d ago == WARNING
    state.upsert("prompts/a.md", "claude-sonnet-4-6", when=now - 20 * 86400)
    state.upsert("prompts/b.md", "claude-haiku-4-5", when=now - 1)
    result = check_with(manifest, state, now=now)
    by_path = {r.path: r for r in result.results}
    assert by_path["prompts/a.md"].status is Status.WARNING
    assert by_path["prompts/b.md"].status is Status.FRESH
    # WARNING alone does not fail the run; it just warns. dbt source freshness
    # is identical here.
    assert result.exit_code == 0


def test_stale_past_error_window(tiny_project: Path):
    manifest = load_manifest(tiny_project)
    state = _state_for(tiny_project)
    now = 10_000_000.0
    # a.md: error_after = 30d. 45d ago == STALE.
    state.upsert("prompts/a.md", "claude-sonnet-4-6", when=now - 45 * 86400)
    state.upsert("prompts/b.md", "claude-haiku-4-5", when=now - 1)
    result = check_with(manifest, state, now=now)
    by_path = {r.path: r for r in result.results}
    assert by_path["prompts/a.md"].status is Status.STALE
    assert by_path["prompts/a.md"].model_drift is False
    assert "error_after" in by_path["prompts/a.md"].reason
    assert result.exit_code == 1


def test_model_alias_drift_is_stale_even_if_recent(tiny_project: Path):
    """The headline feature: drift wipes the freshness slate."""
    manifest = load_manifest(tiny_project)
    state = _state_for(tiny_project)
    now = 10_000_000.0
    # Evaluated 1 second ago but against an old alias.
    state.upsert("prompts/a.md", "claude-sonnet-4-5", when=now - 1)
    state.upsert("prompts/b.md", "claude-haiku-4-5", when=now - 1)
    result = check_with(manifest, state, now=now)
    by_path = {r.path: r for r in result.results}
    assert by_path["prompts/a.md"].status is Status.STALE
    assert by_path["prompts/a.md"].model_drift is True
    assert "claude-sonnet-4-5" in by_path["prompts/a.md"].reason
    assert "claude-sonnet-4-6" in by_path["prompts/a.md"].reason
    # b.md still matches its declared model, so it is fresh.
    assert by_path["prompts/b.md"].status is Status.FRESH


def test_drift_beats_age_in_reason(tiny_project: Path):
    """If both drift AND age would trigger STALE, the reason should call out
    the drift first because it is the actionable signal."""
    manifest = load_manifest(tiny_project)
    state = _state_for(tiny_project)
    now = 10_000_000.0
    state.upsert("prompts/a.md", "claude-sonnet-4-5", when=now - 999 * 86400)
    result = check_with(manifest, state, now=now)
    by_path = {r.path: r for r in result.results}
    assert "drift" in by_path["prompts/a.md"].reason.lower()


def test_counts_and_exit_code(tiny_project: Path):
    manifest = load_manifest(tiny_project)
    state = _state_for(tiny_project)
    now = 10_000_000.0
    state.upsert("prompts/a.md", "claude-sonnet-4-6", when=now - 20 * 86400)  # WARN
    state.upsert("prompts/b.md", "claude-haiku-4-5", when=now - 30 * 86400)  # STALE
    result = check_with(manifest, state, now=now)
    assert result.fresh_count == 0
    assert result.warning_count == 1
    assert result.stale_count == 1
    assert result.exit_code == 1
