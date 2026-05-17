"""dbt-eval integration: parse dbt-eval YAML suites, list the prompts they
exercise, and mark them evaluated.

File-based only. We do not import or run dbt-eval — we read its YAML shape
and resolve the prompts it references. Conventions supported, in priority:

1. Top-level `prompt:` (single-prompt suite).
2. Top-level `prompts:` list (multi-prompt suite).
3. Per-case `prompt:` (when a suite covers multiple prompts).
4. Fallback: by-convention `prompts/<suite-name>.md` next to the suite.

Model alias: suite's top-level `model:`; overridable via `model_override`.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import yaml

from prompt_freshness.state import State


class DbtEvalIntegrationError(ValueError):
    """Raised when a dbt-eval suite cannot be parsed or resolved."""


@dataclass
class SuiteResolution:
    """What we extracted from a single suite YAML."""

    suite_path: Path
    name: str
    model: str | None
    prompt_paths: list[Path]  # absolute, deduplicated, existence-checked


def discover_suites(target: str | Path) -> list[Path]:
    """If `target` is a YAML file return [target]; if a dir, return all
    `*.yml` / `*.yaml` files under `evals/` recursively, or under the dir
    itself if no `evals/` subdir is present."""
    p = Path(target).expanduser().resolve()
    if p.is_file():
        return [p]
    if not p.is_dir():
        raise DbtEvalIntegrationError(f"path not found: {p}")

    evals_dir = p / "evals"
    search_root = evals_dir if evals_dir.is_dir() else p
    suites = sorted(
        list(search_root.rglob("*.yml")) + list(search_root.rglob("*.yaml"))
    )
    # Skip the prompt-freshness manifest itself if it happens to live alongside.
    return [s for s in suites if s.name != "prompts.yml"]


def parse_suite(suite_path: str | Path) -> SuiteResolution:
    """Parse one dbt-eval suite YAML and resolve its prompt file references."""
    sp = Path(suite_path).expanduser().resolve()
    try:
        raw = yaml.safe_load(sp.read_text()) or {}
    except yaml.YAMLError as exc:
        raise DbtEvalIntegrationError(f"invalid YAML in {sp}: {exc}") from exc
    if not isinstance(raw, dict):
        raise DbtEvalIntegrationError(f"{sp}: top level must be a mapping")

    name = str(raw.get("name") or sp.stem)
    model = raw.get("model")
    if model is not None:
        model = str(model)

    refs: list[str] = []
    if isinstance(raw.get("prompt"), str):
        refs.append(raw["prompt"])
    if isinstance(raw.get("prompts"), list):
        refs.extend(str(r) for r in raw["prompts"] if isinstance(r, str))
    for case in raw.get("cases") or []:
        if isinstance(case, dict) and isinstance(case.get("prompt"), str):
            refs.append(case["prompt"])

    if not refs:
        # Fall back to convention: prompts/<suite-name>.md relative to suite.
        guess = sp.parent.parent / "prompts" / f"{name}.md"
        if guess.exists():
            refs.append(str(guess))

    resolved: list[Path] = []
    seen: set[Path] = set()
    for ref in refs:
        candidate = (sp.parent / ref).resolve()
        if not candidate.exists():
            raise DbtEvalIntegrationError(
                f"{sp}: referenced prompt not found: {ref}"
            )
        if candidate in seen:
            continue
        seen.add(candidate)
        resolved.append(candidate)

    return SuiteResolution(
        suite_path=sp,
        name=name,
        model=model,
        prompt_paths=resolved,
    )


def mark_evaluated_from_suite(
    state: State,
    suite_target: str | Path,
    *,
    manifest_dir: str | Path,
    model_override: str | None = None,
    when: float | None = None,
) -> list[tuple[str, str]]:
    """Apply a `mark-evaluated` to every prompt referenced by every suite under
    `suite_target`. Returns a list of (relative-path, model) tuples for the
    caller to surface in logs.

    Model resolution priority: model_override > suite.model. If neither is set,
    raise — a freshness mark requires a known model alias."""
    base = Path(manifest_dir).expanduser().resolve()
    ts = time.time() if when is None else when

    updates: list[tuple[str, str]] = []
    for suite_path in discover_suites(suite_target):
        resolution = parse_suite(suite_path)
        model = model_override or resolution.model
        if not model:
            raise DbtEvalIntegrationError(
                f"{suite_path}: cannot mark evaluated without a model alias; "
                f"set `model:` in the suite or pass --model on the CLI"
            )
        for absolute in resolution.prompt_paths:
            try:
                rel = absolute.relative_to(base).as_posix()
            except ValueError:
                rel = absolute.as_posix()
            state.upsert(rel, model, when=ts, source="dbt-eval")
            updates.append((rel, model))
    return updates
