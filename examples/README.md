# prompt-freshness example

A two-prompt project showing the v0 surface end-to-end.

## Layout

```
examples/
├── prompts/
│   ├── support_triage.md
│   └── extract_invoice.md
├── prompts.yml                # manifest
├── evals/
│   └── support_triage.yml     # dbt-eval-shape suite (for the integration demo)
└── .github/workflows/
    └── prompt-freshness.yml   # cron workflow that opens issues
```

## Walkthrough

```bash
# from repo root
pip install -e .

# first run: every prompt is "unevaluated" (red)
prompt-freshness check examples/

# mark a single prompt evaluated against its current model alias
prompt-freshness mark-evaluated \
  --prompt prompts/support_triage.md \
  --manifest examples/

# integration: mark every prompt the dbt-eval suite touches
prompt-freshness mark-evaluated \
  --suite examples/ \
  --manifest examples/

# now both prompts are green
prompt-freshness check examples/
```

## What to play with

- Edit `prompts.yml` and change `claude-sonnet-4-6` to `claude-sonnet-4-7`.
  Re-run `check`; the prompt flips to STALE *with an alias-drift message*
  even though the timestamp is fresh. That is the unique-vs-naive value.
- Drop `warn_after` to `1s` to force a WARNING; drop `error_after` to `1s`
  to force STALE-by-age.
- Wire the GitHub Action below in your own repo to get weekly issues.
