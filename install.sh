#!/usr/bin/env bash
# Masterz installer for macOS.
#   curl -fsSL https://raw.githubusercontent.com/theodorejordan/Masterz/main/install.sh | bash
# Run it again to update. Read it first: it only installs tools with Homebrew, clones the repo,
# builds the app and adds a `masterz` command. It never touches your music or your Serato folder.
set -euo pipefail

REPO="https://github.com/theodorejordan/Masterz.git"
DIR="${MASTERZ_DIR:-$HOME/Masterz}"
BIN="$HOME/.local/bin"

bold=$'\033[1m'; dim=$'\033[2m'; green=$'\033[32m'; red=$'\033[31m'; reset=$'\033[0m'
step() { printf '%s→%s %s\n' "$bold" "$reset" "$1"; }
ok()   { printf '  %s✓%s %s\n' "$green" "$reset" "$1"; }
fail() { printf '  %s✗ %s%s\n' "$red" "$1" "$reset" >&2; exit 1; }
quiet() { "$@" >/tmp/masterz-install.log 2>&1 || fail "failed: $* (see /tmp/masterz-install.log)"; }

printf '\n%sMasterz%s %sinstaller%s\n\n' "$bold" "$reset" "$dim" "$reset"

[[ "$(uname)" == "Darwin" ]] || fail "Masterz runs on macOS only (Serato + Mac)."

step "Homebrew"
command -v brew >/dev/null || fail "Homebrew is needed first: https://brew.sh"
ok "found"

step "Tools: uv, ffmpeg, mp3gain, node, git"
for tool in uv ffmpeg mp3gain node git; do
  if command -v "$tool" >/dev/null; then ok "$tool"; else quiet brew install "$tool"; ok "$tool (installed)"; fi
done

step "Code in $DIR"
if [[ -d "$DIR/.git" ]]; then
  quiet git -C "$DIR" pull --ff-only; ok "updated"
else
  [[ -e "$DIR" ]] && fail "$DIR exists and isn't a Masterz copy. Set MASTERZ_DIR to another folder."
  quiet git clone --depth 1 "$REPO" "$DIR"; ok "cloned"
fi

step "Python packages"
quiet uv sync --project "$DIR"; ok "done"

step "App (web)"
quiet npm --prefix "$DIR/web" ci
quiet npm --prefix "$DIR/web" run build; ok "built"

step "Command: masterz"
mkdir -p "$BIN"
cat > "$BIN/masterz" <<EOF
#!/usr/bin/env bash
# Made by the Masterz installer. With no argument, opens the app.
[[ \$# -eq 0 ]] && set -- serve
exec uv run --project "$DIR" masterz "\$@"
EOF
chmod +x "$BIN/masterz"
ok "$BIN/masterz"

printf '\n%sDone.%s Start Masterz with: %smasterz%s\n' "$green" "$reset" "$bold" "$reset"
case ":$PATH:" in
  *":$BIN:"*) ;;
  *) printf '%s%s is not in your PATH. Add it once:%s\n  echo '\''export PATH="$HOME/.local/bin:$PATH"'\'' >> ~/.zshrc && source ~/.zshrc\n' "$dim" "$BIN" "$reset" ;;
esac
