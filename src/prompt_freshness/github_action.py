"""GitHub Action helper.

Run from a workflow after `prompt-freshness check --markdown report.md`.
If the check failed, opens (or updates) one tracking issue per repo so that
recurring stale-prompt reports don't pile up as duplicate issues.

Usage:
    python -m prompt_freshness.github_action \\
        --report report.md \\
        --check-exit-code "${{ steps.check.outcome }}"

No-op if `gh` is missing or the check passed.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


ISSUE_TITLE_PREFIX = "Stale prompts"
ISSUE_LABEL = "prompt-freshness"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True, help="Path to the markdown report.")
    parser.add_argument(
        "--check-exit-code", default="0",
        help="Exit code (or step outcome string) from `prompt-freshness check`.",
    )
    parser.add_argument(
        "--repo", default=os.environ.get("GITHUB_REPOSITORY", ""),
        help="owner/repo. Defaults to $GITHUB_REPOSITORY.",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Print what would be done instead of calling gh.",
    )
    args = parser.parse_args(argv)

    if not _is_failure(args.check_exit_code):
        print("prompt-freshness check passed; no issue to open.")
        return 0

    report_path = Path(args.report)
    if not report_path.exists():
        print(f"report file not found: {report_path}", file=sys.stderr)
        return 2
    body = report_path.read_text()
    if not args.repo:
        print("no repo set; pass --repo or set $GITHUB_REPOSITORY", file=sys.stderr)
        return 2

    title = f"{ISSUE_TITLE_PREFIX} as of {_dt.date.today().isoformat()}"
    if args.dry_run:
        print(f"DRY RUN: would open/update issue {title!r} on {args.repo}")
        print("--- body ---")
        print(body)
        return 0

    if not shutil.which("gh"):
        print("gh CLI not found; skipping issue management.", file=sys.stderr)
        return 0

    existing = _find_existing_issue(args.repo)
    if existing is None:
        _create_issue(args.repo, title, body)
    else:
        _update_issue(args.repo, existing, title, body)
    return 0


def _is_failure(value: str) -> bool:
    """Accept either '1', a non-zero int, or the Actions string 'failure'."""
    v = (value or "").strip().lower()
    if v in {"failure", "failed"}:
        return True
    try:
        return int(v) != 0
    except ValueError:
        return False


def _find_existing_issue(repo: str) -> int | None:
    out = subprocess.run(
        ["gh", "issue", "list", "--repo", repo, "--state", "open",
         "--label", ISSUE_LABEL, "--json", "number,title", "--limit", "1"],
        check=False, capture_output=True, text=True,
    )
    if out.returncode != 0:
        print(out.stderr, file=sys.stderr)
        return None
    try:
        issues = json.loads(out.stdout or "[]")
    except json.JSONDecodeError:
        return None
    return int(issues[0]["number"]) if issues else None


def _create_issue(repo: str, title: str, body: str) -> None:
    # Ensure the label exists; ignore failure if it already does.
    subprocess.run(
        ["gh", "label", "create", ISSUE_LABEL, "--repo", repo,
         "--description", "Tracked by prompt-freshness", "--color", "fbca04"],
        check=False, capture_output=True,
    )
    subprocess.run(
        ["gh", "issue", "create", "--repo", repo, "--title", title,
         "--body", body, "--label", ISSUE_LABEL],
        check=True,
    )


def _update_issue(repo: str, number: int, title: str, body: str) -> None:
    subprocess.run(
        ["gh", "issue", "edit", str(number), "--repo", repo,
         "--title", title, "--body", body],
        check=True,
    )
    subprocess.run(
        ["gh", "issue", "comment", str(number), "--repo", repo,
         "--body", f"Updated by prompt-freshness on {_dt.datetime.utcnow().isoformat()}Z."],
        check=True,
    )


if __name__ == "__main__":
    sys.exit(main())
