#!/usr/bin/env bash
set -euo pipefail

# Universal uninstaller for ctxforge (safe to run via curl | bash or locally).
# Removes only ctxforge-owned binaries/scripts from ~/.local/bin and never touches user projects.

BIN_DIR="${XDG_BIN_HOME:-$HOME/.local/bin}"
TARGETS=(
  "$BIN_DIR/ctxforge"
  "$BIN_DIR/ctxforge.py"
  "$BIN_DIR/dump"
  "$BIN_DIR/dump-tui.py"
)

removed_any=0
for target in "${TARGETS[@]}"; do
  if [ -L "$target" ] || [ -f "$target" ]; then
    rm -f -- "$target"
    echo "Removed: $target"
    removed_any=1
  fi
done

if [ "$removed_any" -eq 0 ]; then
  echo "Nothing to remove in $BIN_DIR (ctxforge is not installed there)."
else
  echo "ctxforge uninstalled cleanly."
fi
