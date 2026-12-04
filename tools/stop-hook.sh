#!/usr/bin/env bash
# stop-hook.sh — Lo que corre el hook `Stop` de Claude Code (ver .claude/settings.json).
#
# Corre init.sh (verificación + suite completa) y deja el log COMPLETO en
# progress/.init-last.log del arnés, o sea, uno por worktree/proyecto.
# Hasta 2026-12-04 el log iba a /tmp/harness_init.log, compartido por TODAS las
# sesiones de la máquina: dos sesiones en paralelo se pisaban el log y un agente
# podía leer el FAIL de otro proyecto (hallazgo del 2026-11-12).
#
# Salida pensada para el agente, no para un humano que mira la terminal:
#   - Verde: una sola línea `RESULT=pass`, con la ruta del log.
#   - Rojo: la línea `RESULT=fail`, las líneas [FAIL] de init.sh y las últimas
#     líneas del log, sin códigos de color. No hace falta abrir el log para
#     saber qué falló; está ahí si hace falta el detalle.
#
# El exit code es el de init.sh (como antes: 0 verde, !=0 rojo).
# Plan: docs/plan-recursos-integrado.md (R0.2). Acá se suman la caché por
# huella del árbol (R2.1) y el turno con aviso «NO es verde» (R1.3).
set -u

KIT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="$KIT/progress"
mkdir -p "$LOG_DIR" 2>/dev/null || LOG_DIR="${XDG_RUNTIME_DIR:-/tmp}"
LOG="$LOG_DIR/.init-last.log"
TAIL_N="${HARNESS_STOP_TAIL:-15}"

start=$(date +%s)
"$KIT/init.sh" > "$LOG" 2>&1
rc=$?
dur=$(( $(date +%s) - start ))

if [ "$rc" -eq 0 ]; then
  echo "[harness] RESULT=pass exit=0 class=stop dur=${dur}s log=$LOG"
  exit 0
fi

strip() { sed -e 's/\x1b\[[0-9;]*m//g'; }
echo "[harness] RESULT=fail exit=$rc class=stop dur=${dur}s log=$LOG"
echo "[harness] init.sh FALLÓ — revisá antes de cerrar. Fallas:"
grep -F '[FAIL]' "$LOG" | strip | sed 's/^/  /'
echo "[harness] últimas $TAIL_N líneas:"
tail -n "$TAIL_N" "$LOG" | strip | sed 's/^/  /'
exit "$rc"
