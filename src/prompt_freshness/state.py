"""State persistence: .prompt-freshness/state.json.

Records, per prompt path, the last evaluation timestamp AND the model alias
it was evaluated against. The model alias is half the key — drift in the
alias is what makes elapsed time alone insufficient.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path


STATE_DIRNAME = ".prompt-freshness"
STATE_FILENAME = "state.json"
SCHEMA_VERSION = 1


class StateError(ValueError):
    """Raised when state.json is malformed."""


@dataclass
class PromptState:
    """One row of state.json: when was this prompt last evaluated and against
    which model alias."""

    path: str
    last_evaluated_at: float  # unix seconds, UTC
    last_evaluated_model: str
    source: str = "manual"  # "manual" | "dbt-eval" | "github-action" | etc

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "PromptState":
        return cls(
            path=str(data["path"]),
            last_evaluated_at=float(data["last_evaluated_at"]),
            last_evaluated_model=str(data["last_evaluated_model"]),
            source=str(data.get("source", "manual")),
        )


@dataclass
class State:
    """All recorded prompt states, plus the on-disk path for save_state()."""

    prompts: dict[str, PromptState] = field(default_factory=dict)
    state_path: Path | None = None
    schema_version: int = SCHEMA_VERSION

    def upsert(
        self,
        path: str,
        model: str,
        *,
        when: float | None = None,
        source: str = "manual",
    ) -> PromptState:
        """Insert or replace the entry for `path`."""
        ts = time.time() if when is None else when
        ps = PromptState(
            path=path,
            last_evaluated_at=ts,
            last_evaluated_model=model,
            source=source,
        )
        self.prompts[path] = ps
        return ps

    def get(self, path: str) -> PromptState | None:
        return self.prompts.get(path)


def state_path_for(manifest_dir: str | Path) -> Path:
    """Compute the canonical state file path for a manifest directory."""
    return Path(manifest_dir).expanduser().resolve() / STATE_DIRNAME / STATE_FILENAME


def load_state(manifest_dir: str | Path) -> State:
    """Load state.json from <manifest_dir>/.prompt-freshness/. Returns an empty
    State if the file does not yet exist (first run)."""
    sp = state_path_for(manifest_dir)
    if not sp.exists():
        return State(prompts={}, state_path=sp)

    try:
        raw = json.loads(sp.read_text())
    except json.JSONDecodeError as exc:
        raise StateError(f"invalid JSON in {sp}: {exc}") from exc

    if not isinstance(raw, dict):
        raise StateError(f"{sp}: top level must be an object")

    version = raw.get("schema_version", 1)
    if version != SCHEMA_VERSION:
        raise StateError(
            f"{sp}: unsupported schema_version {version} "
            f"(this build supports {SCHEMA_VERSION})"
        )

    prompts_raw = raw.get("prompts") or {}
    if not isinstance(prompts_raw, dict):
        raise StateError(f"{sp}: `prompts` must be an object")

    prompts: dict[str, PromptState] = {}
    for key, value in prompts_raw.items():
        if not isinstance(value, dict):
            raise StateError(f"{sp}: prompts[{key!r}] must be an object")
        try:
            prompts[key] = PromptState.from_dict({**value, "path": value.get("path", key)})
        except (KeyError, ValueError, TypeError) as exc:
            raise StateError(f"{sp}: prompts[{key!r}] is malformed: {exc}") from exc

    return State(prompts=prompts, state_path=sp, schema_version=version)


def save_state(state: State, manifest_dir: str | Path | None = None) -> Path:
    """Persist state to disk. If `manifest_dir` is provided, it overrides
    state.state_path (useful for tests). Returns the path written."""
    if manifest_dir is not None:
        target = state_path_for(manifest_dir)
    elif state.state_path is not None:
        target = state.state_path
    else:
        raise StateError("save_state: state has no state_path and no manifest_dir given")

    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": state.schema_version,
        "prompts": {k: v.to_dict() for k, v in state.prompts.items()},
    }
    target.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    return target
