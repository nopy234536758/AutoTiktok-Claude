#!/usr/bin/env bash
# Watches the dashboard: new to-do lines AND new feedback on delivered videos.
# Usage: todo_monitor.sh <base URL> [state file]
#   e.g.: todo_monitor.sh http://127.0.0.1:8765
# Prints one line per new item, nothing otherwise:
#   NOUVELLE_TODO: <text>
#   NOUVEL_AVIS: <video> :: <text, first 200 characters, on one line>
# One cursor per feed (last event number seen) is kept in a state file:
#   <state> for the to-do, <state>.avis for feedback
#   (default: ~/.cache/jarvis-dashboard/todo_monitor.<host>.cursor[.avis]).
# First run of a feed: starts from the latest existing event (nothing old is printed again).
# Status changes and deletions are never reported (additions only).
# Interval: INTERVALLE variable (default 3 s). Needs: bash, curl, python3.
set -u
BASE="${1:?usage: todo_monitor.sh <base URL> [state file]}"
BASE="${BASE%/}"
HOTE="$(printf '%s' "$BASE" | sed -E 's#^[a-z]+://##; s#[^A-Za-z0-9._-]+#_#g')"
ETAT="${2:-${XDG_CACHE_HOME:-$HOME/.cache}/jarvis-dashboard/todo_monitor.${HOTE}.cursor}"
INTERVALLE="${INTERVALLE:-3}"
mkdir -p "$(dirname "$ETAT")"
trap 'exit 0' TERM INT HUP

# Lit le JSON d'un flux /…/events sur stdin ; écrit les lignes sur stdout et le nouveau curseur sur le descripteur 3.
analyse='
import json, sys
genre = sys.argv[1]
d = json.load(sys.stdin)
un = lambda t: " ".join(str(t or "").split())
for e in d.get("events", []):
    if genre == "avis":
        print("NOUVEL_AVIS: " + un(e.get("video")) + " :: " + un(e.get("texte"))[:200], flush=True)
    else:
        print("NOUVELLE_TODO: " + un(e.get("texte")), flush=True)
with open(3, "w") as f:
    f.write(str(int(d.get("last", 0))))
'

# Interroge un flux une fois. $1 = genre (todo|avis), $2 = chemin d'API, $3 = fichier de curseur.
interroge() {
  local genre="$1" chemin="$2" fcur="$3" cur rep tmpc nouveau
  cur=""
  [ -s "$fcur" ] && cur="$(tr -dc '0-9' < "$fcur")"
  if [ -z "$cur" ]; then
    # premier passage : se caler sur le dernier événement sans rien imprimer
    rep="$(curl -fsS --max-time 10 "$BASE$chemin?since=0" 2>/dev/null)" || return 0
    cur="$(printf '%s' "$rep" | python3 -c 'import json,sys;print(int(json.load(sys.stdin).get("last",0)))' 2>/dev/null)" || return 0
    printf '%s' "$cur" > "$fcur"
    return 0
  fi
  rep="$(curl -fsS --max-time 10 "$BASE$chemin?since=$cur" 2>/dev/null)" || return 0
  tmpc="$(mktemp)"
  if printf '%s' "$rep" | python3 -c "$analyse" "$genre" 3>"$tmpc"; then
    nouveau="$(tr -dc '0-9' < "$tmpc")"
    # si le serveur a été remis à zéro (dernier n° plus petit), on repart de là
    if [ -n "$nouveau" ] && [ "$nouveau" != "$cur" ]; then
      printf '%s' "$nouveau" > "$fcur.tmp" && mv -f "$fcur.tmp" "$fcur"
    fi
  fi
  rm -f "$tmpc"
}

while :; do
  interroge todo /api/todo/events "$ETAT"
  interroge avis /api/reviews/events "$ETAT.avis"
  sleep "$INTERVALLE"
done
