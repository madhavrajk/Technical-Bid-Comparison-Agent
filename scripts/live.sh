#!/usr/bin/env bash
# Runs one command with the API key read from a file, so the key never sits in your shell or its history.
#   ANTHROPIC_KEY_FILE=~/.anthropic-key scripts/live.sh python run_tbc.py --live --budget 1
# Real calls are only made with --live, and only under the hard cap given with --budget.
set -euo pipefail
key_file="${ANTHROPIC_KEY_FILE:-$HOME/.anthropic-key}"
[ -s "$key_file" ] || { echo "No key file at $key_file. Set ANTHROPIC_KEY_FILE to the file that holds your key."; exit 1; }
ANTHROPIC_API_KEY="$(tr -d '[:space:]' < "$key_file")" exec "$@"
