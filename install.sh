#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────
#  Jarvis installer (run it once, you can run it again safely)
#  Usage:  cd AutoTiktok-Claude && ./install.sh
#
#  It checks what is needed, explains what each tool is for, and installs
#  NOTHING without asking you first (y/N). Then it guides you through the
#  Telegram bot, starts Jarvis and pairs your Telegram account.
#  Everything else (accounts, phones, voice, art direction) is configured by
#  talking to Jarvis on Telegram.
# ─────────────────────────────────────────────────────────────
set -euo pipefail

STUDIO="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
cd "$STUDIO"

green()  { printf '\033[32m%s\033[0m\n' "$*"; }
yellow() { printf '\033[33m%s\033[0m\n' "$*"; }
red()    { printf '\033[31m%s\033[0m\n' "$*"; }
bold()   { printf '\033[1m%s\033[0m\n' "$*"; }
INTERACTIVE=0; [[ -t 0 ]] && INTERACTIVE=1

# ask "question" [default y|n] → returns 0 for yes. Without a keyboard: the default.
ask() {
  local q="$1" def="${2:-n}" a="" hint="[y/N]"
  [[ "$def" == y ]] && hint="[Y/n]"
  if (( ! INTERACTIVE )); then [[ "$def" == y ]]; return; fi
  read -r -p "$q $hint " a || true
  a="${a:-$def}"
  [[ "$a" =~ ^[yYoO] ]]
}

# Runs an install command only after showing it and getting a "yes"
offer() {  # offer "what it is for" "command"
  echo "    → $1"
  echo "      Command: $2"
  if ask "      Run it now?" n; then
    if bash -c "$2"; then green "      ✓ done"; else red "      ✗ failed: run it yourself later"; fi
  fi
}

echo
bold "== Installing Jarvis in: $STUDIO"
echo "Nothing is installed without your agreement. Press Enter to answer \"no\"."
echo

# ── 1. Package manager (only used for suggestions) ───────────
PM=""
for c in apt-get dnf pacman zypper brew; do command -v "$c" >/dev/null 2>&1 && { PM="$c"; break; }; done
pkg_cmd() {  # pkg_cmd <debian name> [fedora name] [arch name]
  local deb="$1" fed="${2:-$1}" arch="${3:-${2:-$1}}"
  case "$PM" in
    apt-get) echo "sudo apt-get install -y $deb" ;;
    dnf)     echo "sudo dnf install -y $fed" ;;
    pacman)  echo "sudo pacman -S --needed $arch" ;;
    zypper)  echo "sudo zypper install -y $fed" ;;
    brew)    echo "brew install $arch" ;;
    *)       echo "install \"$deb\" with your package manager" ;;
  esac
}
find_bin() { command -v "$1" 2>/dev/null || true; }
locate_claude() {
  CLAUDE_BIN="$(find_bin claude)"
  for c in "$HOME/.local/bin/claude" "$HOME/.claude/local/claude"; do
    if [[ -z "$CLAUDE_BIN" && -x "$c" ]]; then CLAUDE_BIN="$c"; fi
  done
  BUN_BIN="$(find_bin bun)"
  if [[ -z "$BUN_BIN" && -x "$HOME/.bun/bin/bun" ]]; then BUN_BIN="$HOME/.bun/bin/bun"; fi
  TMUX_BIN="$(find_bin tmux)"
}

# ── 2. Required tools ────────────────────────────────────────
bold "1/6  Required tools"
locate_claude
check_required() {
  missing=0
  if [[ -n "$CLAUDE_BIN" ]]; then green "  ✓ Claude Code"; else
    red "  ✗ Claude Code: the brain of Jarvis (needs a Claude plan)."; missing=1
    offer "Official installer from claude.ai" "curl -fsSL https://claude.ai/install.sh | bash"; fi
  if [[ -n "$BUN_BIN" ]]; then green "  ✓ Bun"; else
    red "  ✗ Bun: runs the official Telegram plugin."; missing=1
    offer "Official installer from bun.sh" "curl -fsSL https://bun.sh/install | bash"; fi
  if [[ -n "$TMUX_BIN" ]]; then green "  ✓ tmux"; else
    red "  ✗ tmux: keeps Jarvis running in the background."; missing=1
    offer "tmux" "$(pkg_cmd tmux)"; fi
  if command -v flock >/dev/null 2>&1; then green "  ✓ flock"; else
    red "  ✗ flock: runs heavy jobs one at a time (bin/heavy)."; missing=1
    offer "util-linux" "$(pkg_cmd util-linux)"; fi
  if command -v python3 >/dev/null 2>&1; then green "  ✓ python3"; else
    red "  ✗ python3: session import, phone and analysis tools."; missing=1
    offer "Python 3" "$(pkg_cmd python3 python3 python)"; fi
}
check_required
if (( missing )); then
  export PATH="$HOME/.local/bin:$HOME/.bun/bin:$PATH"
  locate_claude
  if [[ -z "$CLAUDE_BIN" || -z "$BUN_BIN" || -z "$TMUX_BIN" ]] || ! command -v flock >/dev/null || ! command -v python3 >/dev/null; then
    echo
    red "Some required tools are still missing (see above, or README.md \"Prerequisites\")."
    echo "Install them, open a new terminal, then run ./install.sh again."
    exit 1
  fi
fi

version_le() { [[ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | head -n 1)" == "$1" ]]; }  # true if $1 <= $2
version="$("$CLAUDE_BIN" --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -n 1 || true)"
if [[ -z "$version" ]]; then
  yellow "  ! Could not read the Claude Code version (continuing)"
elif ! version_le 2.1.80 "$version"; then
  red "  Claude Code $version is too old for Telegram (2.1.80 minimum). Run: claude update"
  exit 1
else
  green "  ✓ Claude Code $version"
fi

# ── 3. Recommended and optional tools ────────────────────────
echo
bold "2/6  Recommended and optional tools (answer \"no\" to anything you do not need)"
VENV="$HOME/.local/share/autotiktok-venv"
venv_offer() {  # venv_offer "what" "pip packages"
  offer "$1 (in a private Python venv: $VENV, nothing system-wide)" \
    "python3 -m venv '$VENV' && '$VENV/bin/pip' install -q $2"
}
if command -v git >/dev/null 2>&1; then green "  ✓ git (every change Jarvis makes can be undone)"; else
  yellow "  · git: history of every change, so \"undo the last change\" works. Recommended."
  offer "git" "$(pkg_cmd git)"; fi
if command -v ffmpeg >/dev/null 2>&1; then green "  ✓ ffmpeg (editing, analysis of reference videos)"; else
  yellow "  · ffmpeg: needed for any editing and for \"copy this style\". Recommended."
  offer "ffmpeg" "$(pkg_cmd ffmpeg)"; fi
if command -v yt-dlp >/dev/null 2>&1 || [[ -x "$VENV/bin/yt-dlp" ]]; then green "  ✓ yt-dlp (downloads reference videos from links)"; else
  yellow "  · yt-dlp (optional): lets Jarvis download a creator's videos from links. Without it, you send the files."
  venv_offer "yt-dlp" "yt-dlp"; fi
if python3 -c 'import faster_whisper' 2>/dev/null || { [[ -x "$VENV/bin/python" ]] && "$VENV/bin/python" -c 'import faster_whisper' 2>/dev/null; }; then
  green "  ✓ faster-whisper (voice notes and transcripts)"; else
  yellow "  · faster-whisper (optional, ~1 GB with models): transcribes your Telegram voice notes and reference videos (CPU is fine)."
  venv_offer "faster-whisper" "faster-whisper"; fi
if command -v adb >/dev/null 2>&1; then green "  ✓ adb (Android phone control)"; else
  yellow "  · adb (optional): only if Jarvis should operate an Android phone over USB."
  offer "Android platform tools" "$(pkg_cmd adb android-tools android-tools)"; fi
if command -v pymobiledevice3 >/dev/null 2>&1 || [[ -x "$VENV/bin/pymobiledevice3" ]]; then green "  ✓ pymobiledevice3 (iPhone control)"; else
  yellow "  · pymobiledevice3 (optional): only if Jarvis should operate an iPhone over USB (see README, Phones)."
  venv_offer "pymobiledevice3" "pymobiledevice3"; fi
if [[ -x "$VENV/bin/yt-dlp" ]] && ! command -v yt-dlp >/dev/null 2>&1; then
  mkdir -p "$HOME/.local/bin" && ln -sf "$VENV/bin/yt-dlp" "$HOME/.local/bin/yt-dlp"
fi

# ── 4. Settings (config.env) ─────────────────────────────────
echo
bold "3/6  Settings"
SEARCH_PATH="$PATH"
for d in "$HOME/.local/bin" "$(dirname "$BUN_BIN")" "$(dirname "$CLAUDE_BIN")"; do
  case ":$SEARCH_PATH:" in *":$d:"*) ;; *) SEARCH_PATH="$d:$SEARCH_PATH" ;; esac
done
PMD3_PATH="pymobiledevice3"; [[ -x "$VENV/bin/pymobiledevice3" ]] && PMD3_PATH="$VENV/bin/pymobiledevice3"
WHISPER_PY=""; [[ -x "$VENV/bin/python" ]] && "$VENV/bin/python" -c 'import faster_whisper' 2>/dev/null && WHISPER_PY="$VENV/bin/python"

if [[ -f config.env ]]; then
  yellow "  ! config.env already exists: keeping it (delete it to recreate it)"
else
  {
    echo "# Jarvis settings. After a change: jarvis restart"
    echo "# Jarvis fills the rest of this file with you during the first conversation on Telegram."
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
    echo "HEAVY_PATTERNS='ffmpeg|ffprobe|rhubarb|whisperx|auto-editor|yt-dlp'"
    echo "# Telegram bot token (from @BotFather). Secret: never share it."
    echo "TELEGRAM_BOT_TOKEN="
    echo "# Your Telegram chat id, used by the scheduled-post alert (tools/publish_alert.py)"
    echo "TELEGRAM_CHAT_ID="
    echo
    echo "# ── Filled during the Telegram setup (brain/setup.md) ──"
    echo "# Language Jarvis answers in (e.g. English, French)"
    echo "LANGUAGE="
    echo "# Voice-over: elevenlabs, none, or the name of your own tool"
    echo "TTS_PROVIDER=none"
    echo "# Max TTS credits per day, all videos combined (0 = no cap)"
    echo "TTS_DAILY_CAP=0"
    echo "# Python with faster-whisper (voice notes, transcripts); empty = system python3"
    printf 'WHISPER_PYTHON=%q\n' "$WHISPER_PY"
    echo
    echo "# ── Phones (optional, see README) ──"
    echo "# Folder for secrets (unlock codes…), outside the repo, chmod 700"
    echo "SECRETS_DIR=\$HOME/.local/share/autotiktok-secrets"
    echo "# Android: adb serial number (see \"adb devices\")"
    echo "ANDROID_SERIAL="
    echo "# iPhone: path to pymobiledevice3 and bundle id of the WebDriverAgent runner"
    printf 'PMD3=%q\n' "$PMD3_PATH"
    echo "WDA_BUNDLE="
  } > config.env
  green "  ✓ config.env created"
fi
chmod 600 config.env

chmod +x bin/jarvis bin/jarvis-loop bin/jarvis-hook bin/heavy bin/import-sessions
mkdir -p .jarvis trash media/references brain
mkdir -p "$HOME/.local/share/autotiktok-secrets" && chmod 700 "$HOME/.local/share/autotiktok-secrets"
if ! grep -q "Jarvis installed" brain/log.md 2>/dev/null; then
  echo "- $(date +%F): Jarvis installed." >> brain/log.md
fi
green "  ✓ Folders ready"

if command -v git >/dev/null 2>&1; then
  if [[ ! -d .git ]]; then
    git init -q && git config user.name "Jarvis" && git config user.email "jarvis@localhost"
    git add -A && git commit -qm "Jarvis installation" >/dev/null
    green "  ✓ git history created (\"undo the last change\" becomes possible)"
  else
    green "  ✓ git history already in place"
  fi
fi

mkdir -p "$HOME/.local/bin"
ln -sf "$STUDIO/bin/jarvis" "$HOME/.local/bin/jarvis"
case ":$PATH:" in
  *":$HOME/.local/bin:"*) green "  ✓ \"jarvis\" command available" ;;
  *) yellow "  ! To type \"jarvis\" from anywhere, add ~/.local/bin to your PATH:"
     echo "      echo 'export PATH=\"\$HOME/.local/bin:\$PATH\"' >> ~/.bashrc && source ~/.bashrc" ;;
esac

# ── 5. Telegram: plugin + bot ────────────────────────────────
echo
bold "4/6  Telegram"
if "$CLAUDE_BIN" plugin list 2>/dev/null | grep -qi 'telegram'; then
  green "  ✓ Official Telegram plugin installed"
else
  echo "  The official Telegram plugin (telegram@claude-plugins-official) connects Claude Code to your bot."
  if ask "  Install it now?" n; then
    plugin_log="$STUDIO/.jarvis/plugin-telegram.log"
    if timeout 180 "$CLAUDE_BIN" plugin install telegram@claude-plugins-official --scope user </dev/null >"$plugin_log" 2>&1; then
      green "  ✓ Telegram plugin installed"
    else
      yellow "  ! Failed (details: .jarvis/plugin-telegram.log). In \"claude\", type: /plugin install telegram@claude-plugins-official"
    fi
  else
    echo "  Later, in \"claude\": /plugin install telegram@claude-plugins-official"
  fi
fi

if ! grep -qE '^TELEGRAM_BOT_TOKEN=.+' config.env; then
  token="${JARVIS_TELEGRAM_TOKEN:-}"
  if [[ -z "$token" ]] && (( INTERACTIVE )); then
    cat <<'EOF'

  Create your bot (2 minutes, on your phone):
    1. In Telegram, search for @BotFather (blue check mark) and open it.
    2. Send /newbot
    3. Give it a display name (e.g. "My Jarvis"), then a username ending in "bot"
       (e.g. my_jarvis_studio_bot).
    4. BotFather answers with a token like 123456789:AAH... : copy it.
       It is a password: never share it or post it anywhere.
EOF
    while true; do
      read -r -s -p "  Paste the token here (or Enter to do it later): " token || true
      echo
      [[ -z "$token" ]] && break
      if [[ "$token" =~ ^[0-9]{6,12}:[A-Za-z0-9_-]{30,}$ ]]; then break; fi
      red "  That does not look like a bot token (digits:letters). Try again."
    done
  fi
  if [[ -n "$token" ]]; then
    { grep -v '^TELEGRAM_BOT_TOKEN=' config.env; printf 'TELEGRAM_BOT_TOKEN=%q\n' "$token"; } > config.env.tmp
    mv -f config.env.tmp config.env && chmod 600 config.env
    green "  ✓ Token saved in config.env (chmod 600)"
    if command -v curl >/dev/null 2>&1; then
      me="$(curl -fsS --max-time 10 "https://api.telegram.org/bot${token}/getMe" 2>/dev/null || true)"
      bot="$(printf '%s' "$me" | sed -n 's/.*"username":"\([^"]*\)".*/\1/p')"
      if [[ -n "$bot" ]]; then green "  ✓ Telegram knows your bot: @$bot"
      else yellow "  ! Could not check the token with Telegram (offline or wrong token)"; fi
    fi
  else
    yellow "  ! No token yet: run ./install.sh again when you have it"
    echo "    (or start \"claude\" and type /telegram:configure <token>)"
  fi
else
  green "  ✓ Telegram token already in config.env"
fi

# ── 6. Autostart + naps, model picker ────────────────────────
echo
bold "5/6  Background service"
if command -v systemctl >/dev/null 2>&1 && systemctl --user show-environment >/dev/null 2>&1; then
  if ask "  Start Jarvis automatically when the PC boots, with naps when idle (systemd user units)?" y; then
    units="$HOME/.config/systemd/user"
    mkdir -p "$units"
    for f in systemd/*; do
      content="$(cat "$f")"
      printf '%s\n' "${content//@STUDIO@/$STUDIO}" > "$units/$(basename "$f")"
    done
    if systemctl --user daemon-reload \
       && systemctl --user enable --now jarvis-nap.timer jarvis-alert.timer >/dev/null 2>&1 \
       && systemctl --user enable jarvis.service >/dev/null 2>&1; then
      green "  ✓ Autostart and naps enabled"
    else
      yellow "  ! Try by hand: systemctl --user enable --now jarvis-nap.timer jarvis-alert.timer && systemctl --user enable jarvis.service"
    fi
  fi
else
  yellow "  ! User systemd unavailable. For autostart, add these two lines with \"crontab -e\":"
  echo "      @reboot $STUDIO/bin/jarvis start"
  echo "      */5 * * * * $STUDIO/bin/jarvis nap"
  echo "      */5 * * * * /usr/bin/env python3 $STUDIO/tools/publish_alert.py"
fi

if ask "  Hide Fable from the model picker in ALL your Claude Code installs (Jarvis never uses it)?" n; then
  python3 - "$HOME/.claude/settings.json" <<'PY'
import json, os, shutil, sys
p = sys.argv[1]
os.makedirs(os.path.dirname(p), exist_ok=True)
data, existed = {}, os.path.exists(p)
if existed:
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        print("  ! ~/.claude/settings.json is unreadable: leaving it alone."); sys.exit(0)
    if not os.path.exists(p + ".before-jarvis"):
        shutil.copy2(p, p + ".before-jarvis")
if not isinstance(data, dict):
    print("  ! ~/.claude/settings.json has an unexpected format: leaving it alone."); sys.exit(0)
data["availableModels"] = ["opus", "sonnet", "haiku"]
with open(p, "w", encoding="utf-8") as f:
    json.dump(data, f, indent=2, ensure_ascii=False); f.write("\n")
print("  ✓ Fable hidden" + (" (backup: ~/.claude/settings.json.before-jarvis)" if existed else ""))
PY
fi

# ── 7. Start + pairing ───────────────────────────────────────
echo
bold "6/6  Start Jarvis and pair your Telegram account"
pair_help() {
  cat <<'EOF'
  To finish by hand:
    1. jarvis start   then   jarvis attach   : answer Claude Code's first-run questions
       (log in, trust this folder, auto mode), then press Ctrl+B then D to leave it running.
    2. Send any message to your bot on Telegram: it replies with a pairing code.
    3. jarvis pair <code>   : from then on, only your Telegram account can talk to it.
    4. Talk to Jarvis on Telegram: it asks you a few questions and sets up everything else.
EOF
}
if ! grep -qE '^TELEGRAM_BOT_TOKEN=.+' config.env || (( ! INTERACTIVE )); then
  pair_help; exit 0
fi
if ! ask "  Start Jarvis now?" y; then pair_help; exit 0; fi
"$STUDIO/bin/jarvis" start
cat <<'EOF'

  Jarvis's console opens now. The first time, Claude Code may ask you to log in, to trust this
  folder and to allow auto mode: answer the questions.
  When the console shows Claude waiting for a message, press Ctrl+B then D to come back here.
EOF
read -r -p "  Press Enter to open the console… " _ || true
"$STUDIO/bin/jarvis" attach || true
echo
echo "  Now, on your phone: open your bot in Telegram, press Start (or send \"hi\")."
echo "  It answers with a pairing code."
code=""
while true; do
  read -r -p "  Type the code here (or Enter to skip): " code || true
  [[ -z "$code" ]] && break
  [[ "$code" =~ ^[A-Za-z0-9_-]{4,16}$ ]] && break
  red "  Letters and digits only. Try again."
done
if [[ -n "$code" ]]; then
  "$STUDIO/bin/jarvis" pair "$code"
  echo
  green "All set! Send a message to your bot: Jarvis will guide you through the rest"
  green "(language, accounts, daily goal, phones, voice, art direction), one question at a time."
else
  pair_help
fi
echo "  Open the \"brain\" folder in Obsidian (Open folder as vault) to read Jarvis's notes."
