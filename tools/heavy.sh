#!/usr/bin/env bash
# heavy.sh — Entrada de bash a tools/heavy_gate.py (turno global para lo pesado).
# Instalado a nivel usuario como `harness-heavy` (install.sh --machine).
# Uso y por qué: ver la cabecera de heavy_gate.py y docs/recursos-agentes.md.
exec python3 "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/heavy_gate.py" "$@"
