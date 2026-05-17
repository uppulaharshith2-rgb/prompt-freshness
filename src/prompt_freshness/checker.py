"""Freshness evaluation.

The model-alias-drift rule: if state.last_evaluated_model != entry.model, the
freshness clock is *reset* — drift always demotes the prompt to STALE because
the previous evaluation tells you nothing about the new model. This is the
unique value vs a naive "X days ago" check.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from prompt_freshness.manifest import Manifest, PromptEntry, load_manifest
from prompt_freshness.state import PromptState, State, load_state


class Status(str, Enum):
    """Per-prompt result classification, mirroring dbt source freshness."""

    FRESH = "fresh"
    WARNING = "warning"
    STALE = "stale"
    UNEVALUATED = "unevaluated"  # no state entry; treated as stale for exit code

    def is_problem(self) -> bool:
        return self in (Status.STALE, Status.UNEVALUATED)


@dataclass
class PromptResult:
    """Outcome of checking one prompt."""

    entry: PromptEntry
    status: Status
    reason: str
    age_seconds: int | None  # None if never evaluated
    last_evaluated_model: str | None
    model_drift: bool  # current model != last evaluated model
    state: PromptState | None = None  # raw row for downstream reporters

    @property
    def path(self) -> str:
        return self.entry.path


@dataclass
class CheckResult:
    """Aggregate result from checking all prompts in a manifest."""

    results: list[PromptResult] = field(default_factory=list)
    manifest_dir: Path | None = None

    @property
    def fresh_count(self) -> int:
        return sum(1 for r in self.results if r.status is Status.FRESH)

    @property
    def warning_count(self) -> int:
        return sum(1 for r in self.results if r.status is Status.WARNING)

    @property
    def stale_count(self) -> int:
        # UNEVALUATED is reported alongside STALE in the summary because both
        # indicate "this prompt has not been freshness-validated against the
        # current model" and both produce exit-1.
        return sum(1 for r in self.results if r.status.is_problem())

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def has_failures(self) -> bool:
        return self.stale_count > 0

    @property
    def exit_code(self) -> int:
        return 1 if self.has_failures else 0


def check(
    manifest_path: str | Path,
    *,
    now: float | None = None,
) -> CheckResult:
    """Top-level check: load manifest + state, evaluate every prompt."""
    manifest = load_manifest(manifest_path)
    if manifest.manifest_path is None:
        raise RuntimeError("manifest loaded without a path; cannot locate state")
    base_dir = manifest.manifest_path.parent
    state = load_state(base_dir)
    return check_with(manifest, state, now=now)


def check_with(
    manifest: Manifest,
    state: State,
    *,
    now: float | None = None,
) -> CheckResult:
    """Evaluate freshness for every entry in `manifest` against `state`.

    Pure function over inputs; no filesystem access. Easy to unit-test."""
    ts = time.time() if now is None else now
    results: list[PromptResult] = []
    for entry in manifest.prompts:
        results.append(_evaluate(entry, state.get(entry.path), ts))
    base = manifest.manifest_path.parent if manifest.manifest_path else None
    return CheckResult(results=results, manifest_dir=base)


def _evaluate(
    entry: PromptEntry,
    state_row: PromptState | None,
    now: float,
) -> PromptResult:
    if state_row is None:
        return PromptResult(
            entry=entry,
            status=Status.UNEVALUATED,
            reason="never evaluated",
            age_seconds=None,
            last_evaluated_model=None,
            model_drift=False,
            state=None,
        )

    age = max(0, int(now - state_row.last_evaluated_at))
    drift = state_row.last_evaluated_model != entry.model

    if drift:
        # Hard rule: alias drift wipes the freshness slate. Stale, full stop.
        return PromptResult(
            entry=entry,
            status=Status.STALE,
            reason=(
                f"model alias drifted: "
                f"{state_row.last_evaluated_model} -> {entry.model}"
            ),
            age_seconds=age,
            last_evaluated_model=state_row.last_evaluated_model,
            model_drift=True,
            state=state_row,
        )

    if age >= entry.error_after_seconds:
        return PromptResult(
            entry=entry,
            status=Status.STALE,
            reason=f"age {_humanize(age)} >= error_after {entry.error_after}",
            age_seconds=age,
            last_evaluated_model=state_row.last_evaluated_model,
            model_drift=False,
            state=state_row,
        )
    if age >= entry.warn_after_seconds:
        return PromptResult(
            entry=entry,
            status=Status.WARNING,
            reason=f"age {_humanize(age)} >= warn_after {entry.warn_after}",
            age_seconds=age,
            last_evaluated_model=state_row.last_evaluated_model,
            model_drift=False,
            state=state_row,
        )

    return PromptResult(
        entry=entry,
        status=Status.FRESH,
        reason=f"age {_humanize(age)} < warn_after {entry.warn_after}",
        age_seconds=age,
        last_evaluated_model=state_row.last_evaluated_model,
        model_drift=False,
        state=state_row,
    )


def _humanize(seconds: int) -> str:
    """Render a duration the way dbt source freshness does: '2d ago', '13h ago'."""
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m"
    if seconds < 86400:
        return f"{seconds // 3600}h"
    return f"{seconds // 86400}d"


# Re-exported for reporter.py — keep humanize wording consistent.
def humanize_age(seconds: int | None) -> str:
    if seconds is None:
        return "never"
    return _humanize(seconds)
