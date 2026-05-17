"""State persistence tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from prompt_freshness.state import (
    State,
    StateError,
    load_state,
    save_state,
    state_path_for,
)


def test_load_missing_state_returns_empty(tmp_path: Path):
    state = load_state(tmp_path)
    assert state.prompts == {}
    assert state.state_path == state_path_for(tmp_path)


def test_roundtrip(tmp_path: Path):
    state = State(prompts={}, state_path=state_path_for(tmp_path))
    state.upsert("prompts/a.md", "claude-sonnet-4-6", when=1_000_000.0)
    state.upsert("prompts/b.md", "claude-haiku-4-5", when=2_000_000.0)
    save_state(state)

    reloaded = load_state(tmp_path)
    assert set(reloaded.prompts) == {"prompts/a.md", "prompts/b.md"}
    assert reloaded.prompts["prompts/a.md"].last_evaluated_at == 1_000_000.0
    assert reloaded.prompts["prompts/a.md"].last_evaluated_model == "claude-sonnet-4-6"
    assert reloaded.prompts["prompts/b.md"].source == "manual"


def test_upsert_overwrites(tmp_path: Path):
    state = State(prompts={}, state_path=state_path_for(tmp_path))
    state.upsert("p.md", "old", when=100.0)
    state.upsert("p.md", "new", when=200.0)
    assert state.prompts["p.md"].last_evaluated_model == "new"
    assert state.prompts["p.md"].last_evaluated_at == 200.0


def test_unsupported_schema_version_is_error(tmp_path: Path):
    sp = state_path_for(tmp_path)
    sp.parent.mkdir(parents=True)
    sp.write_text(json.dumps({"schema_version": 99, "prompts": {}}))
    with pytest.raises(StateError):
        load_state(tmp_path)


def test_malformed_json_is_error(tmp_path: Path):
    sp = state_path_for(tmp_path)
    sp.parent.mkdir(parents=True)
    sp.write_text("{not json")
    with pytest.raises(StateError):
        load_state(tmp_path)


def test_malformed_prompt_row_is_error(tmp_path: Path):
    sp = state_path_for(tmp_path)
    sp.parent.mkdir(parents=True)
    sp.write_text(json.dumps({"schema_version": 1, "prompts": {"p.md": "string"}}))
    with pytest.raises(StateError):
        load_state(tmp_path)


def test_save_requires_target(tmp_path: Path):
    state = State(prompts={}, state_path=None)
    with pytest.raises(StateError):
        save_state(state)
    # but explicit manifest_dir works
    save_state(state, manifest_dir=tmp_path)
    assert state_path_for(tmp_path).exists()
