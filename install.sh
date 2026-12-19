#!/usr/bin/env bash
set -euo pipefail

REPO_URL="${GEMHIVE_REPO_URL:-https://github.com/sabir-gbs/gemhive.git}"
INSTALL_DIR="${GEMHIVE_HOME:-$HOME/.gemhive}"
BIN_DIR="${HOME}/.local/bin"
SKILLS_DIR="${HOME}/.gemini/config/skills"

if ! command -v git >/dev/null 2>&1; then
  echo "Error: git is required to install GemHive." >&2
  exit 1
fi

if [ -d "$INSTALL_DIR/.git" ]; then
  echo "Updating GemHive in $INSTALL_DIR..."
  git -C "$INSTALL_DIR" pull --ff-only
else
  echo "Cloning GemHive into $INSTALL_DIR..."
  git clone --depth 1 "$REPO_URL" "$INSTALL_DIR"
fi

chmod +x "$INSTALL_DIR/bin/gemhive"
mkdir -p "$BIN_DIR" "$SKILLS_DIR"
ln -sfn "$INSTALL_DIR/bin/gemhive" "$BIN_DIR/gemhive"
ln -sfn "$INSTALL_DIR/.agents/skills/gemini-protocol" "$SKILLS_DIR/gemini-protocol"

echo ""
echo "GemHive installed successfully."
echo "  CLI:   $BIN_DIR/gemhive"
echo "  Skill: $SKILLS_DIR/gemini-protocol"

case ":${PATH}:" in
  *":${BIN_DIR}:"*) ;;
  *)
    echo ""
    echo "Add $BIN_DIR to your PATH:"
    echo "  export PATH=\"\$HOME/.local/bin:\$PATH\""
    ;;
esac

echo ""
echo "Next steps:"
echo "  1. Set Antigravity baseline model: agy --model gemini-4-neon-medium"
echo "  2. Verify setup (zero LLM calls):  gemhive --dry-run"
