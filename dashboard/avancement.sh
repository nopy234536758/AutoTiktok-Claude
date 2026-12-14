#!/usr/bin/env bash
# For agents: avancement.sh avance-debut|avance … (see todo_cli.py help).
# Reads DASH_URL / DASH_TOKEN from the environment, or from a config file
# (default ~/.config/jarvis-dashboard/client.env, override with DASH_CLIENT_ENV), never from the command line.
d="$(dirname "$(readlink -f "$0")")"
cfg="${DASH_CLIENT_ENV:-${XDG_CONFIG_HOME:-$HOME/.config}/jarvis-dashboard/client.env}"
if [ -r "$cfg" ]; then
  # only DASH_URL= and DASH_TOKEN= lines are read; the file is not executed
  while IFS='=' read -r k v; do
    case "$k" in DASH_URL|DASH_TOKEN) [ -z "${!k:-}" ] && export "$k=$v" ;; esac
  done < "$cfg"
fi
[ -n "${DASH_TOKEN:-}" ] || { echo "DASH_TOKEN missing (set it or write it to $cfg)" >&2; exit 1; }
exec 9>"${XDG_RUNTIME_DIR:-/tmp}/jarvis-avancement.lock"; flock 9   # two agents never overwrite each other
exec python3 "$d/todo_cli.py" "$@"
