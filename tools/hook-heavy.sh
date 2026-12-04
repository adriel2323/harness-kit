#!/usr/bin/env bash
# Wrapper del hook PreToolUse(Bash). Falla abierto si no hay python3.
command -v python3 >/dev/null 2>&1 || exit 0
exec python3 "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/hook_heavy.py"
