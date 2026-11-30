#!/usr/bin/env python3
"""
install.py — instala el kit Orchestra en un proyecto.

    python3 install.py /ruta/al/proyecto            # settings personales (.claude/settings.local.json)
    python3 install.py /ruta/al/proyecto --shared   # settings del equipo (.claude/settings.json)

Qué hace (idempotente, se puede correr de nuevo para actualizar):
  1. Copia .claude/orchestra/*.py (hooks, CLI, statusline, tablero).
  2. Copia las skills adr, spec y orchestra-protocol a .claude/skills/.
  3. Crea docs/decisions, docs/specs/_template y docs/open-decisions.md si no existen.
  4. Agrega hooks, statusline y permiso para orch.py en el settings elegido (sin borrar lo tuyo).
  5. Agrega .orchestra/ al .gitignore y un bloque corto al CLAUDE.md.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parent
HOOK_EVENTS = ["SessionStart", "SessionEnd", "UserPromptSubmit", "PreToolUse", "PostToolUse",
               "PostToolUseFailure", "SubagentStart", "SubagentStop", "Stop", "PreCompact", "Notification"]
TOOL_EVENTS = {"PreToolUse", "PostToolUse", "PostToolUseFailure"}
SKILLS = ["adr", "spec", "orchestra-protocol"]
CLAUDE_BLOCK = """<!-- orchestra:start -->
## Decisiones, specs y orquestación
- ADRs en `docs/decisions/` (índice: @docs/decisions/README.md). No contradecir un ADR *Aceptado*: si hace falta, abrir una decisión abierta proponiendo reemplazarlo.
- Decisiones abiertas: @docs/open-decisions.md. Si una OD está abierta, no la resuelvas adivinando: usá su supuesto o frená esa parte.
- Specs en `docs/specs/NNN-*/spec.md`. Antes de implementar una: `python3 .claude/orchestra/orch.py preflight <NNN>`.
- Al lanzar subagentes seguí la skill `orchestra-protocol`; para ADRs, la skill `adr`; para specs, la skill `spec`.
- Reportar trabajo con `python3 .claude/orchestra/orch.py` (task/status/decide/ask). Foto del estado: `orch.py summary`.
<!-- orchestra:end -->
"""


AGENTS_BLOCK = """<!-- orchestra:start -->
## Protocolo Orchestra (para Codex, OpenCode, Gemini, Copilot y cualquier agente)

Si en tu encargo dice "Tu etiqueta de agente es X", reportá tu trabajo con
`python3 .claude/orchestra/orch.py <comando> --agent X` (siempre con tu etiqueta):

- Al empezar una tarea: `task start <ID> --agent X`
- Al cambiar de foco: `status X "qué estás haciendo"`
- Decisión con alternativas reales: `decide "título" --agent X --chosen B --options "A;B" --why "…" --level menor|diseño`
- Algo que no te toca decidir (arquitectura, datos, seguridad, contradice un ADR): `ask "¿…?" --agent X --blocks <ID> --assume "supuesto reversible"` y seguí con el supuesto o frená esa parte.
- Bloqueado: `task block <ID> --agent X --note "motivo"` · Terminada y verificada: `task done <ID> --agent X --note "cómo se verificó"`

Reglas: respetá las *Reglas para agentes* de los ADRs en `docs/decisions/`; no edites
`docs/open-decisions.md` ni crees ADRs a mano; no resuelvas preguntas abiertas de otros
agentes; la spec de tu tarea está en `docs/specs/NNN-*/spec.md` (respetá *Fuera de alcance*).
Al terminar devolvé: qué hiciste, archivos tocados, decisiones (IDs) y preguntas (IDs).
<!-- orchestra:end -->
"""
HERDR_ALLOW = ["Bash(herdr agent list:*)", "Bash(herdr agent get:*)", "Bash(herdr agent read:*)",
               "Bash(herdr agent wait:*)", "Bash(herdr pane list:*)", "Bash(herdr pane read:*)",
               "Bash(herdr pane layout:*)"]


def upsert_block(path: Path, block: str) -> None:
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    if "<!-- orchestra:start -->" in text and "<!-- orchestra:end -->" in text:
        start, end = text.index("<!-- orchestra:start -->"), text.index("<!-- orchestra:end -->")
        text = text[:start] + block.strip() + text[end + len("<!-- orchestra:end -->"):]
    else:
        text = (text.rstrip() + "\n\n" if text.strip() else "") + block
    path.write_text(text, encoding="utf-8")


def copy_tree(src: Path, dst: Path, overwrite: bool = True) -> list[str]:
    done = []
    for f in src.rglob("*"):
        if f.is_dir() or "__pycache__" in f.parts:
            continue
        t = dst / f.relative_to(src)
        if t.exists() and not overwrite:
            continue
        t.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, t)
        done.append(str(t))
    return done


def merge_settings(path: Path, py: str, statusline: bool, force_statusline: bool, herdr: bool = False) -> list[str]:
    notes = []
    data = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8") or "{}")
        except json.JSONDecodeError:
            sys.exit(f"{path} no es JSON válido; corregilo antes de instalar.")
        shutil.copy2(path, path.with_suffix(path.suffix + ".bak"))
    base = '${CLAUDE_PROJECT_DIR:-.}/.claude/orchestra'
    hook_cmd = f'{py} "{base}/hook.py"'
    hooks = data.setdefault("hooks", {})
    for ev in HOOK_EVENTS:
        groups = hooks.setdefault(ev, [])
        already = any("orchestra/hook.py" in h.get("command", "") for g in groups for h in g.get("hooks", []))
        if already:
            continue
        group = {"hooks": [{"type": "command", "command": hook_cmd, "timeout": 5}]}
        if ev in TOOL_EVENTS:
            group = {"matcher": "*", **group}
        groups.append(group)
    if statusline:
        current = data.get("statusLine")
        if current and "orchestra/statusline.py" not in json.dumps(current) and not force_statusline:
            notes.append("Ya tenías una statusLine propia: la dejé. Usá --force-statusline para reemplazarla.")
        else:
            data["statusLine"] = {"type": "command", "command": f'{py} "{base}/statusline.py"', "padding": 0}
    allow = data.setdefault("permissions", {}).setdefault("allow", [])
    for rule in [f"Bash({py} .claude/orchestra/orch.py:*)"] + (HERDR_ALLOW if herdr else []):
        if rule not in allow:
            allow.append(rule)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return notes


def main():
    p = argparse.ArgumentParser(description="Instala Orchestra (ADRs, specs, decisiones abiertas y tablero)")
    p.add_argument("project", nargs="?", default=".", help="raíz del proyecto (por defecto: directorio actual)")
    p.add_argument("--shared", action="store_true", help="escribir en .claude/settings.json (compartido) "
                                                         "en lugar de settings.local.json")
    p.add_argument("--python", default="python" if os.name == "nt" else "python3",
                   help="comando de Python a usar en hooks (por defecto python3; python en Windows)")
    p.add_argument("--no-statusline", action="store_true")
    p.add_argument("--force-statusline", action="store_true")
    p.add_argument("--no-claude-md", action="store_true", help="no tocar CLAUDE.md")
    p.add_argument("--no-agents-md", action="store_true", help="no tocar AGENTS.md (protocolo para Codex/OpenCode/etc.)")
    p.add_argument("--herdr", action="store_true", help="permitir sin preguntar los comandos de LECTURA de Herdr "
                                                        "(agent list/get/read/wait, pane list/read/layout)")
    a = p.parse_args()

    root = Path(a.project).resolve()
    if not root.is_dir():
        sys.exit(f"No existe {root}")
    print(f"Instalando Orchestra en {root}\n")

    copy_tree(KIT / ".claude" / "orchestra", root / ".claude" / "orchestra")
    print("✔ .claude/orchestra/ (hook, orch, statusline, dashboard, demo)")
    for s in SKILLS:
        copy_tree(KIT / ".claude" / "skills" / s, root / ".claude" / "skills" / s)
    print("✔ skills: " + ", ".join(SKILLS))
    created = copy_tree(KIT / "docs", root / "docs", overwrite=False)
    print(f"✔ docs/ ({len(created)} plantilla(s) nuevas; no piso lo que ya existe)")

    settings = root / ".claude" / ("settings.json" if a.shared else "settings.local.json")
    notes = merge_settings(settings, a.python, not a.no_statusline, a.force_statusline, a.herdr)
    print(f"✔ hooks + statusline + permiso en {settings.relative_to(root)} (backup .bak si existía)")

    gi = root / ".gitignore"
    lines = gi.read_text(encoding="utf-8").splitlines() if gi.exists() else []
    if ".orchestra/" not in lines:
        with open(gi, "a", encoding="utf-8") as f:
            f.write(("\n" if lines and lines[-1] else "") + "# Orchestra: log en vivo de agentes\n.orchestra/\n")
    print("✔ .orchestra/ en .gitignore")

    if not a.no_claude_md:
        upsert_block(root / "CLAUDE.md", CLAUDE_BLOCK)
        print("✔ bloque Orchestra en CLAUDE.md")
    if not a.no_agents_md:
        upsert_block(root / "AGENTS.md", AGENTS_BLOCK)
        print("✔ protocolo en AGENTS.md (lo leen Codex, OpenCode, Cursor, Copilot y otros)")

    (root / ".orchestra").mkdir(exist_ok=True)
    for n in notes:
        print("⚠ " + n)
    print(f"""
Listo. Próximos pasos:
  1. pip install textual psutil          (solo para el tablero)
  2. Reiniciá Claude Code en el proyecto (los hooks se cargan al iniciar).
  3. En otra terminal o panel:  {a.python} .claude/orchestra/orch.py dash
     (dentro de tmux:           {a.python} .claude/orchestra/orch.py dash --tmux)
  4. Probar sin sesión real:     {a.python} .claude/orchestra/orch.py demo /tmp/orchestra-demo --live
  5. Con Herdr (Codex, OpenCode y otros agentes): dentro de Herdr,
                                 {a.python} .claude/orchestra/orch.py dash --herdr
""")


if __name__ == "__main__":
    main()
