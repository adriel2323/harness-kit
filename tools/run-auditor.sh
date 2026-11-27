#!/usr/bin/env bash
# tools/run-auditor.sh — Corre UN auditor de la skill comite-audit vía opencode.
#
# Uso: tools/run-auditor.sh <prompt_file> <modelo provider/model> <variant|""> <out_file>
#
# Lo invoca `tools/audit.py run`. A diferencia de run-opencode.sh, el agente
# `auditor` de opencode NO tiene permiso de edición: devuelve el informe como
# texto final y este wrapper lo escribe en <out_file> (solo el texto del último
# paso con texto, no la narración intermedia ni la salida de las herramientas).
#
# stdout: contrato de 4 campos (status/artifact/risks/next).

set -euo pipefail

PROMPT_FILE="${1:?Uso: run-auditor.sh <prompt_file> <modelo> <variant> <out_file>}"
MODEL="${2:?falta el modelo}"
VARIANT="${3:-}"
OUT="${4:?falta out_file}"
PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

contract() { printf 'status: %s\nartifact: %s\nrisks: %s\nnext: %s\n' "$1" "$2" "$3" "$4"; }

[ -s "$PROMPT_FILE" ] || { contract blocked - "prompt '$PROMPT_FILE' vacío o inexistente" "corré audit.py assign"; exit 1; }

# Mensaje en una línea: opencode >=1.17 interpreta un positional multilínea como ruta.
MESSAGE="$(tr '\n\t' '  ' <"$PROMPT_FILE" | tr -s ' ')"
# --auto aprueba lo que NO está denegado (lecturas fuera del cwd, p. ej. ../.claude/skills
# o los documentos del manifiesto); edit/bash/webfetch siguen denegados en el agente.
CMD=(opencode run --agent auditor --model "$MODEL" --auto --format json)
[ -n "$VARIANT" ] && CMD+=(--variant "$VARIANT")

EVENTS="$(mktemp)"; ERRS="$(mktemp)"
trap 'rm -f "$EVENTS" "$ERRS"' EXIT

cd "$PROJECT_ROOT"
echo "[run-auditor] $MODEL${VARIANT:+ ($VARIANT)} → $OUT" >&2
if ! timeout "${HARNESS_AUDIT_TIMEOUT:-1800}" "${CMD[@]}" "$MESSAGE" >"$EVENTS" 2>"$ERRS"; then
  contract blocked - "opencode falló con $MODEL: $(head -c 300 "$ERRS" | tr '\n' ' ')" \
    "reintentá o degradá el panel (PANEL MONOPROVEEDOR si no queda otro proveedor)"
  exit 1
fi

# Eventos NDJSON: step_start abre un paso; los eventos "text" traen part.text.
# Un evento "error" (p. ej. error del servidor del proveedor) sale con exit 0.
rc=0
python3 - "$EVENTS" "$OUT" <<'PY' || rc=$?
import json, sys
steps, error = [], None
for line in open(sys.argv[1]):
    line = line.strip()
    if not line:
        continue
    try:
        ev = json.loads(line)
    except ValueError:
        continue
    if ev.get("type") == "step_start":
        steps.append([])
    elif ev.get("type") == "text":
        if not steps:
            steps.append([])
        steps[-1].append(ev.get("part", {}).get("text", ""))
    elif ev.get("type") == "error":
        error = json.dumps(ev.get("error"))[:300]
texts = ["".join(s).strip() for s in steps if "".join(s).strip()]
if error and not texts:
    sys.stderr.write(f"ERROR {error}\n")
    sys.exit(3)
if not texts:
    sys.exit(4)
open(sys.argv[2], "w").write(texts[-1] + "\n")
PY
if [ "$rc" -ne 0 ]; then
  contract blocked - "sin informe de $MODEL (código $rc)" "revisá el proveedor o reintentá"
  exit 1
fi

if grep -q '```yaml \(hallazgo\|verificacion\)' "$OUT"; then
  contract done "$OUT" - "audit.py verify"
else
  contract partial "$OUT" "el informe no trae bloques yaml hallazgo/verificacion" "revisalo o reintentá"
fi
