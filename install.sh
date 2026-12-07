#!/usr/bin/env bash
set -euo pipefail

REPO_RAW_BASE="${CTXFORGE_RAW_URL:-https://raw.githubusercontent.com/si2hay/ctxforge/main}"
BIN_DIR="$HOME/.local/bin"
SCRIPT_PATH="$BIN_DIR/ctxforge.py"
CMD_PATH="$BIN_DIR/ctxforge"
ALIAS_DUMP_PATH="$BIN_DIR/dump"

PY_BIN=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1; then
    if "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
      PY_BIN="$candidate"
      break
    fi
  fi
done

if [ -z "$PY_BIN" ]; then
  echo "Error: Python 3.10 or newer is required." >&2
  echo "Install Python 3.10+ via your package manager (e.g. pacman, apt, dnf) or python.org." >&2
  exit 1
fi

mkdir -p "$BIN_DIR"
echo "Installing ctxforge using $PY_BIN..."

if [ -f "./ctxforge.py" ]; then
  cp "./ctxforge.py" "$SCRIPT_PATH"
elif command -v curl >/dev/null 2>&1; then
  curl -fsSL "$REPO_RAW_BASE/ctxforge.py" -o "$SCRIPT_PATH"
elif command -v wget >/dev/null 2>&1; then
  wget -qO "$SCRIPT_PATH" "$REPO_RAW_BASE/ctxforge.py"
else
  echo "Error: curl or wget is required." >&2
  exit 1
fi

chmod +x "$SCRIPT_PATH"

cat > "$CMD_PATH" <<LAUNCHER
#!/usr/bin/env bash
exec "$PY_BIN" "\$HOME/.local/bin/ctxforge.py" "\$@"
LAUNCHER
chmod +x "$CMD_PATH"

cat > "$ALIAS_DUMP_PATH" <<LAUNCHER
#!/usr/bin/env bash
exec "$PY_BIN" "\$HOME/.local/bin/ctxforge.py" "\$@"
LAUNCHER
chmod +x "$ALIAS_DUMP_PATH"

case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *)
    echo "Note: $BIN_DIR is not in PATH yet."
    echo "Fish: fish_add_path $BIN_DIR"
    echo "Bash/Zsh: export PATH=\"\$HOME/.local/bin:\$PATH\""
    ;;
esac

echo "Done! Run 'ctxforge' or 'dump' in any folder."
