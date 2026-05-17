"""Manifest parsing: reads prompts.yml, expands globs, applies defaults."""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import yaml


DEFAULT_WARN_AFTER = "30d"
DEFAULT_ERROR_AFTER = "90d"


class ManifestError(ValueError):
    """Raised when prompts.yml cannot be parsed or is structurally invalid."""


@dataclass(frozen=True)
class PromptEntry:
    """One (path, model, thresholds) tuple after glob expansion."""

    path: str  # repo-relative POSIX path
    model: str
    warn_after_seconds: int
    error_after_seconds: int

    @property
    def warn_after(self) -> str:
        return _format_duration(self.warn_after_seconds)

    @property
    def error_after(self) -> str:
        return _format_duration(self.error_after_seconds)


@dataclass
class Manifest:
    """Parsed prompts.yml. `prompts` is the expanded, deduplicated list."""

    prompts: list[PromptEntry]
    defaults: dict = field(default_factory=dict)
    manifest_path: Path | None = None


def load_manifest(path: str | Path) -> Manifest:
    """Load + expand a prompts.yml. `path` may be the file or its directory."""
    manifest_path = _resolve_manifest_path(path)
    try:
        raw = yaml.safe_load(manifest_path.read_text()) or {}
    except yaml.YAMLError as exc:
        raise ManifestError(f"invalid YAML in {manifest_path}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ManifestError(f"{manifest_path}: top level must be a mapping")

    defaults = raw.get("defaults") or {}
    if not isinstance(defaults, dict):
        raise ManifestError(f"{manifest_path}: `defaults` must be a mapping")

    default_warn = parse_duration(defaults.get("warn_after", DEFAULT_WARN_AFTER))
    default_error = parse_duration(defaults.get("error_after", DEFAULT_ERROR_AFTER))
    default_model = defaults.get("model")

    entries_raw = raw.get("prompts") or []
    if not isinstance(entries_raw, list):
        raise ManifestError(f"{manifest_path}: `prompts` must be a list")

    base_dir = manifest_path.parent
    seen: dict[str, PromptEntry] = {}

    for idx, entry in enumerate(entries_raw):
        if not isinstance(entry, dict):
            raise ManifestError(
                f"{manifest_path}: prompts[{idx}] must be a mapping"
            )
        pattern = entry.get("path")
        if not pattern or not isinstance(pattern, str):
            raise ManifestError(
                f"{manifest_path}: prompts[{idx}] missing required `path`"
            )
        model = entry.get("model", default_model)
        if not model:
            raise ManifestError(
                f"{manifest_path}: prompts[{idx}] has no `model` and no default"
            )
        warn = parse_duration(entry.get("warn_after", default_warn))
        err = parse_duration(entry.get("error_after", default_error))
        if warn > err:
            raise ManifestError(
                f"{manifest_path}: prompts[{idx}] warn_after > error_after"
            )

        matched = _expand_pattern(base_dir, pattern)
        if not matched:
            # An explicit (non-glob) path that doesn't resolve is an error.
            # A glob with no matches is a warning-as-soft-error: still record
            # the pattern so users see "no files matched" instead of silent skip.
            if _is_glob(pattern):
                # No files; skip silently. Users will see "0 prompts checked".
                continue
            raise ManifestError(
                f"{manifest_path}: prompts[{idx}] path {pattern!r} not found"
            )

        for rel in matched:
            # First-write-wins: earlier explicit entries override later globs.
            if rel in seen:
                continue
            seen[rel] = PromptEntry(
                path=rel,
                model=model,
                warn_after_seconds=warn,
                error_after_seconds=err,
            )

    return Manifest(
        prompts=list(seen.values()),
        defaults=defaults,
        manifest_path=manifest_path,
    )


def _resolve_manifest_path(path: str | Path) -> Path:
    p = Path(path).expanduser()
    if p.is_dir():
        p = p / "prompts.yml"
    if not p.exists():
        raise ManifestError(f"manifest not found: {p}")
    return p.resolve()


def _is_glob(pattern: str) -> bool:
    return any(ch in pattern for ch in "*?[")


def _expand_pattern(base_dir: Path, pattern: str) -> list[str]:
    """Return repo-relative POSIX paths that match `pattern` under base_dir."""
    if not _is_glob(pattern):
        candidate = (base_dir / pattern).resolve()
        if candidate.exists() and candidate.is_file():
            return [_rel_posix(base_dir, candidate)]
        return []

    matches: list[str] = []
    # Walk only the parts under base_dir to keep this filesystem-local.
    for f in sorted(base_dir.glob(pattern)):
        if f.is_file():
            matches.append(_rel_posix(base_dir, f.resolve()))
    return matches


def _rel_posix(base_dir: Path, candidate: Path) -> str:
    try:
        rel = candidate.relative_to(base_dir.resolve())
    except ValueError:
        # File lives outside the manifest dir; keep absolute as a stable key.
        return candidate.as_posix()
    return rel.as_posix()


_DURATION_RE = re.compile(r"^\s*(\d+)\s*([smhdw])\s*$", re.IGNORECASE)
_DURATION_UNITS = {
    "s": 1,
    "m": 60,
    "h": 60 * 60,
    "d": 60 * 60 * 24,
    "w": 60 * 60 * 24 * 7,
}


def parse_duration(value: str | int) -> int:
    """Parse '7d', '90d', '12h' into seconds. Ints pass through as-is."""
    if isinstance(value, int):
        return value
    m = _DURATION_RE.match(str(value))
    if not m:
        raise ManifestError(
            f"invalid duration {value!r}; use forms like '7d', '12h', '30m'"
        )
    return int(m.group(1)) * _DURATION_UNITS[m.group(2).lower()]


def _format_duration(seconds: int) -> str:
    """Format seconds back into '14d' / '12h' style. Days preferred over weeks
    so '14d' displays as '14d', not '2w' (matches how thresholds are written)."""
    if seconds <= 0:
        return "0s"
    for unit, factor in (("d", 86400), ("h", 3600), ("m", 60)):
        if seconds % factor == 0:
            return f"{seconds // factor}{unit}"
    return f"{seconds}s"


def iter_paths(manifest: Manifest) -> Iterable[str]:
    """Convenience iterator over the resolved prompt paths."""
    for e in manifest.prompts:
        yield e.path


def matches_any(prompt_path: str, patterns: list[str]) -> bool:
    """Glob-match helper used by `mark-evaluated --suite` to filter prompts."""
    return any(fnmatch.fnmatch(prompt_path, p) for p in patterns)
