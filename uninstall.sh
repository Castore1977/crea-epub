#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$SCRIPT_DIR/.venv"

echo "=== Crea EPUB — Uninstaller ==="

if [[ -d "$VENV_DIR" ]]; then
    echo "Removing virtual environment: $VENV_DIR"
    rm -rf "$VENV_DIR"
else
    echo "No virtual environment found at $VENV_DIR."
fi

find "$SCRIPT_DIR" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true

echo "Uninstall complete."
echo "Note: Your personal files in Input/ and Output/ were NOT deleted."
