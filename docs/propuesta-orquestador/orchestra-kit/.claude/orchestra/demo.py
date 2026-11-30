"""
demo.py — genera un proyecto de ejemplo (eventos, transcripts, docs) para probar
el tablero sin tener una sesión real corriendo.

    python3 .claude/orchestra/orch.py demo /tmp/orchestra-demo --live
    ORCH_ROOT=/tmp/orchestra-demo python3 .claude/orchestra/dashboard.py
"""
from __future__ import annotations

import json
import random
import time
from datetime import datetime, timezone
from pathlib import Path

SID = "5e55i0n0-demo-4c1e-9d7a-0rq0000demo"


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).astimezone().isoformat(timespec="seconds")


class TranscriptWriter:
    def __init__(self, path: Path, base_tokens: int, model: str, sidechain: bool = True):
        self.path, self.base, self.model, self.side = path, base_tokens, model, sidechain
        self.chars = 0
        self.n = 0
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")

    def _w(self, rec):
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def user(self, ts, text):
        self.chars += len(text)
        self._w({"type": "user", "timestamp": iso(ts), "isSidechain": self.side,
                 "message": {"role": "user", "content": text}})

    def tool(self, ts, name, inp, result_chars, text=""):
        self.n += 1
        tid = f"toolu_{self.path.stem[-6:]}_{self.n}"
        content = []
        if text:
            content.append({"type": "text", "text": text})
            self.chars += len(text)
        content.append({"type": "tool_use", "id": tid, "name": name, "input": inp})
        self.chars += len(json.dumps(inp))
        used = self.base + self.chars // 4
        self._w({"type": "assistant", "timestamp": iso(ts), "isSidechain": self.side,
                 "message": {"model": self.model, "role": "assistant", "content": content,
                             "usage": {"input_tokens": 6, "cache_read_input_tokens": used - 2000,
                                       "cache_creation_input_tokens": 1994, "output_tokens": 350}}})
        self.chars += result_chars
        self._w({"type": "user", "timestamp": iso(ts + 2), "isSidechain": self.side,
                 "message": {"role": "user", "content": [
                     {"type": "tool_result", "tool_use_id": tid, "content": "x" * result_chars}]}})
        return tid

    def say(self, ts, text):
        self.chars += len(text)
        used = self.base + self.chars // 4
        self._w({"type": "assistant", "timestamp": iso(ts), "isSidechain": self.side,
                 "message": {"model": self.model, "role": "assistant", "content": [{"type": "text", "text": text}],
                             "usage": {"input_tokens": 4, "cache_read_input_tokens": used, "output_tokens": 220}}})


AGENTS = [
    # label, agent_id, type, description, started(min ago), ended(min ago or None)
    ("a0-explorer", "f3a4b5c6d7", "Explore", "Relevar el código existente del 147 y la réplica de la DB", 44, 36),
    ("a1-backend", "a1b2c3d4e5", "general-purpose", "API de reclamos en tiempo real (spec 014)", 35, None),
    ("a2-frontend", "e5f6a7b8c9", "general-purpose", "Mapa isométrico de reclamos y cuadrillas (spec 014)", 33, None),
    ("a3-tests", "c9d0e1f2a3", "general-purpose", "Tests e2e del flujo reclamo → mapa (spec 014)", 20, None),
    ("a4-infra", "b7c8d9e0f1", "general-purpose", "Pipeline de despliegue en el clúster (spec 015)", 15, None),
]


def build_demo(root: Path) -> None:
    now = time.time()
    root.mkdir(parents=True, exist_ok=True)
    orch = root / ".orchestra"
    orch.mkdir(exist_ok=True)
    tdir = orch / "_demo_transcripts"
    main_t = tdir / f"{SID}.jsonl"
    events = []

    def ev(mins_ago, **kw):
        events.append({"ts": iso(now - mins_ago * 60), **kw})

    def hook(mins_ago, name, **kw):
        ev(mins_ago, ev="hook", name=name, session_id=SID, **kw)

    # ---------------- docs
    d = root / "docs"
    (d / "decisions").mkdir(parents=True, exist_ok=True)
    (d / "specs" / "014-mapa-reclamos-147").mkdir(parents=True, exist_ok=True)
    (d / "specs" / "015-despliegue-cluster").mkdir(parents=True, exist_ok=True)
    adrs = [
        ("0007", "Validación FHIR con validator sidecar", "Aceptado", "2026-07-14"),
        ("0008", "Retención de logs de auditoría: 18 meses", "Aceptado", "2026-09-02"),
        ("0009", "El mapa 147 lee de la réplica, nunca de producción", "Aceptado", "2026-11-11"),
    ]
    idx = ["# Registro de decisiones de arquitectura\n", "| ADR | Título | Estado | Fecha |", "|---|---|---|---|"]
    for n, title, est, fecha in adrs:
        (d / "decisions" / f"{n}-demo.md").write_text(
            f"# ADR-{n}: {title}\n\n- **Estado:** {est}\n- **Fecha:** {fecha}\n\n## Contexto\n…\n", encoding="utf-8")
        idx.append(f"| [ADR-{n}]({n}-demo.md) | {title} | {est} | {fecha} |")
    (d / "decisions" / "README.md").write_text("\n".join(idx) + "\n", encoding="utf-8")
    (d / "specs" / "014-mapa-reclamos-147" / "spec.md").write_text("""# Spec: Mapa en tiempo real de reclamos 147

- **Estado:** En implementación
- **ID:** 014

## Objetivo
Que el coordinador vea reclamos abiertos y cuadrillas activas en un mapa.

## Tareas
- [x] T-014-1 · Endpoint GET /reclamos con paginación
- [~] T-014-2 · Stream de cambios de estado
- [!] T-014-3 · Capa de mapa con actualización en vivo
- [~] T-014-4 · Tests e2e reclamo → mapa
- [ ] T-014-5 · Indicador "sin señal" para cuadrillas
""", encoding="utf-8")
    (d / "specs" / "015-despliegue-cluster" / "spec.md").write_text("""# Spec: Despliegue del mapa en el clúster

- **Estado:** Borrador
- **ID:** 015

## Tareas
- [~] T-015-1 · Manifiestos y Helm chart
- [ ] T-015-2 · Healthchecks y alertas
""", encoding="utf-8")
    (d / "open-decisions.md").write_text("""# Decisiones abiertas

## OD-002 · ¿Cuánto tiempo retenemos los logs de auditoría?
- **Estado:** resuelta (2026-09-02)
- **Bloquea:** —
- **Dueño:** Hacienda

**Resolución:** 18 meses → ADR-0008

## OD-003 · Si cae el validator FHIR: ¿fail-open o fail-closed?
- **Estado:** abierta
- **Bloquea:** ADR-0007
- **Dueño:** Adriel + HSI
- **Fecha límite:** 2026-11-20
- **Planteada por:** orquestador · 2026-11-04
- **Supuesto mientras tanto:** fail-closed (más seguro)

## OD-005 · ¿WebSocket o polling para actualizar el mapa?
- **Estado:** abierta
- **Bloquea:** spec-014, T-014-3
- **Dueño:** Adriel
- **Fecha límite:** 2026-11-15
- **Planteada por:** a2-frontend · 2026-11-11
- **Supuesto mientras tanto:** ninguno: se frena lo que bloquea
""", encoding="utf-8")

    # ---------------- sesión y orquestador
    hook(46, "SessionStart", source="startup", model="claude-opus-5-5", transcript_path=str(main_t), cwd=str(root))
    hook(45.5, "UserPromptSubmit", prompt="Implementá la spec 014 (mapa de reclamos 147) con agentes en paralelo. "
                                          "Antes revisá preflight y los ADRs.")
    ev(45.2, ev="task", action="add", id="T-014-1", title="Endpoint GET /reclamos con paginación", spec="014")
    ev(45.2, ev="task", action="add", id="T-014-2", title="Stream de cambios de estado", spec="014")
    ev(45.1, ev="task", action="add", id="T-014-3", title="Capa de mapa con actualización en vivo", spec="014")
    ev(45.1, ev="task", action="add", id="T-014-4", title="Tests e2e reclamo → mapa", spec="014")
    ev(45.0, ev="task", action="add", id="T-014-5", title='Indicador "sin señal" para cuadrillas', spec="014")
    ev(45.0, ev="task", action="add", id="T-015-1", title="Manifiestos y Helm chart", spec="015")

    mt = TranscriptWriter(main_t, 21000, "claude-opus-5-5", sidechain=False)
    mt.user(now - 45.5 * 60, "Implementá la spec 014 con agentes en paralelo.")
    mt.tool(now - 45.3 * 60, "Read", {"file_path": "docs/specs/014-mapa-reclamos-147/spec.md"}, 9000)
    mt.tool(now - 45.2 * 60, "Bash", {"command": "python3 .claude/orchestra/orch.py preflight 014"}, 400)
    mt.tool(now - 45.0 * 60, "Read", {"file_path": "docs/decisions/0009-demo.md"}, 4000)

    for label, aid, atype, desc, start, end in AGENTS:
        prompt = (f"Tu etiqueta de agente es {label}.\n{desc}.\nSeguí el protocolo de .claude/skills/"
                  f"orchestra-protocol: reportá con orch status/task/decide/ask.")
        hook(start + 0.05, "PreToolUse", tool_name="Task", tool_use_id=f"toolu_task_{aid}",
             tool_input={"subagent_type": atype, "description": desc, "prompt": prompt,
                         "run_in_background": label == "a4-infra"})
        hook(start, "SubagentStart", agent_id=aid, agent_type=atype)
        ev(start - 0.1, ev="agent", agent=label, desc=desc)
        mt.tool(now - start * 60, "Task", {"subagent_type": atype, "description": desc, "prompt": prompt},
                2500 if end else 0)
        at = TranscriptWriter(tdir / SID / "subagents" / f"agent-{aid}.jsonl", 14000, "claude-sonnet-5-5")
        at.user(now - start * 60, prompt)
        rnd = random.Random(aid)
        files = {"a1-backend": ["src/api/reclamos.py", "src/api/stream.py", "tests/api/test_reclamos.py"],
                 "a2-frontend": ["web/src/map/IsoMap.tsx", "web/src/map/layers.ts"],
                 "a3-tests": ["tests/e2e/reclamo_mapa.spec.ts"],
                 "a4-infra": ["deploy/helm/mapa147/values.yaml", "deploy/helm/mapa147/templates/deploy.yaml"],
                 "a0-explorer": ["src/legacy/147/models.py"]}[label]
        t = start - 0.5
        stop_at = end if end else 0.5
        while t > stop_at:
            tool = rnd.choice(["Read", "Read", "Grep", "Edit", "Bash", "Glob", "Write"] if label != "a0-explorer"
                              else ["Read", "Grep", "Glob", "Read"])
            f = rnd.choice(files)
            inp = {"Read": {"file_path": f}, "Edit": {"file_path": f, "old_string": "a", "new_string": "b"},
                   "Write": {"file_path": f, "content": "…"}, "Grep": {"pattern": rnd.choice(["reclamo", "cuadrilla", "estado"])},
                   "Glob": {"pattern": "src/**/*.py"},
                   "Bash": {"command": rnd.choice(["pytest -q tests/api", "npm run build", "ruff check src",
                                                   "kubectl get pods -n mapa147"]),
                            "description": "Correr verificación"}}[tool]
            at.tool(now - t * 60, tool, inp, rnd.randint(800, 9000) if tool in ("Read", "Bash") else rnd.randint(100, 900))
            hook(t, "PreToolUse", agent_id=aid, agent_type=atype, tool_name=tool, tool_use_id=f"tu_{aid}_{t}",
                 tool_input=inp)
            hook(t - 0.02, "PostToolUse", agent_id=aid, agent_type=atype, tool_name=tool, tool_use_id=f"tu_{aid}_{t}")
            t -= rnd.uniform(0.6, 1.8)
        at.say(now - (stop_at + 0.2) * 60, {
            "a0-explorer": "Relevamiento listo: el 147 expone una réplica de lectura en `replica147` con las tablas "
                           "reclamo, cuadrilla y estado_reclamo. No hay eventos de cambio: hay que hacer polling o CDC.",
            "a1-backend": "Endpoint /reclamos listo con paginación por cursor. Ahora armo el stream de cambios.",
            "a2-frontend": "La capa base del mapa renderiza. Frené la actualización en vivo hasta que se resuelva OD-005.",
            "a3-tests": "Escribiendo el escenario: crear reclamo → aparece en el mapa en < 10 s.",
            "a4-infra": "Helm chart en progreso; falta definir recursos y probes.",
        }[label])
        if end:
            hook(end, "SubagentStop", agent_id=aid, agent_type=atype,
                 agent_transcript_path=str(tdir / SID / "subagents" / f"agent-{aid}.jsonl"))

    # reportes de los agentes
    ev(34, ev="task", action="start", id="T-014-1", agent="a1-backend")
    ev(33.5, ev="status", agent="a1-backend", text="Leyendo modelos de la réplica del 147")
    ev(28, ev="decision", id="D-001", title="Paginación del listado de reclamos", agent="a1-backend",
       chosen="cursor", options=["offset", "cursor"], why="la lista cambia en vivo; offset duplica o saltea filas",
       level="diseño", task="T-014-1")
    ev(22, ev="task", action="done", id="T-014-1", agent="a1-backend", note="14 tests verdes")
    ev(21.5, ev="task", action="start", id="T-014-2", agent="a1-backend")
    ev(21, ev="status", agent="a1-backend", text="Implementando stream de cambios de estado (T-014-2)")
    ev(32, ev="task", action="start", id="T-014-3", agent="a2-frontend")
    ev(26, ev="decision", id="D-002", title="Librería de render isométrico", agent="a2-frontend",
       chosen="PixiJS", options=["PixiJS", "Three.js", "Canvas propio"], why="2D isométrico, liviana, WebGL",
       level="diseño", task="T-014-3")
    ev(18, ev="ask", id="OD-005", question="¿WebSocket o polling para actualizar el mapa?", agent="a2-frontend",
       blocks="spec-014, T-014-3", owner="Adriel", assume="")
    ev(17.8, ev="task", action="block", id="T-014-3", agent="a2-frontend", note="espera OD-005")
    ev(17.5, ev="status", agent="a2-frontend", text="Bloqueado por OD-005; avanzo con estilos de la capa base",
       state="trabajando")
    ev(19.5, ev="task", action="start", id="T-014-4", agent="a3-tests")
    ev(12, ev="decision", id="D-003", title="Runner de e2e", agent="a3-tests", chosen="Playwright",
       options=["Playwright", "Cypress"], why="ya está en el repo de Obras Privadas", level="menor", task="T-014-4")
    ev(14.5, ev="task", action="start", id="T-015-1", agent="a4-infra")
    ev(14, ev="status", agent="a4-infra", text="Escribiendo values.yaml del chart mapa147")
    ev(9, ev="decision", id="D-004", title="Exponer el mapa solo en la red interna", agent="orquestador",
       chosen="Ingress interno", options=["Ingress interno", "Ingress público con auth"],
       why="ADR-0009 + datos de cuadrillas", level="arquitectura", adr="ADR-0009")
    hook(6, "Notification", message="Claude necesita tu permiso para usar Bash (kubectl apply)")

    # consolas
    hook(16, "PreToolUse", agent_id="b7c8d9e0f1", tool_name="Bash", tool_use_id="sh_watch",
         tool_input={"command": "kubectl get pods -n mapa147 -w", "description": "Vigilar pods",
                     "run_in_background": True})
    hook(15.9, "PostToolUse", agent_id="b7c8d9e0f1", tool_name="Bash", tool_use_id="sh_watch")
    hook(8, "PreToolUse", agent_id="a1b2c3d4e5", tool_name="Bash", tool_use_id="sh_dev",
         tool_input={"command": "uvicorn src.api.main:app --reload", "description": "API en modo dev",
                     "run_in_background": True})
    hook(7.9, "PostToolUse", agent_id="a1b2c3d4e5", tool_name="Bash", tool_use_id="sh_dev")
    hook(3, "PreCompact", trigger="auto")

    events.sort(key=lambda e: e["ts"])
    with open(orch / "events.jsonl", "w", encoding="utf-8") as f:
        for e in events:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    write_status(root, 47.0, 1.84, 46 * 60)


def write_status(root: Path, ctx_pct: float, cost: float, dur_s: float) -> None:
    now = time.time()
    data = {
        "session_id": SID, "transcript_path": str(root / ".orchestra" / "_demo_transcripts" / f"{SID}.jsonl"),
        "model": {"id": "claude-opus-5-5", "display_name": "Opus 5.5"},
        "workspace": {"current_dir": str(root), "project_dir": str(root)},
        "cost": {"total_cost_usd": cost, "total_duration_ms": dur_s * 1000, "total_api_duration_ms": dur_s * 380,
                 "total_lines_added": 1240, "total_lines_removed": 312},
        "context_window": {"context_window_size": 200000, "used_percentage": ctx_pct,
                           "remaining_percentage": 100 - ctx_pct},
        "rate_limits": {"five_hour": {"used_percentage": 32.0, "resets_at": now + 2 * 3600 + 13 * 60},
                        "seven_day": {"used_percentage": 61.0, "resets_at": now + 3 * 86400}},
        "_saved_at": now,
    }
    (root / ".orchestra" / "status.json").write_text(json.dumps(data), encoding="utf-8")


def live_demo(root: Path, steps: int | None = None) -> None:
    """Agrega actividad cada ~1.5 s para ver el tablero moverse."""
    tdir = root / ".orchestra" / "_demo_transcripts" / SID / "subagents"
    running = [a for a in AGENTS if a[5] is None]
    writers = {}
    for label, aid, atype, *_ in running:
        w = TranscriptWriter.__new__(TranscriptWriter)
        w.path, w.base, w.model, w.n, w.side = tdir / f"agent-{aid}.jsonl", 14000, "claude-sonnet-5-5", 1000, True
        w.chars = (w.path.stat().st_size if w.path.exists() else 0) // 3
        writers[aid] = w
    rnd = random.Random()
    ctx, cost, dur, i = 47.0, 1.84, 46 * 60, 0
    ev_path = root / ".orchestra" / "events.jsonl"

    def emit(**kw):
        with open(ev_path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": iso(time.time()), **kw}, ensure_ascii=False) + "\n")

    try:
        while steps is None or i < steps:
            i += 1
            label, aid, atype, *_ = rnd.choice(running)
            tool = rnd.choice(["Read", "Edit", "Grep", "Bash"])
            inp = {"Read": {"file_path": "src/api/stream.py"}, "Edit": {"file_path": "web/src/map/IsoMap.tsx"},
                   "Grep": {"pattern": "cuadrilla"}, "Bash": {"command": "pytest -q", "description": "Correr tests"}}[tool]
            writers[aid].tool(time.time(), tool, inp, rnd.randint(300, 4000))
            emit(ev="hook", name="PreToolUse", session_id=SID, agent_id=aid, agent_type=atype, tool_name=tool,
                 tool_use_id=f"live{i}", tool_input=inp)
            if i % 7 == 0:
                emit(ev="status", agent=label, text=rnd.choice(["Refactor del handler", "Corriendo tests",
                                                                "Ajustando estilos", "Revisando logs del pod"]))
            if i == 12:
                emit(ev="task", action="done", id="T-014-2", agent="a1-backend", note="stream con SSE")
                emit(ev="task", action="start", id="T-014-5", agent="a1-backend")
            ctx = min(92, ctx + rnd.uniform(0.1, 0.6))
            cost += rnd.uniform(0.005, 0.03)
            dur += 1.5
            write_status(root, ctx, cost, dur)
            time.sleep(1.5)
    except KeyboardInterrupt:
        pass
