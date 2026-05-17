"""Manifest parser tests."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from prompt_freshness.manifest import (
    ManifestError,
    load_manifest,
    parse_duration,
)


def test_parse_duration_units():
    assert parse_duration("30s") == 30
    assert parse_duration("5m") == 300
    assert parse_duration("2h") == 7200
    assert parse_duration("7d") == 604800
    assert parse_duration("1w") == 604800
    assert parse_duration(42) == 42


def test_parse_duration_invalid():
    with pytest.raises(ManifestError):
        parse_duration("forever")
    with pytest.raises(ManifestError):
        parse_duration("7days")


def test_load_manifest_basic(tiny_project: Path):
    m = load_manifest(tiny_project)
    paths = sorted(e.path for e in m.prompts)
    assert paths == ["prompts/a.md", "prompts/b.md"]
    by_path = {e.path: e for e in m.prompts}
    assert by_path["prompts/a.md"].model == "claude-sonnet-4-6"
    assert by_path["prompts/a.md"].warn_after_seconds == 14 * 86400
    assert by_path["prompts/b.md"].model == "claude-haiku-4-5"


def test_load_manifest_accepts_file_path(tiny_project: Path):
    m = load_manifest(tiny_project / "prompts.yml")
    assert len(m.prompts) == 2


def test_load_manifest_missing_path_is_error(tmp_path: Path):
    (tmp_path / "prompts.yml").write_text(
        textwrap.dedent(
            """
            defaults: {model: m, warn_after: 1d, error_after: 2d}
            prompts:
              - path: nope.md
                model: m
            """
        )
    )
    with pytest.raises(ManifestError):
        load_manifest(tmp_path)


def test_glob_expansion(tmp_path: Path):
    (tmp_path / "prompts").mkdir()
    for name in ("a.md", "b.md", "c.md"):
        (tmp_path / "prompts" / name).write_text("x")
    (tmp_path / "prompts.yml").write_text(
        textwrap.dedent(
            """
            defaults: {warn_after: 30d, error_after: 90d}
            prompts:
              - path: prompts/*.md
                model: claude-sonnet-4-6
            """
        )
    )
    m = load_manifest(tmp_path)
    assert sorted(e.path for e in m.prompts) == [
        "prompts/a.md",
        "prompts/b.md",
        "prompts/c.md",
    ]


def test_explicit_entry_beats_later_glob(tmp_path: Path):
    """When an explicit entry precedes a glob that would also match, the
    explicit wins (per first-write-wins rule in the loader)."""
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "a.md").write_text("x")
    (tmp_path / "prompts" / "b.md").write_text("x")
    (tmp_path / "prompts.yml").write_text(
        textwrap.dedent(
            """
            defaults: {warn_after: 30d, error_after: 90d}
            prompts:
              - path: prompts/a.md
                model: explicit-model
                warn_after: 1d
              - path: prompts/*.md
                model: fallback-model
            """
        )
    )
    m = load_manifest(tmp_path)
    by_path = {e.path: e for e in m.prompts}
    assert by_path["prompts/a.md"].model == "explicit-model"
    assert by_path["prompts/a.md"].warn_after_seconds == 86400
    assert by_path["prompts/b.md"].model == "fallback-model"


def test_warn_greater_than_error_rejected(tmp_path: Path):
    (tmp_path / "p.md").write_text("x")
    (tmp_path / "prompts.yml").write_text(
        textwrap.dedent(
            """
            prompts:
              - path: p.md
                model: m
                warn_after: 30d
                error_after: 7d
            """
        )
    )
    with pytest.raises(ManifestError):
        load_manifest(tmp_path)


def test_glob_with_no_matches_is_silent(tmp_path: Path):
    (tmp_path / "prompts.yml").write_text(
        textwrap.dedent(
            """
            prompts:
              - path: nothing/*.md
                model: m
            """
        )
    )
    m = load_manifest(tmp_path)
    assert m.prompts == []


def test_invalid_yaml(tmp_path: Path):
    (tmp_path / "prompts.yml").write_text(":\n :\n: : : not yaml")
    with pytest.raises(ManifestError):
        load_manifest(tmp_path)


def test_missing_model_with_no_default_is_error(tmp_path: Path):
    (tmp_path / "p.md").write_text("x")
    (tmp_path / "prompts.yml").write_text(
        textwrap.dedent(
            """
            prompts:
              - path: p.md
            """
        )
    )
    with pytest.raises(ManifestError):
        load_manifest(tmp_path)
