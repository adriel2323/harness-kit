#!/usr/bin/env bash
# testdb.sh — Entrada de bash a tools/testdb.py (Postgres de test compartido).
# Instalado a nivel usuario como `harness-testdb` (install.sh --machine).
# Uso y por qué: ver la cabecera de testdb.py y docs/plan-testdb-compartido.md.
exec python3 "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/testdb.py" "$@"
