#!/usr/bin/env python3
"""
orch.py — CLI con la que el orquestador y cada subagente reportan su trabajo.

Todo se escribe en .orchestra/events.jsonl (en vivo) y, cuando corresponde, en
los documentos durables de docs/ (open-decisions.md, ADRs, specs).

Uso rápido (desde la raíz del repo o desde un worktree de agente):

  ORCH="python3 .claude/orchestra/orch.py"

  $ORCH agent  a1-backend --desc "API de reclamos (spec 014)"
  $ORCH status a1-backend "Escribiendo tests del endpoint /reclamos"
  $ORCH task add "Endpoint GET /reclamos" --id T-014-1 --agent a1-backend --spec 014
  $ORCH task start T-014-1 --agent a1-backend
  $ORCH task done  T-014-1 --agent a1-backend --note "12 tests verdes"
  $ORCH task block T-014-2 --agent a1-backend --note "espera OD-005"
  $ORCH decide "Paginación por cursor" --agent a1-backend --chosen cursor \
        --options "offset|cursor" --why "listas que cambian en vivo" --task T-014-1
  $ORCH ask "¿WebSocket o polling?" --agent a2-front --blocks "spec-014,T-014-3" \
        --owner Adriel --assume "polling 5s (reversible)" --options "WebSocket|Polling"
  $ORCH resolve OD-005 --answer "Polling 5 s en v1" --adr ADR-0009
  $ORCH adr new "Polling para el mapa 147"
  $ORCH spec new "Mapa en tiempo real de reclamos 147"
  $ORCH preflight 014          # ¿hay decisiones abiertas que bloquean la spec?
  $ORCH summary                # foto del tablero en texto (para el orquestador)
  $ORCH dash [--tmux]          # abre el tablero interactivo
  $ORCH demo /tmp/demo [--live]  # proyecto de ejemplo para probar el tablero
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from orchestra_core import (  # noqa: E402
    FileLock, append_event, docs_paths, fmt_dur, load_state, orch_dir, parse_adrs,
    parse_open_decisions, parse_specs, short, slugify, find_root,
)

# ------------------------------------------------------------------ plantillas

ADR_TEMPLATE = """# {id}: {title}

- **Estado:** Propuesto
- **Fecha:** {date}
- **Decisores:** {deciders}
- **Relacionado:** {related}

## Contexto
<!-- Qué problema o fuerza obliga a decidir. Hechos, no opiniones. -->

## Opciones consideradas
1. **Opción A** — …
2. **Opción B** — …

## Decisión
Elegimos **…** porque …

## Consecuencias
- ✅ …
- ⚠️ …
- ❓ Preguntas que deja abiertas → OD-…

## Reglas para agentes
<!-- Qué NO debe hacer un agente por culpa de esta decisión. Ej: "No leer de la DB productiva del 147". -->
- …
"""

SPEC_TEMPLATE = """# Spec: {title}

- **Estado:** Borrador
- **ID:** {id}
- **Dueño:** {owner}
- **Relacionado:** ADRs: — · Decisiones abiertas: —

## Objetivo
<!-- Una o dos frases: qué cambia para quién. -->

## Fuera de alcance
- …

## Requisitos
- **R1:** Cuando …, el sistema debe …
- **R2:** Si …, entonces …

## Criterios de aceptación
- [ ] …

## Restricciones
- …

## Diseño (lo mínimo para implementar)
<!-- Componentes, contratos, datos. Linkear ADRs en lugar de repetirlos. -->

## Tareas
<!-- Una línea por tarea. [ ] pendiente · [~] en curso · [!] bloqueada · [x] hecha -->
- [ ] T-{id}-1 · …

## Preguntas abiertas
<!-- No responder acá: registrarlas con `orch ask` para que queden en docs/open-decisions.md -->
"""

OPEN_HEADER = """# Decisiones abiertas

Preguntas que todavía no tienen respuesta. Mientras una OD esté **abierta**, ningún
agente la resuelve por su cuenta: trabaja con el *supuesto* anotado o se frena.

Formato: una sección `## OD-NNN · pregunta` por decisión. Se agregan con
`orch ask` y se cierran con `orch resolve`.
"""


def root() -> Path:
    r = find_root()
    orch_dir(r)
    return r


def _lock(r: Path) -> FileLock:
    return FileLock(orch_dir(r) / "ids.lock")


def _template(path: Path, fallback: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return fallback


# -------------------------------------------------------------------- comandos


def herdr_mirror(text: str, label: str | None = None) -> None:
    """Dentro de un panel de Herdr, muestra la tarea/estado en su barra lateral."""
    if os.environ.get("HERDR_ENV") != "1" or not os.environ.get("HERDR_PANE_ID"):
        return
    exe = os.environ.get("HERDR_BIN_PATH") or shutil.which("herdr")
    if not exe:
        return
    cmd = [exe, "pane", "report-metadata", os.environ["HERDR_PANE_ID"], "--source", "custom:orchestra",
           "--token", f"orch={short(text, 60)}"]
    try:
        subprocess.run(cmd, capture_output=True, timeout=3)
    except Exception:
        pass


def cmd_agent(a):
    append_event(root(), {"ev": "agent", "agent": a.label, "desc": a.desc, "agent_id": a.agent_id})
    print(f"Agente {a.label} registrado.")


def cmd_status(a):
    append_event(root(), {"ev": "status", "agent": a.label, "text": " ".join(a.text), "state": a.state})
    herdr_mirror(" ".join(a.text))
    print("ok")


def cmd_task(a):
    r = root()
    tid = a.id
    if a.action == "add":
        if not tid:
            with _lock(r):
                st = load_state(r)
                prefix = f"T-{a.spec}-" if a.spec else "T-"
                nums = [int(m.group(1)) for t in st.tasks for m in [re.match(re.escape(prefix) + r"(\d+)$", t)] if m]
                tid = f"{prefix}{(max(nums) + 1) if nums else 1}"
                append_event(r, {"ev": "task", "action": "add", "id": tid, "title": " ".join(a.title),
                                 "agent": a.agent, "spec": a.spec, "deps": a.deps.split(",") if a.deps else None})
            print(tid)
            return
        title = " ".join(a.title)
    else:
        tid = tid or (a.title[0] if a.title else None)
        if not tid:
            sys.exit("Falta el ID de la tarea.")
        title = None
    append_event(r, {"ev": "task", "action": a.action, "id": tid, "title": title, "agent": a.agent,
                     "spec": a.spec, "note": a.note, "deps": a.deps.split(",") if a.deps else None})
    if a.action in ("start", "done", "block"):
        herdr_mirror(f"{tid} {dict(start='▶', done='✔', block='⊘')[a.action]}")
    print(tid)


def cmd_decide(a):
    r = root()
    with _lock(r):
        st = load_state(r)
        nums = [int(d.split("-")[1]) for d in st.decisions if re.match(r"D-\d+$", d)]
        did = f"D-{(max(nums) + 1) if nums else 1:03d}"
        append_event(r, {"ev": "decision", "id": did, "title": " ".join(a.title), "agent": a.agent,
                         "chosen": a.chosen, "options": [o.strip() for o in re.split(r"[|;]", a.options)] if a.options else [],
                         "why": a.why, "level": a.level, "task": a.task, "adr": a.adr})
    print(did)
    if a.level == "arquitectura" and not a.adr:
        print("⚠ Decisión de arquitectura: necesita ADR y aprobación humana. "
              "Si todavía no fue aprobada, registrala con `orch ask` en lugar de `decide`.")


def _next_od(r: Path, st) -> str:
    nums = set()
    for q in list(parse_open_decisions(docs_paths(r)["open"])) + list(st.questions):
        m = re.match(r"OD-(\d+)$", q)
        if m:
            nums.add(int(m.group(1)))
    return f"OD-{(max(nums) + 1) if nums else 1:03d}"


def cmd_ask(a):
    r = root()
    path = docs_paths(r)["open"]
    question = " ".join(a.question)
    with _lock(r):
        st = load_state(r)
        qid = _next_od(r, st)
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text(OPEN_HEADER, encoding="utf-8")
        opts = "".join(f"{i}. {o.strip()}\n" for i, o in enumerate(re.split(r"[|;]", a.options), 1)) if a.options else "—\n"
        block = (
            f"\n## {qid} · {question}\n"
            f"- **Estado:** abierta\n"
            f"- **Bloquea:** {a.blocks or '—'}\n"
            f"- **Dueño:** {a.owner or 'a definir'}\n"
            f"- **Fecha límite:** {a.due or '—'}\n"
            f"- **Planteada por:** {a.agent or 'orquestador'} · {date.today().isoformat()}\n"
            f"- **Supuesto mientras tanto:** {a.assume or 'ninguno: se frena lo que bloquea'}\n\n"
            f"**Contexto:** {a.context or '—'}\n\n"
            f"**Opciones:**\n{opts}\n"
            f"**Resolución:** —\n"
        )
        with open(path, "a", encoding="utf-8") as f:
            f.write(block)
        append_event(r, {"ev": "ask", "id": qid, "question": question, "agent": a.agent, "blocks": a.blocks,
                         "owner": a.owner, "assume": a.assume})
    print(qid)


def cmd_resolve(a):
    r = root()
    path = docs_paths(r)["open"]
    qid = a.id.upper()
    answer = " ".join(a.answer)
    with _lock(r):
        if path.exists():
            text = path.read_text(encoding="utf-8")
            m = re.search(rf"^## {re.escape(qid)}\b.*?(?=^## |\Z)", text, re.M | re.S)
            if m:
                sec = m.group(0)
                new = re.sub(r"(- \*\*Estado:\*\*)\s*.*", rf"\1 resuelta ({date.today().isoformat()})", sec, count=1)
                res = answer + (f" → {a.adr}" if a.adr else "")
                if "**Resolución:**" in new:
                    new = re.sub(r"\*\*Resolución:\*\*.*", lambda _m: f"**Resolución:** {res}", new, count=1)
                else:
                    new = new.rstrip() + f"\n\n**Resolución:** {res}\n"
                path.write_text(text.replace(sec, new), encoding="utf-8")
            else:
                print(f"⚠ No encontré {qid} en {path}; lo registro solo en el log.")
        append_event(r, {"ev": "resolve", "id": qid, "answer": answer, "adr": a.adr, "agent": a.agent})
    print(f"{qid} resuelta.")


def cmd_adr(a):
    r = root()
    folder = docs_paths(r)["decisions"]
    folder.mkdir(parents=True, exist_ok=True)
    title = " ".join(a.title)
    with _lock(r):
        nums = [int(p.name[:4]) for p in folder.glob("[0-9][0-9][0-9][0-9]-*.md")]
        n = (max(nums) + 1) if nums else 1
        n = max(n, 1)
        adr_id = f"ADR-{n:04d}"
        path = folder / f"{n:04d}-{slugify(title)}.md"
        tpl = _template(folder / "0000-template.md", ADR_TEMPLATE)
        body = tpl.replace("{id}", adr_id).replace("{title}", title).replace("{date}", date.today().isoformat())
        body = body.replace("{deciders}", a.deciders or "—").replace("{related}", a.related or "—")
        path.write_text(body, encoding="utf-8")
        index = folder / "README.md"
        line = f"| [{adr_id}]({path.name}) | {title} | Propuesto | {date.today().isoformat()} |\n"
        if index.exists():
            with open(index, "a", encoding="utf-8") as f:
                f.write(line)
    append_event(r, {"ev": "note", "agent": a.agent, "text": f"{adr_id} creado: {title}"})
    print(path)


def cmd_spec(a):
    r = root()
    folder = docs_paths(r)["specs"]
    folder.mkdir(parents=True, exist_ok=True)
    title = " ".join(a.title)
    with _lock(r):
        nums = [int(m.group(1)) for p in folder.iterdir() if p.is_dir() for m in [re.match(r"(\d{3})-", p.name)] if m]
        sid = f"{(max(nums) + 1) if nums else 1:03d}"
        d = folder / f"{sid}-{slugify(title)}"
        d.mkdir(parents=True, exist_ok=True)
        tpl = _template(folder / "_template" / "spec.md", SPEC_TEMPLATE)
        body = tpl.replace("{title}", title).replace("{id}", sid).replace("{owner}", a.owner or "—")
        (d / "spec.md").write_text(body, encoding="utf-8")
    append_event(r, {"ev": "note", "agent": a.agent, "text": f"spec {sid} creada: {title}"})
    print(d / "spec.md")


def _open_questions(r: Path, st) -> dict:
    qs = {k: dict(v) for k, v in parse_open_decisions(docs_paths(r)["open"]).items()}
    for k, v in st.questions.items():  # el log puede estar más fresco que el md
        qs.setdefault(k, {}).update({kk: vv for kk, vv in v.items() if vv not in (None, "")})
    return qs


def cmd_preflight(a):
    r = root()
    st = load_state(r)
    target = a.spec.lower().replace("spec-", "")
    blockers = []
    for q in _open_questions(r, st).values():
        if not q.get("abierta"):
            continue
        blocks = (q.get("bloquea") or "").lower()
        if target in blocks or (a.task and a.task.lower() in blocks):
            blockers.append(q)
    if not blockers:
        print(f"✔ spec {a.spec}: sin decisiones abiertas bloqueantes. Se puede implementar.")
        return
    print(f"⊘ spec {a.spec}: {len(blockers)} decisión(es) abierta(s) la bloquean:")
    for q in blockers:
        sup = q.get("supuesto_mientras_tanto") or q.get("supuesto") or ""
        print(f"  {q['id']} · {q.get('titulo', '')}  (dueño: {q.get('dueno') or q.get('dueño') or '—'})")
        if sup and not sup.startswith("ninguno"):
            print(f"      supuesto vigente: {sup}")
    sys.exit(1)


def cmd_summary(a):
    r = root()
    st = load_state(r)
    c = st.counters()
    c["questions_open"] = len([q for q in _open_questions(r, st).values() if q.get("abierta")])
    print(f"# Tablero · {r.name}")
    print(f"agentes activos {c['agents_active']}/{c['agents_total']} · tareas {c['tasks_done']}/{c['tasks_total']} "
          f"hechas, {c['tasks_doing']} en curso, {c['tasks_blocked']} bloqueadas · decisiones {c['decisions']} · "
          f"OD abiertas {c['questions_open']} · compactaciones {c['compactions']}\n")
    import time as _t
    now = _t.time()
    for ag in [st.orch] + st.all_agents():
        if ag is not st.orch and ag["status"] == "terminado" and not a.all:
            continue
        el = fmt_dur((ag["ended"] or now) - ag["started"]) if ag["started"] else "—"
        print(f"## {st.name_of(ag)} [{ag['status']}] {el}")
        if ag.get("description"):
            print(f"   {short(ag['description'], 110)}")
        if ag.get("current"):
            print(f"   ahora: {short(ag['current'], 110)}")
        if ag.get("last_tool"):
            print(f"   última herramienta: {short(ag['last_tool'], 100)}")
        for tid in ag["tasks"]:
            t = st.tasks.get(tid)
            if t:
                print(f"   - {tid} [{t['estado']}] {short(t['titulo'], 90)}")
    qs = [q for q in _open_questions(r, st).values() if q.get("abierta")]
    if qs:
        print("\n## Decisiones abiertas")
        for q in qs:
            print(f"   - {q['id']} {short(q.get('titulo'), 90)} (bloquea: {q.get('bloquea') or '—'})")
    if st.decisions:
        print("\n## Últimas decisiones")
        for d in list(st.decisions.values())[-8:]:
            print(f"   - {d['id']} [{d['nivel']}] {short(d['titulo'], 70)} → {short(d['elegida'], 40)} ({d['agente']})")


def _herdr_json(args: list[str]) -> dict:
    import json as _json

    exe = os.environ.get("HERDR_BIN_PATH") or shutil.which("herdr")
    if not exe:
        sys.exit("No encuentro `herdr` en el PATH. Instalalo: https://herdr.dev/docs/install/")
    out = subprocess.run([exe] + args, capture_output=True, text=True, timeout=15)
    if out.returncode != 0:
        sys.exit(f"herdr {' '.join(args[:2])} falló: {out.stderr.strip() or out.stdout.strip()}")
    return _json.loads(out.stdout) if out.stdout.strip() else {}


def dash_in_herdr(a, py: str, script: Path) -> None:
    """Abre una pestaña 'orchestra' en Herdr: tablero a la izquierda y el puente
    Herdr→Orchestra en un panel angosto abajo. Sobreviven a cerrar la terminal."""
    r = root()
    args = ["tab", "create", "--cwd", str(r), "--label", "orchestra", "--no-focus"]
    if a.workspace or os.environ.get("HERDR_WORKSPACE_ID"):
        args[2:2] = ["--workspace", a.workspace or os.environ["HERDR_WORKSPACE_ID"]]
    tab = _herdr_json(args)["result"]
    dash_pane = tab["root_pane"]["pane_id"]
    split = _herdr_json(["pane", "split", dash_pane, "--direction", "down", "--ratio", "0.85",
                         "--cwd", str(r), "--no-focus"])
    bridge_pane = split["result"]["pane"]["pane_id"]
    _herdr_json(["pane", "run", dash_pane, f'"{py}" "{script}" --root "{r}"'])
    _herdr_json(["pane", "run", bridge_pane, f'"{py}" "{HERE / "herdr_bridge.py"}"'])
    print(f"Pestaña 'orchestra' creada ({tab['tab']['tab_id']}): tablero en {dash_pane}, puente en {bridge_pane}.")


def cmd_bridge(a):
    py = sys.executable or "python3"
    extra = (["--root", str(root())] if a.here else []) + (["--once"] if a.once else [])
    os.execv(py, [py, str(HERE / "herdr_bridge.py")] + extra)


def cmd_dash(a):
    script = HERE / "dashboard.py"
    py = sys.executable or "python3"
    if a.herdr:
        dash_in_herdr(a, py, script)
        return
    if a.tmux:
        if not os.environ.get("TMUX"):
            sys.exit("No estás dentro de tmux. Abrí tmux y volvé a correr: orch dash --tmux")
        r = root()
        cmd = f'"{py}" "{script}" --root "{r}"'
        res = subprocess.run(["tmux", "split-window", "-h", "-l", f"{a.width}%", "-c", str(r), cmd], check=False)
        if res.returncode != 0:  # tmux viejo (< 3.1) no entiende "-l N%"
            subprocess.run(["tmux", "split-window", "-h", "-p", str(a.width), "-c", str(r), cmd], check=False)
        return
    os.execv(py, [py, str(script), "--root", str(root())])


def cmd_demo(a):
    from demo import build_demo, live_demo

    target = Path(a.dir).resolve()
    if target.exists() and any(target.iterdir()) and not a.force:
        sys.exit(f"{target} no está vacío (usá --force).")
    build_demo(target)
    print(f"Proyecto demo creado en {target}")
    print(f"Probalo con:  ORCH_ROOT={target} python3 {HERE / 'dashboard.py'}")
    if a.live:
        print("Generando actividad en vivo (Ctrl+C para cortar)…")
        live_demo(target)


# ------------------------------------------------------------------------ main


def main(argv=None):
    p = argparse.ArgumentParser(prog="orch", description="Reporte de agentes, decisiones y specs (Orchestra)")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("agent", help="registrar un agente con su etiqueta")
    s.add_argument("label")
    s.add_argument("--desc", default="")
    s.add_argument("--agent-id", default=None)
    s.set_defaults(fn=cmd_agent)

    s = sub.add_parser("status", help="qué está haciendo ahora un agente")
    s.add_argument("label")
    s.add_argument("text", nargs="+")
    s.add_argument("--state", choices=["trabajando", "esperando", "bloqueado", "terminado"], default=None)
    s.set_defaults(fn=cmd_status)

    s = sub.add_parser("task", help="crear o mover tareas")
    s.add_argument("action", choices=["add", "start", "done", "block", "todo", "cancel", "update"])
    s.add_argument("title", nargs="*", help="título (add) o ID (resto)")
    s.add_argument("--id")
    s.add_argument("--agent")
    s.add_argument("--spec")
    s.add_argument("--note")
    s.add_argument("--deps", help="IDs separados por coma")
    s.set_defaults(fn=cmd_task)

    s = sub.add_parser("decide", help="registrar una decisión tomada")
    s.add_argument("title", nargs="+")
    s.add_argument("--agent")
    s.add_argument("--chosen", required=True)
    s.add_argument("--options", help='alternativas separadas por "|" o ";"')
    s.add_argument("--why", default="")
    s.add_argument("--level", choices=["menor", "diseño", "arquitectura"], default="menor")
    s.add_argument("--task")
    s.add_argument("--adr")
    s.set_defaults(fn=cmd_decide)

    s = sub.add_parser("ask", help="abrir una decisión abierta (OD)")
    s.add_argument("question", nargs="+")
    s.add_argument("--agent")
    s.add_argument("--blocks", default="")
    s.add_argument("--owner", default="")
    s.add_argument("--due", default="")
    s.add_argument("--assume", default="")
    s.add_argument("--context", default="")
    s.add_argument("--options", default="")
    s.set_defaults(fn=cmd_ask)

    s = sub.add_parser("resolve", help="cerrar una decisión abierta")
    s.add_argument("id")
    s.add_argument("--answer", nargs="+", required=True)
    s.add_argument("--adr")
    s.add_argument("--agent")
    s.set_defaults(fn=cmd_resolve)

    s = sub.add_parser("adr", help="crear un ADR desde la plantilla")
    s.add_argument("action", choices=["new"])
    s.add_argument("title", nargs="+")
    s.add_argument("--deciders", default="")
    s.add_argument("--related", default="")
    s.add_argument("--agent")
    s.set_defaults(fn=cmd_adr)

    s = sub.add_parser("spec", help="crear una spec desde la plantilla")
    s.add_argument("action", choices=["new"])
    s.add_argument("title", nargs="+")
    s.add_argument("--owner", default="")
    s.add_argument("--agent")
    s.set_defaults(fn=cmd_spec)

    s = sub.add_parser("preflight", help="¿alguna OD abierta bloquea esta spec/tarea?")
    s.add_argument("spec")
    s.add_argument("--task")
    s.set_defaults(fn=cmd_preflight)

    s = sub.add_parser("summary", help="foto del tablero en texto")
    s.add_argument("--all", action="store_true", help="incluir agentes terminados")
    s.set_defaults(fn=cmd_summary)

    s = sub.add_parser("dash", help="abrir el tablero interactivo")
    s.add_argument("--tmux", action="store_true", help="abrirlo en un panel nuevo de tmux")
    s.add_argument("--width", type=int, default=50, help="ancho del panel tmux en %%")
    s.add_argument("--herdr", action="store_true", help="abrirlo en una pestaña de Herdr junto al puente")
    s.add_argument("--workspace", help="workspace de Herdr (por defecto el actual)")
    s.set_defaults(fn=cmd_dash)

    s = sub.add_parser("bridge", help="puente Herdr → Orchestra (agentes de cualquier proveedor)")
    s.add_argument("--here", action="store_true", help="mandar todos los agentes de Herdr a este proyecto")
    s.add_argument("--once", action="store_true")
    s.set_defaults(fn=cmd_bridge)

    s = sub.add_parser("demo", help="crear un proyecto de ejemplo para probar el tablero")
    s.add_argument("dir")
    s.add_argument("--live", action="store_true")
    s.add_argument("--force", action="store_true")
    s.set_defaults(fn=cmd_demo)

    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
