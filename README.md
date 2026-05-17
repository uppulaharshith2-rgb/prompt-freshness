# prompt-freshness

> `dbt source freshness` for prompt templates. Per-(prompt, model) staleness — re-evaluation only counts against the **current** model alias.

Every analytics engineer knows `dbt source freshness`: declare how long
your sources are allowed to go un-loaded, get a warning or error when they
drift past that window. `prompt-freshness` ports that pattern to LLM
prompts — but with a twist that makes it useful instead of theatrical:

**Drift in the model alias resets the freshness clock.** If your prompt
was last evaluated against `claude-sonnet-4-5` and you are now calling
`claude-sonnet-4-6`, the elapsed wall-clock is irrelevant. The previous
evaluation tells you nothing about the new model, so the prompt is stale.

That single rule is what separates `prompt-freshness` from a `cron + grep`.

**Status**: v0.1 public alpha. ~850 LOC Python, zero LLM calls, MIT.

---

## Install

```bash
pip install prompt-freshness                          # once published to PyPI
pip install git+https://github.com/uppulaharshith2-rgb/prompt-freshness.git
curl -fsSL https://raw.githubusercontent.com/uppulaharshith2-rgb/prompt-freshness/main/install.sh | bash
```

Python 3.10+. Only runtime deps are `pyyaml` and `click`. `rich` is
optional and used purely for terminal color.

---

## 30-second example

`prompts.yml`:

```yaml
defaults:
  warn_after: 30d
  error_after: 90d

prompts:
  - path: prompts/support_triage.md
    model: claude-sonnet-4-6
    warn_after: 14d
    error_after: 30d

  - path: prompts/extract_invoice.md
    model: claude-haiku-4-5
    warn_after: 7d
    error_after: 21d
```

```bash
$ prompt-freshness check
prompt-freshness check

  [PASS ] prompts/support_triage.md     last evaluated 2d ago against claude-sonnet-4-6 (warn_after 14d)
  [WARN ] prompts/extract_invoice.md    last evaluated 9d ago against claude-haiku-4-5  (warn_after 7d) -- WARNING

2 prompts checked | 1 fresh | 1 warning | 0 stale | exit 0
```

Run it again after you bump `claude-sonnet-4-6` to `claude-sonnet-4-7`:

```bash
$ prompt-freshness check
prompt-freshness check

  [STALE] prompts/support_triage.md     last evaluated 2d ago against claude-sonnet-4-6 -- STALE
                                        model alias drifted: claude-sonnet-4-6 -> claude-sonnet-4-7
  [WARN ] prompts/extract_invoice.md    last evaluated 9d ago against claude-haiku-4-5  (warn_after 7d) -- WARNING

2 prompts checked | 0 fresh | 1 warning | 1 stale | exit 1
```

The alias-drift line is the headline feature. A naive "X days ago" check
would have shrugged at the 2-day-old evaluation. `prompt-freshness`
treats it as stale because it *is* stale: that evaluation was about a
model you are no longer calling.

---

## Why model-alias-drift matters

Three things make a prompt "fresh":

1. The template hasn't been edited since you last evaluated it.
2. The thresholds you set (`warn_after`, `error_after`) haven't elapsed.
3. **The evaluation was against the model alias you are now serving.**

(1) and (2) are obvious. (3) is the one teams skip and pay for. A prompt
that passes its eval suite against `claude-sonnet-4-5` is not validated
for `claude-sonnet-4-6` — the API call still works, but you have learned
nothing about whether the JSON schema still parses, the rationale field
still grounds, or the latency budget still holds.

`prompt-freshness` makes this explicit. The state file records *which*
model each evaluation was against, and the checker reports drift before
it reports elapsed time.

---

## CLI reference

```
prompt-freshness init [PATH]                       # scaffold prompts.yml + state dir
prompt-freshness check [PATH]                      # exit 1 if any prompt is stale
prompt-freshness mark-evaluated --prompt P [--model M] [--manifest D]
prompt-freshness mark-evaluated --suite S          [--model M] [--manifest D]
prompt-freshness status [PATH]                     # condensed, never fails
prompt-freshness --version
```

Exit codes:

- **0** — all fresh (warnings still allowed; they do not fail the run).
- **1** — at least one prompt is `STALE` or `UNEVALUATED`.
- **2** — manifest, state, or integration error.

`check --markdown out.md` writes a Markdown report alongside the terminal
output for pasting into GitHub issues or Slack.

---

## dbt-eval integration

The companion tool, [`dbt-eval`](https://github.com/uppulaharshith2-rgb/dbt-eval),
is `dbt test` syntax for LLM outputs. When you run a dbt-eval suite
against a prompt and it passes, that *is* a fresh evaluation — record it
in `prompt-freshness` so the freshness state matches reality.

```bash
# After your dbt-eval suite passes:
prompt-freshness mark-evaluated --suite ./examples/ --manifest ./examples/
```

This walks every `*.yml` under `examples/evals/`, extracts the prompts
each suite references (top-level `prompt:`, top-level `prompts:`, or
per-case `prompt:`), and records `now + suite.model` against each one.
The model alias comes from the suite YAML, so the state file
automatically tracks alias upgrades as you bump dbt-eval suites.

End-to-end demo using the shipped example:

```bash
git clone https://github.com/uppulaharshith2-rgb/prompt-freshness.git
cd prompt-freshness
pip install -e .

prompt-freshness check examples/                       # exit 1: nothing evaluated yet
prompt-freshness mark-evaluated --suite examples/ --manifest examples/
prompt-freshness check examples/                       # exit 1: extract_invoice still un-evaluated
prompt-freshness mark-evaluated --prompt prompts/extract_invoice.md --manifest examples/
prompt-freshness check examples/                       # exit 0: all fresh
```

---

## GitHub Action

`examples/.github/workflows/prompt-freshness.yml` runs `check` every
Monday at 09:00 UTC. If anything is stale, the bundled
`python -m prompt_freshness.github_action` helper opens (or updates) a
GitHub issue labelled `prompt-freshness` with the Markdown report
inlined. Subsequent failing runs update the same issue and append a
comment, so you get one rolling tracking ticket per repo rather than a
graveyard of duplicate issues.

```yaml
name: prompt-freshness
on:
  schedule: [{ cron: "0 9 * * 1" }]
  workflow_dispatch:
permissions:
  contents: read
  issues: write
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install prompt-freshness
      - id: check
        continue-on-error: true
        run: prompt-freshness check . --markdown report.md
      - if: steps.check.outcome == 'failure'
        env: { GH_TOKEN: "${{ secrets.GITHUB_TOKEN }}" }
        run: |
          python -m prompt_freshness.github_action \
            --report report.md \
            --check-exit-code "${{ steps.check.outcome }}" \
            --repo "$GITHUB_REPOSITORY"
      - if: steps.check.outcome == 'failure'
        run: exit 1
```

---

## Roadmap

- **v0.2**: Slack/Discord webhook notifications; multi-repo aggregation
  (one freshness dashboard across an org).
- **v0.3**: Airflow `PromptFreshnessSensor` so DAGs block on stale prompts.
- **v0.4**: Auto-mark integration with
  [`prompt-contracts`](https://github.com/uppulaharshith2-rgb/prompt-contracts) —
  a contract pass in CI marks the prompt evaluated, no extra step needed.
- **v0.5**: Git-aware staleness — a prompt edit that changes more than
  the frontmatter resets the freshness clock independently of time/alias.

---

## The suite

`prompt-freshness` is one of three tools that together provide
dbt-style governance for prompts:

- **[dbt-eval](https://github.com/uppulaharshith2-rgb/dbt-eval)** —
  declare what good output looks like, dev-time. `dbt test` syntax for
  LLMs.
- **[prompt-contracts](https://github.com/uppulaharshith2-rgb/prompt-contracts)** —
  enforce it at runtime. `raise / drop / quarantine` on schema violation.
- **prompt-freshness** (this) — keep both honest as models shift.
  Per-(prompt, model) staleness, model-alias drift detection.

You can adopt any one of them independently. Used together, you get the
same coverage data engineers expect from dbt: tests at dev time,
contracts at run time, freshness as a continuous backstop.

---

## License

MIT. See [LICENSE](LICENSE).

## Author

Built by [Harshith Uppula](https://github.com/uppulaharshith2-rgb) as
part of an effort to give prompt engineering the boring, declarative
governance that made dbt great for analytics. Issues and PRs welcome.
