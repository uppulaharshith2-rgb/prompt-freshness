"""Report rendering: terminal table + Markdown.

Rich is used when available for color; we degrade gracefully to plain ASCII so
CI logs stay readable without ANSI escapes.
"""

from __future__ import annotations

import os
import sys
from io import StringIO
from typing import TextIO

from prompt_freshness.checker import CheckResult, PromptResult, Status, humanize_age


SYMBOL = {
    Status.FRESH: "PASS",
    Status.WARNING: "WARN",
    Status.STALE: "STALE",
    Status.UNEVALUATED: "NEW",
}


def _use_color(stream: TextIO) -> bool:
    """Color iff Rich is installed, stream is a TTY, and NO_COLOR isn't set."""
    if os.environ.get("NO_COLOR"):
        return False
    if not hasattr(stream, "isatty") or not stream.isatty():
        return False
    try:
        import rich  # noqa: F401
    except ImportError:
        return False
    return True


def render_terminal(result: CheckResult, stream: TextIO | None = None) -> None:
    """Print the terminal report to `stream` (default: stdout)."""
    stream = stream if stream is not None else sys.stdout
    if _use_color(stream):
        _render_rich(result, stream)
    else:
        stream.write(render_plain(result))


def render_plain(result: CheckResult) -> str:
    """Plain-ASCII renderer. Pure function — easy to snapshot in tests."""
    buf = StringIO()
    buf.write("prompt-freshness check\n\n")
    if not result.results:
        buf.write("  (no prompts found in manifest)\n\n0 prompts checked\n")
        return buf.getvalue()

    width = max(len(r.path) for r in result.results)
    for r in result.results:
        buf.write(f"  [{SYMBOL[r.status]:<5}] {r.path.ljust(width)}  {_describe(r)}\n")
        if r.model_drift:
            indent = " " * (4 + width + 1)
            buf.write(
                f"{indent}model alias drifted: "
                f"{r.last_evaluated_model} -> {r.entry.model}\n"
            )
    buf.write("\n")
    buf.write(_summary_line(result))
    buf.write("\n")
    return buf.getvalue()


def _describe(r: PromptResult) -> str:
    if r.status is Status.UNEVALUATED:
        return f"never evaluated against {r.entry.model} (warn_after {r.entry.warn_after})"
    age = humanize_age(r.age_seconds)
    if r.status is Status.FRESH:
        return (
            f"last evaluated {age} ago against {r.last_evaluated_model} "
            f"(warn_after {r.entry.warn_after})"
        )
    if r.status is Status.WARNING:
        return (
            f"last evaluated {age} ago against {r.last_evaluated_model} "
            f"(warn_after {r.entry.warn_after}) -- WARNING"
        )
    if r.model_drift:
        return f"last evaluated {age} ago against {r.last_evaluated_model} -- STALE"
    return (
        f"last evaluated {age} ago against {r.last_evaluated_model} "
        f"(error_after {r.entry.error_after}) -- STALE"
    )


def _summary_line(result: CheckResult) -> str:
    n = result.total
    return (
        f"{n} prompt{'s' if n != 1 else ''} checked | "
        f"{result.fresh_count} fresh | "
        f"{result.warning_count} warning | "
        f"{result.stale_count} stale | "
        f"exit {result.exit_code}"
    )


def _render_rich(result: CheckResult, stream: TextIO) -> None:
    """Color renderer. Defers Rich import so the lib stays optional."""
    from rich.console import Console
    from rich.text import Text

    console = Console(file=stream, force_terminal=True, no_color=False)
    console.print("prompt-freshness check\n", style="bold")
    if not result.results:
        console.print("  (no prompts found in manifest)\n", style="dim")
        console.print("0 prompts checked")
        return

    color_for = {
        Status.FRESH: "green",
        Status.WARNING: "yellow",
        Status.STALE: "red",
        Status.UNEVALUATED: "red",
    }
    width = max(len(r.path) for r in result.results)
    for r in result.results:
        color = color_for[r.status]
        line = Text("  ")
        line.append(f"[{SYMBOL[r.status]:<5}] ", style=f"bold {color}")
        line.append(f"{r.path.ljust(width)}  ", style="cyan")
        line.append(_describe(r))
        console.print(line)
        if r.model_drift:
            indent = " " * (4 + 7 + width + 2)
            console.print(
                Text(
                    f"{indent}model alias drifted: "
                    f"{r.last_evaluated_model} -> {r.entry.model}",
                    style=f"dim {color}",
                )
            )
    console.print()
    console.print(_summary_line(result))


def render_markdown(result: CheckResult) -> str:
    """Markdown renderer for GitHub issues / PR comments."""
    buf = StringIO()
    buf.write("# prompt-freshness report\n\n")
    if not result.results:
        buf.write("_No prompts found in manifest._\n")
        return buf.getvalue()

    buf.write(
        f"**Summary:** {result.total} checked - "
        f"{result.fresh_count} fresh, "
        f"{result.warning_count} warning, "
        f"{result.stale_count} stale.\n\n"
    )
    buf.write("| Status | Prompt | Model | Last eval | Reason |\n")
    buf.write("|---|---|---|---|---|\n")
    for r in result.results:
        age = humanize_age(r.age_seconds)
        last = r.last_evaluated_model or "(none)"
        buf.write(
            f"| {SYMBOL[r.status]} | `{r.path}` | `{r.entry.model}` "
            f"| {age} ago against `{last}` | {r.reason} |\n"
        )

    drifted = [r for r in result.results if r.model_drift]
    if drifted:
        buf.write("\n## Model-alias drift\n\n")
        buf.write(
            "These prompts were last evaluated against a different model "
            "than they now declare. Re-evaluate before trusting them.\n\n"
        )
        for r in drifted:
            buf.write(f"- `{r.path}`: `{r.last_evaluated_model}` -> `{r.entry.model}`\n")

    buf.write(
        "\n_Generated by [prompt-freshness]"
        "(https://github.com/uppulaharshith2-rgb/prompt-freshness)._\n"
    )
    return buf.getvalue()
