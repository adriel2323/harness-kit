# harness-env.sh — Resuelve el entorno del arnés. Para SOURCE-arlo (no ejecutar)
# desde init.sh y los wrappers de tools/. Deja definidas y exportadas:
#
#   HARNESS_KIT_DIR          — dir del arnés (config, tools, docs, estado).
#   HARNESS_PROJECT_ROOT_ABS — raíz del proyecto (donde viven src/ y tests/ y se
#                              ejecutan los comandos de test/build/mutación).
#   + todas las variables de harness.config.sh (exportadas con `set -a`).
#
# En layout plano (arnés en la raíz) KIT_DIR == PROJECT_ROOT. Cuando el arnés
# vive en <proyecto>/harness-kit/, HARNESS_PROJECT_ROOT="..", así que
# PROJECT_ROOT_ABS es la raíz del proyecto y KIT_DIR es la subcarpeta.

# tools/.. = raíz del arnés (KIT_DIR), sin importar quién haga el source.
_kit="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [ ! -f "$_kit/harness.config.sh" ]; then
  echo "[harness] Falta harness.config.sh en $_kit — corre install.sh" >&2
  return 1 2>/dev/null || exit 1
fi

set -a
# shellcheck source=/dev/null
. "$_kit/harness.config.sh"
HARNESS_KIT_DIR="$_kit"
HARNESS_PROJECT_ROOT_ABS="$(cd "$_kit/${HARNESS_PROJECT_ROOT:-.}" 2>/dev/null && pwd || echo "$_kit")"
set +a

# ── Worktrees: la raíz sale del cwd si es OTRO worktree del mismo repo ──────
# harness-kit/ es local-only (gitignored), así que en un worktree no existe y los
# agentes llaman al kit del checkout principal. Sin esto, run-mutation.sh mutaba
# el checkout principal en vez del worktree (hallazgo del 2026-11-12; R1.3).
# Solo cambia si el cwd está en otro worktree del MISMO repo (mismo
# git-common-dir); conserva el desplazamiento de la raíz dentro del repo
# (monorepos con el arnés en un subpaquete).
if command -v git >/dev/null 2>&1; then
  _cwd_top="$(git rev-parse --show-toplevel 2>/dev/null || true)"
  _root_top="$(git -C "$HARNESS_PROJECT_ROOT_ABS" rev-parse --show-toplevel 2>/dev/null || true)"
  if [ -n "$_cwd_top" ] && [ -n "$_root_top" ] && [ "$_cwd_top" != "$_root_top" ]; then
    _c1="$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
    _c2="$(git -C "$HARNESS_PROJECT_ROOT_ABS" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
    if [ -n "$_c1" ] && [ "$_c1" = "$_c2" ]; then
      _prefix="$(git -C "$HARNESS_PROJECT_ROOT_ABS" rev-parse --show-prefix 2>/dev/null || true)"
      HARNESS_PROJECT_ROOT_ABS="$_cwd_top${_prefix:+/${_prefix%/}}"
      export HARNESS_PROJECT_ROOT_ABS HARNESS_WORKTREE="$_cwd_top"
    fi
  fi
  unset _cwd_top _root_top _c1 _c2 _prefix
fi

# ── Turno global para lo pesado (tools/heavy_gate.py; R1.3) ──────────────
# harness_heavy_wrap <clase> <script> [args…]: si todavía no estamos dentro de
# una corrida con turno, se relanza el script a través de heavy.sh y NO vuelve.
# Dentro de una corrida (HARNESS_HEAVY_RUN_ID) no hace nada: reentrada sin turno,
# que evita el deadlock de una mutación esperándose a sí misma. El apagado
# (HARNESS_GUARD=off / HARNESS_HEAVY_GATE=off) lo resuelve y registra heavy_gate.
harness_heavy_wrap() {
  [ -n "${HARNESS_HEAVY_RUN_ID:-}" ] && return 0
  command -v python3 >/dev/null 2>&1 || return 0
  local cls="$1"; shift
  exec bash "$HARNESS_KIT_DIR/tools/heavy.sh" run --class "$cls" -- bash "$@"
}
