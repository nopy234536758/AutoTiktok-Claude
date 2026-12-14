#!/usr/bin/env bash
# Shortcut: revue_cli.sh <command> … (see revue_cli.py help)
exec python3 "$(dirname "$(readlink -f "$0")")/revue_cli.py" "$@"
