#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────
#  Jarvis installer (run it once)
#  Usage:  cd AutoTiktok-Claude && ./install.sh
# ─────────────────────────────────────────────────────────────
set -euo pipefail

STUDIO="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
cd "$STUDIO"

green()  { printf '\033[32m%s\033[0m\n' "$*"; }
yellow() { printf '\033[33m%s\033[0m\n' "$*"; }
red()    { printf '\033[31m%s\033[0m\n' "$*"; }

echo "== Installing Jarvis in: $STUDIO"
echo

# ── 1. Required tools ────────────────────────────────────────
find_bin() { command -v "$1" 2>/dev/null || true; }

CLAUDE_BIN="$(find_bin claude)"
for c in "$HOME/.local/bin/claude" "$HOME/.claude/local/claude"; do
  if [[ -z "$CLAUDE_BIN" && -x "$c" ]]; then CLAUDE_BIN="$c"; fi
done
BUN_BIN="$(find_bin bun)"
if [[ -z "$BUN_BIN" && -x "$HOME/.bun/bin/bun" ]]; then BUN_BIN="$HOME/.bun/bin/bun"; fi
TMUX_BIN="$(find_bin tmux)"

missing=()
[[ -n "$CLAUDE_BIN" ]] || missing+=("Claude Code (claude command)")
[[ -n "$BUN_BIN" ]]    || missing+=("Bun")
[[ -n "$TMUX_BIN" ]]   || missing+=("tmux")
command -v flock >/dev/null 2>&1 || missing+=("flock (util-linux package)")
if (( ${#missing[@]} > 0 )); then
  red "Missing: ${missing[*]}"
  echo "Install them (see README.md, \"Prerequisites\" section), then run ./install.sh again"
  exit 1
fi
green "✓ claude, bun, tmux and flock found"

# Claude Code version
version_le() { [[ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | head -n 1)" == "$1" ]]; }  # true if $1 <= $2
version="$("$CLAUDE_BIN" --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -n 1 || true)"
if [[ -z "$version" ]]; then
  yellow "! Could not read the Claude Code version (continuing)"
elif ! version_le 2.1.80 "$version"; then
  red "Claude Code $version is too old for Telegram (2.1.80 minimum). Run: claude update"
  exit 1
elif ! version_le 2.1.288 "$version"; then
  yellow "! Claude Code $version: run \"claude update\" to get all the token-saving settings"
else
  green "✓ Claude Code $version"
fi

# ── 2. Settings (config.env) ─────────────────────────────────
SEARCH_PATH="$PATH"
for d in "$(dirname "$BUN_BIN")" "$(dirname "$CLAUDE_BIN")"; do
  case ":$SEARCH_PATH:" in *":$d:"*) ;; *) SEARCH_PATH="$d:$SEARCH_PATH" ;; esac
done

if [[ -f config.env ]]; then
  yellow "! config.env already exists: keeping it (delete it to recreate it)"
else
  {
    echo "# Jarvis settings. After a change: jarvis restart"
    printf 'CLAUDE_BIN=%q\n' "$CLAUDE_BIN"
    printf 'TMUX_BIN=%q\n' "$TMUX_BIN"
    printf 'JARVIS_PATH=%q\n' "$SEARCH_PATH"
    echo
    echo "# tmux session name"
    echo "JARVIS_SESSION=jarvis"
    echo "# Nap: fresh restart after X minutes idle (saves tokens)"
    echo "NAP_MINUTES=60"
    echo "# Safety net if Jarvis stays \"busy\" without any activity (hours)"
    echo "BUSY_MAX_HOURS=6"
    echo "# 1 = Jarvis also visible in the Claude app (Code tab), 0 = Telegram only"
    echo "REMOTE_CONTROL=1"
    echo "REMOTE_NAME=Jarvis"
    echo "# Names of heavy programs: no nap while one of them runs"
    echo "# (tasks started through bin/heavy are protected anyway)"
    echo "HEAVY_PATTERNS='ffmpeg|ffprobe|rhubarb|whisperx|auto-editor'"
    echo "# Telegram bot token (from @BotFather). Secret: never share it."
    echo "TELEGRAM_BOT_TOKEN="
    echo
    echo "# ── Phones (optional, see README) ──"
    echo "# Folder for secrets (unlock codes…), outside the repo, chmod 700"
    echo "SECRETS_DIR=\$HOME/.local/share/autotiktok-secrets"
    echo "# Android: adb serial number (see \"adb devices\")"
    echo "ANDROID_SERIAL="
    echo "# iPhone: path to pymobiledevice3 and bundle id of the WebDriverAgent runner"
    echo "PMD3=pymobiledevice3"
    echo "WDA_BUNDLE="
  } > config.env
  green "✓ config.env created"
fi
chmod 600 config.env

# Bot token: JARVIS_TELEGRAM_TOKEN variable, or a prompt if someone is at the keyboard
token="${JARVIS_TELEGRAM_TOKEN:-}"
if [[ -z "$token" ]] && ! grep -qE '^TELEGRAM_BOT_TOKEN=.+' config.env && [[ -t 0 ]]; then
  echo
  read -r -s -p "Paste your Telegram bot token (or Enter to do it later): " token || true
  echo
fi
if [[ -n "$token" ]]; then
  { grep -v '^TELEGRAM_BOT_TOKEN=' config.env; printf 'TELEGRAM_BOT_TOKEN=%q\n' "$token"; } > config.env.tmp
  mv -f config.env.tmp config.env && chmod 600 config.env
  green "✓ Telegram token saved in config.env"
fi

# ── 3. Folders and permissions ───────────────────────────────
chmod +x bin/jarvis bin/jarvis-loop bin/jarvis-hook bin/heavy bin/import-sessions
mkdir -p .jarvis trash media brain
mkdir -p "$HOME/.local/share/autotiktok-secrets" && chmod 700 "$HOME/.local/share/autotiktok-secrets"
if ! grep -q "Jarvis installed" brain/log.md 2>/dev/null; then
  echo "- $(date +%F): Jarvis installed." >> brain/log.md
fi
green "✓ Folders ready"

# ── 3b. Official Telegram plugin ─────────────────────────────
plugin_log="$STUDIO/.jarvis/plugin-telegram.log"
if timeout 180 "$CLAUDE_BIN" plugin install telegram@claude-plugins-official --scope user </dev/null >"$plugin_log" 2>&1 \
   || timeout 180 "$CLAUDE_BIN" plugin install telegram --marketplace anthropics/claude-plugins-official --scope user </dev/null >>"$plugin_log" 2>&1; then
  green "✓ Telegram plugin installed"
else
  yellow "! Telegram plugin not installed automatically (details: .jarvis/plugin-telegram.log)."
  echo "    Run \"claude\" and type: /plugin install telegram@claude-plugins-official"
fi

# ── 3c. History (git): every change can be undone ────────────
if command -v git >/dev/null 2>&1; then
  if [[ ! -d .git ]]; then
    [[ -f .gitignore ]] || printf '%s\n' "media/" "trash/" "import/" ".jarvis/" "config.env" "config.env.tmp" \
      "*.mp4" "*.mov" "*.mkv" "*.wav" "*.mp3" > .gitignore
    git init -q
    git config user.name "Jarvis"
    git config user.email "jarvis@localhost"
    git add -A && git commit -qm "Jarvis installation" >/dev/null
    green "✓ git history created (\"undo the last change\" becomes possible)"
  else
    green "✓ git history already in place"
  fi
else
  yellow "! git missing: no change history (sudo apt install git to enable it)"
fi

# ── 4. "jarvis" command ──────────────────────────────────────
mkdir -p "$HOME/.local/bin"
ln -sf "$STUDIO/bin/jarvis" "$HOME/.local/bin/jarvis"
case ":$PATH:" in
  *":$HOME/.local/bin:"*) green "✓ \"jarvis\" command available" ;;
  *)
    yellow "! To type \"jarvis\" from anywhere, add ~/.local/bin to your PATH:"
    echo "    echo 'export PATH=\"\$HOME/.local/bin:\$PATH\"' >> ~/.bashrc && source ~/.bashrc"
    ;;
esac

# ── 5. Autostart + naps (systemd) ────────────────────────────
if command -v systemctl >/dev/null 2>&1 && systemctl --user show-environment >/dev/null 2>&1; then
  units="$HOME/.config/systemd/user"
  mkdir -p "$units"
  for f in systemd/*; do
    content="$(cat "$f")"
    printf '%s\n' "${content//@STUDIO@/$STUDIO}" > "$units/$(basename "$f")"
  done
  if systemctl --user daemon-reload \
     && systemctl --user enable --now jarvis-nap.timer >/dev/null 2>&1 \
     && systemctl --user enable jarvis.service >/dev/null 2>&1; then
    green "✓ Autostart and naps enabled (systemd)"
  else
    yellow "! systemd could not enable everything. Try by hand:"
    echo "    systemctl --user enable --now jarvis-nap.timer && systemctl --user enable jarvis.service"
  fi
else
  yellow "! User systemd unavailable. Add these two lines with \"crontab -e\":"
  echo "    @reboot $STUDIO/bin/jarvis start"
  echo "    */5 * * * * $STUDIO/bin/jarvis nap"
fi

# ── 6. Hide Fable (optional) ─────────────────────────────────
echo
answer="${JARVIS_BLOCK_FABLE:-}"
if [[ -z "$answer" ]]; then
  if [[ -t 0 ]]; then
    read -r -p "Remove Fable from the model picker in ALL your Claude Code installs (recommended)? [Y/n] " answer || true
    answer="${answer:-y}"
  else
    answer="n"
  fi
fi
case "$answer" in
  [nN]*)
    echo "Fable stays available elsewhere (Jarvis itself never uses it)." ;;
  *)
    if command -v python3 >/dev/null 2>&1; then
      python3 - "$HOME/.claude/settings.json" <<'PY'
import json, os, shutil, sys
p = sys.argv[1]
os.makedirs(os.path.dirname(p), exist_ok=True)
data = {}
existed = os.path.exists(p)
if existed:
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        print("! ~/.claude/settings.json is unreadable: leaving it alone.")
        sys.exit(0)
    if not os.path.exists(p + ".before-jarvis"):
        shutil.copy2(p, p + ".before-jarvis")
if not isinstance(data, dict):
    print("! ~/.claude/settings.json has an unexpected format: leaving it alone.")
    sys.exit(0)
data["availableModels"] = ["opus", "sonnet", "haiku"]
with open(p, "w", encoding="utf-8") as f:
    json.dump(data, f, indent=2, ensure_ascii=False)
    f.write("\n")
print("✓ Fable removed from the model picker"
      + (" (previous version: ~/.claude/settings.json.before-jarvis)" if existed else ""))
PY
    else
      yellow "! python3 missing: add \"availableModels\": [\"opus\", \"sonnet\", \"haiku\"] to ~/.claude/settings.json yourself"
    fi
    ;;
esac

# ── 7. Next steps ────────────────────────────────────────────
echo
green "Installation finished! Next steps (detailed in README.md):"
if ! grep -qE '^TELEGRAM_BOT_TOKEN=.+' config.env; then
  echo "  0. Create your bot with @BotFather (/newbot) on Telegram, then run ./install.sh again to paste the token."
fi
cat <<'EOF'
  1. jarvis start   then   jarvis attach   : accept the first-run questions,
     then leave the console with Ctrl+B then D (Jarvis keeps running).
  2. Send a message to your bot on Telegram: it replies with a code.
  3. jarvis pair <code>   : only your account will be able to talk to it.
  4. jarvis import   then   jarvis restart   : it picks up the memory of your sessions.
  5. Open the "brain" folder in Obsidian (Open folder as vault).
EOF
