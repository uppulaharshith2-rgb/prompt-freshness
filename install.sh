#!/usr/bin/env bash
# prompt-freshness installer
# usage: curl -fsSL https://raw.githubusercontent.com/uppulaharshith2-rgb/prompt-freshness/main/install.sh | bash
set -euo pipefail

REPO="https://github.com/uppulaharshith2-rgb/prompt-freshness.git"
DEST="${PROMPT_FRESHNESS_HOME:-$HOME/.prompt-freshness}"

if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 not found on PATH. Install Python 3.10+ first." >&2
  exit 1
fi

if [ -d "$DEST/.git" ]; then
  echo "Updating $DEST"
  git -C "$DEST" pull --ff-only
else
  echo "Cloning $REPO -> $DEST"
  git clone "$REPO" "$DEST"
fi

echo "Installing prompt-freshness from $DEST"
python3 -m pip install --user -e "$DEST"

cat <<'EOM'

prompt-freshness installed.

Quickstart:
  cd path/to/your/prompts
  prompt-freshness init
  prompt-freshness check

Docs: https://github.com/uppulaharshith2-rgb/prompt-freshness
EOM
