"""Shared pytest fixtures."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest


@pytest.fixture
def tiny_project(tmp_path: Path) -> Path:
    """A minimal manifest + two prompt files in tmp_path."""
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "a.md").write_text("# A\n")
    (tmp_path / "prompts" / "b.md").write_text("# B\n")
    (tmp_path / "prompts.yml").write_text(
        textwrap.dedent(
            """
            defaults:
              warn_after: 30d
              error_after: 90d
            prompts:
              - path: prompts/a.md
                model: claude-sonnet-4-6
                warn_after: 14d
                error_after: 30d
              - path: prompts/b.md
                model: claude-haiku-4-5
                warn_after: 7d
                error_after: 21d
            """
        ).strip()
        + "\n"
    )
    return tmp_path
