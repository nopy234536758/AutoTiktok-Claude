#!/usr/bin/env bash
# backup_memory.sh: archives Jarvis's memory for a daily off-site backup.
# Contents: brain/, CLAUDE.md, .claude/ (agents, skills, settings), bin/, tools/ (code) and the
# Claude Code auto memory of this project.
# NEVER: config.env, SECRETS_DIR, media/, trash/, import/.
# Refuses (exit 1) if a sensitive file name or a token-like string is found in the archive.
# Prints: <sha256> <path of the archive>. Upload it wherever you want (Drive connector, rclone…)
# and keep the last ~14.
set -euo pipefail
STUDIO="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
cd "$STUDIO"
D=$(date +%Y-%m-%d)
OUT="${TMPDIR:-/tmp}/jarvis-memory-$D.tar.gz"
# Claude Code stores the auto memory in ~/.claude/projects/<project path with non-alphanumerics as ->/memory
MEM="${MEMORY_DIR:-$HOME/.claude/projects/$(printf '%s' "$STUDIO" | sed 's/[^A-Za-z0-9]/-/g')/memory}"

parts=()
for p in brain CLAUDE.md .claude bin tools; do [[ -e "$p" ]] && parts+=("$p"); done
mem_args=()
if [[ -d "$MEM" ]]; then mem_args=(-C "$(dirname "$MEM")" memory); else echo "note: no auto memory at $MEM" >&2; fi

tar -czf "$OUT" --exclude='__pycache__' --exclude='*.pyc' --exclude='config.env*' \
  --exclude='settings.local.json' --exclude='brain/.obsidian/workspace*' \
  "${parts[@]}" "${mem_args[@]}"

# Guard 1: no sensitive file names
if tar -tzf "$OUT" | grep -qiE 'secrets?/|config\.env|\.env$|\.pem$|\.key$|id_(rsa|ed25519)'; then
  echo "ERROR: sensitive file in the archive, backup refused: $OUT" >&2; rm -f -- "$OUT"; exit 1
fi
# Guard 2: no token-like content (Telegram bot token, common API keys, private keys)
if tar -xzOf "$OUT" | grep -qaE '[0-9]{8,10}:[A-Za-z0-9_-]{35}|sk-[A-Za-z0-9_-]{20,}|sk_[A-Za-z0-9]{24,}|gh[pousr]_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|BEGIN [A-Z ]*PRIVATE KEY'; then
  echo "ERROR: secret-like string found in the archive content, backup refused" >&2; rm -f -- "$OUT"; exit 1
fi
echo "$(sha256sum "$OUT" | cut -d' ' -f1) $OUT"
