#!/usr/bin/env bash
# Shortcut: todo_cli.sh <command> … (see todo_cli.py help)
exec python3 "$(dirname "$(readlink -f "$0")")/todo_cli.py" "$@"
