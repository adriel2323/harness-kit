#!/usr/bin/env bash
# gremlins-runner.sh — Adaptador entre la convencion del arnes y `gremlins`
# (mutacion nativa de Go). Mismo patron que stryker-runner.sh.
#
# Uso (lo invoca run-mutation.sh con HARNESS_MUTATION_CMD):
#   bash tools/gremlins-runner.sh internal/pipeline/pipeline.go [otro.go ...]
#   bash tools/gremlins-runner.sh                 # sin args: $HARNESS_FEAT_SCOPE, o ./...
#
# FALLA CERRADO (exit != 0) si:
#   - no hay go.mod en la raiz del proyecto;
#   - gremlins no esta instalado;
#   - un argumento no es un .go existente (o es _test.go);
#   - la suite esta roja SIN mutar;
#   - no hubo ni un mutante evaluado (killed+lived+timed out = 0): evidencia incompleta;
#   - el score del arnes queda bajo HARNESS_MUTATION_THRESHOLD.
#
# SCORE DEL ARNES = killed / (killed + lived + timed_out + not_covered) * 100.
#   Es mas duro que la "efficacy" de gremlins (killed / (killed + lived)):
#   un mutante en codigo que ningun test ejecuta es un agujero, no un "no
#   aplica"; un timeout NO se cuenta como muerto (gremlins lo reporta aparte y
#   un timeout por timeout-coefficient corto es un falso verde). "Not viable"
#   (no compila) queda fuera del denominador.
#
# POR QUE SIEMPRE `-i` (modo integracion): gremlins v0.6.0 calcula el paquete
# a testear con el NOMBRE Go del paquete (`package main`) comparado contra el
# sufijo del directorio (`cmd/servidor`); si no coinciden cae al nombre del
# modulo, corre `go test <modulo>` -> "setup failed" (exit 1) y gremlins lo
# cuenta como mutante KILLED. Resultado: 100% falso verde. `-i` corre
# `go test ./...` desde la raiz y evita ese camino. Ver
# progress/prototipo_P-05.md.
#
# POR QUE TECHO DE MEMORIA Y TAGS PESADOS (incidente 2026-12-04)
#   El 2026-12-02 un mutante de escaner.go crecio sin fin hasta 14 GB y el OOM
#   global tumbo la terminal. Dos defensas, ambas aca:
#   1) Todo lo que corre aca (linea base `go test` y gremlins con sus workers)
#      va dentro de guard-mem.sh: un cgroup con MemoryMax. Si un mutante se
#      pasa, el kernel mata ese cgroup (OOMPolicy=continue: gremlins sigue y lo
#      cuenta como muerto), no la maquina.
#   2) La mutacion corre SOLO con tests unitarios. Con tags de integracion cada
#      mutante levanta DB/red/procesos y N workers multiplican eso: se rechaza
#      con exit 64. Se habilita por proyecto con
#      HARNESS_MUTATION_ALLOW_INTEGRATION=1 (y entonces workers=1 y -p=1).
#
# SALIDA PARA MAQUINAS: la ULTIMA linea de stdout es
#   [harness] RESULT=pass|fail|usage exit=N class=mutation score=<pct> killed=K
#             lived=L not_covered=NC timed_out=T scope=unit|integration
#   (campos que no se pudieron leer van "?"). El detalle humano va a stderr.
#
# EXIT CODES: 0 verde; 1 sobrevivientes/no cubiertos bajo el umbral o error de
#   gremlins; 2 suite roja sin mutar; 3 evidencia parcial (0 mutantes
#   evaluados); 64 uso invalido (tags pesados).
#
# CONFIG (harness.config.sh o entorno)
#   HARNESS_MUTATION_THRESHOLD       umbral % (default 100)
#   HARNESS_FEAT_SCOPE               paquete(s) Go (p.ej. ./internal/pipeline) si no hay args
#   HARNESS_GREMLINS_BIN             ruta al binario (default: PATH, $GOBIN, $(go env GOPATH)/bin)
#   HARNESS_GREMLINS_TAGS            build tags (default vacio); tambien `-t/--tags` por argumento
#   HARNESS_EFFECTIVE_WORKERS        workers que decide el gate de recursos (manda sobre el de abajo)
#   HARNESS_GREMLINS_WORKERS         workers (default 2: WSL con poca RAM)
#   HARNESS_GO_TEST_P                `-p` de go test (default 2) para cada mutante
#   HARNESS_GREMLINS_MEMMAX          techo de RAM del arbol de gremlins (default
#                                    HARNESS_MUTATION_MEM_MAX, o 6G); "off" lo desactiva
#   HARNESS_MUTATION_HEAVY_TAGS      tags considerados pesados (default "integracion integration e2e")
#   HARNESS_MUTATION_ALLOW_INTEGRATION=1  permite tags pesados (workers=1, -p=1)
#   HARNESS_GREMLINS_TIMEOUT_COEF    timeout-coefficient (default 30; el default
#                                    de gremlins, 3, da timeouts falsos con cgo)

set -u
# shellcheck source=/dev/null
. "$(dirname "${BASH_SOURCE[0]}")/harness-env.sh" || exit 1
_ORIG_ARGS=("$@")
cd "$HARNESS_PROJECT_ROOT_ABS" || exit 1

# Linea final para maquinas. Un solo punto de salida: todo `exit` pasa por aca.
SCOPE=unit
K=?; L=?; T=?; N=?; SCORE=?
finish() { # finish <rc> [RESULT]
  local rc="$1" res="${2:-}"
  [ -n "$res" ] || { [ "$rc" -eq 0 ] && res=pass || res=fail; }
  echo "[harness] RESULT=$res exit=$rc class=mutation score=$SCORE killed=$K lived=$L not_covered=$N timed_out=$T scope=$SCOPE"
  exit "$rc"
}
fail() { echo "[gremlins-runner] FALLA CERRADO: $*" >&2; finish 1; }

# Tags: HARNESS_GREMLINS_TAGS o `-t/--tags` por argumento (el argumento manda).
TAGS="${HARNESS_GREMLINS_TAGS:-}"
ARGS_IN=()
while [ "$#" -gt 0 ]; do
  case "$1" in
    -t|--tags) TAGS="${2:-}"; shift 2 ;;
    --tags=*)  TAGS="${1#--tags=}"; shift ;;
    *)         ARGS_IN+=("$1"); shift ;;
  esac
done
set -- "${ARGS_IN[@]+"${ARGS_IN[@]}"}"

# Tags pesados: la mutacion es solo con unitarias (ver encabezado).
for tg in $(echo "$TAGS" | tr ',' ' '); do
  for h in ${HARNESS_MUTATION_HEAVY_TAGS:-integracion integration e2e}; do
    [ "$tg" = "$h" ] && SCOPE=integration
  done
done
WORKERS="${HARNESS_EFFECTIVE_WORKERS:-${HARNESS_GREMLINS_WORKERS:-2}}"
GO_P="${HARNESS_GO_TEST_P:-2}"
if [ "$SCOPE" = integration ]; then
  if [ "${HARNESS_MUTATION_ALLOW_INTEGRATION:-0}" != 1 ]; then
    echo "[harness] RESULT=usage exit=64 class=mutation reason=heavy_tags"
    echo "[gremlins-runner] los tags '$TAGS' son de integracion: la mutacion corre solo con tests unitarios" >&2
    echo "[gremlins-runner] (cada mutante levantaria DB/red x workers). Para habilitarlo en este proyecto:" >&2
    echo "[gremlins-runner] HARNESS_MUTATION_ALLOW_INTEGRATION=1 (fuerza workers=1 y -p=1)." >&2
    exit 64
  fi
  WORKERS=1; GO_P=1
fi

# Llamado sin turno (directo, no vía run-mutation.sh): se relanza con turno (R1.3).
# Va DESPUÉS del chequeo de tags: un 64 no tiene que esperar turno.
harness_heavy_wrap mutation "$HARNESS_KIT_DIR/tools/gremlins-runner.sh" ${_ORIG_ARGS[@]+"${_ORIG_ARGS[@]}"}

[ -f go.mod ] || fail "no hay go.mod en $(pwd): sin modulo Go no hay evidencia de mutacion."

GREMLINS="${HARNESS_GREMLINS_BIN:-}"
if [ -z "$GREMLINS" ]; then
  if command -v gremlins >/dev/null 2>&1; then GREMLINS="$(command -v gremlins)"
  else
    for d in "${GOBIN:-}" "$(go env GOBIN 2>/dev/null)" "$(go env GOPATH 2>/dev/null)/bin"; do
      [ -n "$d" ] && [ -x "$d/gremlins" ] && GREMLINS="$d/gremlins" && break
    done
  fi
fi
[ -n "$GREMLINS" ] && [ -x "$GREMLINS" ] || fail "gremlins no esta instalado. Corre: go install github.com/go-gremlins/gremlins/cmd/gremlins@v0.6.0 (exige Go >= 1.25; con Go mas viejo usa GOTOOLCHAIN=go1.25.0)."

THRESHOLD="${HARNESS_MUTATION_THRESHOLD:-100}"

# Objetivo: archivos -> un paquete (su directorio) + exclusion de los demas .go
# de ese directorio Y de sus subdirectorios. Sin args: HARNESS_FEAT_SCOPE o el
# modulo entero (recursivo a proposito).
# gremlins recorre el directorio RECURSIVO y matchea -E contra la ruta relativa
# a ese directorio ("a.go", "pg/b.go"): por eso las exclusiones van ancladas
# con ^ y se arman POR DIRECTORIO (EXCL_BY_DIR), no una lista comun a todos.
TARGET_DIRS=(); KEEP=()
declare -A EXCL_BY_DIR=()
re_quote() { printf '%s' "$1" | sed 's/[.[\*^$()+?{|]/\\&/g'; }
if [ "$#" -gt 0 ]; then
  for f in "$@"; do
    f="${f#./}"
    case "$f" in *.go) ;; *) fail "evidencia incompleta: '$f' no es un archivo .go." ;; esac
    case "$f" in *_test.go) fail "'$f' es un test, no se muta." ;; esac
    [ -f "$f" ] || fail "'$f' no existe (cwd $(pwd))."
    dir="$(dirname "$f")"
    case " ${TARGET_DIRS[*]:-} " in *" ./$dir "*) ;; *) TARGET_DIRS+=("./$dir") ;; esac
    KEEP+=("$f")
  done
  # por directorio: excluir todo .go no test que no se pidio y todo subdirectorio
  # (si un subdirectorio tiene archivos pedidos, es su propio TARGET_DIR).
  for d in "${TARGET_DIRS[@]}"; do
    ex=""
    for g in "$d"/*.go; do
      [ -f "$g" ] || continue
      g="${g#./}"
      case "$g" in *_test.go) continue ;; esac
      keep=0; for k in "${KEEP[@]}"; do [ "$k" = "$g" ] && keep=1; done
      [ "$keep" = 0 ] && ex+="^$(re_quote "$(basename "$g")")\$"$'\n'
    done
    for s in "$d"/*/; do
      [ -d "$s" ] || continue
      ex+="^$(re_quote "$(basename "$s")")/"$'\n'
    done
    EXCL_BY_DIR[$d]="$ex"
  done
elif [ -n "${HARNESS_FEAT_SCOPE:-}" ]; then
  # shellcheck disable=SC2206
  TARGET_DIRS=(${HARNESS_FEAT_SCOPE})
else
  TARGET_DIRS=(.)
fi
# gremlins no entiende patrones "./...": un path de directorio ya se recorre
# recursivo (con "./..." devuelve "No results to report" y 0 mutantes).
for i in "${!TARGET_DIRS[@]}"; do
  case "${TARGET_DIRS[$i]}" in ./...) TARGET_DIRS[$i]=. ;; */...) TARGET_DIRS[$i]="${TARGET_DIRS[$i]%/...}" ;; esac
done

TAGFLAG=(); [ -n "$TAGS" ] && TAGFLAG=(-t "$TAGS")

# 1) Linea base: suite verde sin mutar (si no, todo "muere" y el score miente).
echo "[gremlins-runner] linea base: go test ${TAGS:+-tags $TAGS }./..." >&2
MEMMAX="${HARNESS_GREMLINS_MEMMAX:-${HARNESS_MUTATION_MEM_MAX:-6G}}"
if ! GOFLAGS="${GOFLAGS:+$GOFLAGS }-p=$GO_P" HARNESS_MEM_MAX="$MEMMAX" \
     bash "$HARNESS_KIT_DIR/tools/guard-mem.sh" go test ${TAGS:+-tags "$TAGS"} ./... >/dev/null 2>&1; then
  echo "[gremlins-runner] la suite esta ROJA sin mutar: arregla los tests primero." >&2
  finish 2
fi

# 2) Mutacion, un paquete por corrida (gremlins acepta un solo path).
OUT="$(mktemp)"; trap 'rm -f "$OUT"' EXIT
K=0; L=0; T=0; N=0; V=0
SCORE=?
for d in "${TARGET_DIRS[@]}"; do
  EXCLUDES=()
  while IFS= read -r e; do [ -n "$e" ] && EXCLUDES+=(-E "$e"); done <<<"${EXCL_BY_DIR[$d]:-}"
  echo "[gremlins-runner] gremlins unleash -i $d${EXCLUDES[*]:+ (excluye $(( ${#EXCLUDES[@]} / 2 )) rutas: no recursivo)}" >&2
  # -count=1: sin la caché de go test, la cobertura sale completa y el timeout
  # (COEF × duración de la corrida de cobertura) no se queda en <1 s.
  # Techo de memoria via guard-mem.sh (ver encabezado). Corre como hijo (sin exec)
  # para poder leer el resumen y emitir la linea RESULT.
  GOFLAGS="${GOFLAGS:+$GOFLAGS }-count=1 -p=$GO_P" HARNESS_MEM_MAX="$MEMMAX" \
    bash "$HARNESS_KIT_DIR/tools/guard-mem.sh" "$GREMLINS" unleash -i \
    --workers "$WORKERS" \
    --timeout-coefficient "${HARNESS_GREMLINS_TIMEOUT_COEF:-30}" \
    "${TAGFLAG[@]}" ${EXCLUDES[@]+"${EXCLUDES[@]}"} "$d" >"$OUT" 2>&1
  rc=$?
  cat "$OUT"
  # Los exit codes de gremlins por umbral no se usan (sin thresholds): rc != 0 es error real.
  [ "$rc" -eq 0 ] || { K=?; L=?; T=?; N=?; fail "gremlins salio con $rc en $d."; }
  num() { sed -n "s/.*$1: \([0-9]*\).*/\1/p" "$OUT" | head -1; }
  k=$(num Killed); l=$(num Lived); n=$(num "Not covered"); t=$(num "Timed out"); v=$(num "Not viable")
  grep -q "No results to report" "$OUT" && { K=?; L=?; T=?; N=?; fail "gremlins no genero mutantes en $d (No results to report): evidencia incompleta."; }
  [ -n "$k" ] && [ -n "$l" ] && [ -n "$n" ] && [ -n "$t" ] || { K=?; L=?; T=?; N=?; fail "no pude leer el resumen de gremlins para $d (formato cambio?)."; }
  K=$((K+k)); L=$((L+l)); N=$((N+n)); T=$((T+t)); V=$((V+${v:-0}))
done

TOTAL=$((K+L+T+N))
EVALUADOS=$((K+L+T))
echo "[gremlins-runner] killed=$K lived=$L timed_out=$T not_covered=$N not_viable=$V" >&2
# Score con un decimal, aritmetica entera (sin bc/awk obligatorios). Se informa tambien
# cuando no hubo mutantes evaluados: ahi el score honesto es < 100% (todo no cubierto).
if [ "$TOTAL" -gt 0 ]; then
  SCORE_X10=$((K*1000/TOTAL))
  SCORE="$((SCORE_X10/10)).$((SCORE_X10%10))"
  printf '[gremlins-runner] score del arnes = %d.%d%% (umbral %s%%); efficacy gremlins = %d%%\n' \
    $((SCORE_X10/10)) $((SCORE_X10%10)) "$THRESHOLD" $(( (K+L) > 0 ? K*100/(K+L) : 0 )) >&2
fi
if [ "$EVALUADOS" -eq 0 ]; then
  echo "[gremlins-runner] FALLA CERRADO: evidencia incompleta, 0 mutantes evaluados." >&2
  finish 3
fi
if [ "$SCORE_X10" -ge $((THRESHOLD*10)) ]; then
  echo "[gremlins-runner] OK: gate verde." >&2; finish 0
fi
echo "[gremlins-runner] FAIL: score bajo el umbral (sobrevivientes/no cubiertos arriba)." >&2
finish 1
