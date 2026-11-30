"""
orchestra_core — núcleo compartido del kit Orchestra.

Lo usan hook.py, orch.py, statusline.py y dashboard.py. Solo depende de la
biblioteca estándar de Python (3.9+).

Modelo de datos (todo vive en <raíz del proyecto>/.orchestra/, ignorado por git):
  events.jsonl   registro append-only: eventos de hooks de Claude Code + eventos
                 que reportan los agentes con orch.py (tareas, decisiones, preguntas)
  status.json    última foto que Claude Code le pasa a la statusline
                 (contexto, costo, límites de uso)

Los documentos durables viven en docs/ y sí se versionan:
  docs/decisions/NNNN-*.md   ADRs
  docs/open-decisions.md     decisiones abiertas (OD-NNN)
  docs/specs/NNN-*/spec.md   specs
"""
from __future__ import annotations

import glob
import json
import os
import re
import subprocess
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

ORCH_DIRNAME = ".orchestra"
ORCHESTRATOR_LABELS = {"orquestador", "orchestrator", "orq", "main"}
DEFAULT_WINDOW = 200_000

# ----------------------------------------------------------------- utilidades


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def parse_ts(value) -> float | None:
    """ISO-8601 o epoch (s/ms) -> epoch en segundos."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return value / 1000 if value > 1e12 else float(value)
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def fmt_dur(seconds: float | None) -> str:
    if seconds is None or seconds < 0:
        return "—"
    s = int(seconds)
    if s < 60:
        return f"{s}s"
    m, s = divmod(s, 60)
    if m < 60:
        return f"{m}m{s:02d}s"
    h, m = divmod(m, 60)
    if h < 24:
        return f"{h}h{m:02d}m"
    d, h = divmod(h, 24)
    return f"{d}d{h}h"


def fmt_tokens(n: float | None) -> str:
    if n is None:
        return "—"
    n = float(n)
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1000:
        return f"{n / 1000:.0f}k" if n >= 10_000 else f"{n / 1000:.1f}k"
    return str(int(n))


def short(text, limit: int = 80) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def slugify(text: str, limit: int = 48) -> str:
    import unicodedata

    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    t = re.sub(r"[^a-zA-Z0-9]+", "-", t).strip("-").lower()
    return t[:limit].strip("-") or "sin-titulo"


# ---------------------------------------------------------------------- rutas


def find_root(start=None) -> Path:
    """Raíz del proyecto principal, también desde un git worktree de un agente.

    Orden: $ORCH_ROOT → primer ancestro con .orchestra/ → repo principal según
    git (sirve para worktrees) → $CLAUDE_PROJECT_DIR → directorio actual.
    """
    env = os.environ.get("ORCH_ROOT")
    if env:
        return Path(env).resolve()
    start = Path(start or os.getcwd()).resolve()
    for p in (start, *start.parents):
        if (p / ORCH_DIRNAME).is_dir():
            return p
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=start, capture_output=True, text=True, timeout=3,
        )
        if out.returncode == 0:
            gd = Path(out.stdout.strip())
            if gd.name == ".git":
                return gd.parent
    except Exception:
        pass
    pd = os.environ.get("CLAUDE_PROJECT_DIR")
    if pd:
        return Path(pd).resolve()
    return start


def orch_dir(root: Path) -> Path:
    d = Path(root) / ORCH_DIRNAME
    d.mkdir(parents=True, exist_ok=True)
    return d


def events_path(root: Path) -> Path:
    return orch_dir(root) / "events.jsonl"


def status_path(root: Path) -> Path:
    return orch_dir(root) / "status.json"


def docs_paths(root: Path) -> dict:
    root = Path(root)
    return {
        "decisions": root / "docs" / "decisions",
        "open": root / "docs" / "open-decisions.md",
        "specs": root / "docs" / "specs",
    }


def append_event(root: Path, event: dict) -> dict:
    event = {"ts": now_iso(), **event}
    # Dentro de un panel de Herdr, cada reporte lleva el panel: así el tablero une
    # la etiqueta del agente (orch --agent X) con el agente que ve Herdr.
    if os.environ.get("HERDR_ENV") == "1" and os.environ.get("HERDR_PANE_ID") and event.get("ev") != "hook":
        event.setdefault("pane", os.environ["HERDR_PANE_ID"])
    line = json.dumps(event, ensure_ascii=False, default=str) + "\n"
    with open(events_path(root), "a", encoding="utf-8") as f:
        f.write(line)
    return event


def write_json_atomic(path: Path, data) -> None:
    tmp = Path(str(path) + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, default=str), encoding="utf-8")
    os.replace(tmp, path)


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return default


class FileLock:
    """Lock multiplataforma (archivo con O_EXCL). Para asignar IDs sin choques
    cuando varios agentes en paralelo crean decisiones o preguntas a la vez."""

    def __init__(self, path: Path, timeout: float = 8.0, stale: float = 30.0):
        self.path, self.timeout, self.stale, self.fd = Path(path), timeout, stale, None

    def __enter__(self):
        deadline = time.time() + self.timeout
        while True:
            try:
                self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                return self
            except FileExistsError:
                try:
                    if time.time() - self.path.stat().st_mtime > self.stale:
                        self.path.unlink()
                        continue
                except FileNotFoundError:
                    continue
                if time.time() > deadline:
                    raise TimeoutError(f"No pude tomar el lock {self.path}")
                time.sleep(0.05)

    def __exit__(self, *exc):
        if self.fd is not None:
            os.close(self.fd)
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass


# --------------------------------------------------------- lectura de jsonl


class JsonlTail:
    """Lee un .jsonl de forma incremental (solo lo nuevo en cada llamada)."""

    def __init__(self, path):
        self.path = Path(path)
        self.pos = 0
        self.buf = b""

    def read_new(self) -> list:
        try:
            size = self.path.stat().st_size
        except (FileNotFoundError, OSError):
            return []
        if size < self.pos:  # archivo truncado o rotado
            self.pos, self.buf = 0, b""
        if size == self.pos:
            return []
        with open(self.path, "rb") as f:
            f.seek(self.pos)
            data = f.read()
            self.pos = f.tell()
        data = self.buf + data
        lines = data.split(b"\n")
        self.buf = lines.pop()
        out = []
        for ln in lines:
            ln = ln.strip()
            if not ln:
                continue
            try:
                out.append(json.loads(ln.decode("utf-8", errors="replace")))
            except json.JSONDecodeError:
                pass
        return out


# ------------------------------------------------ transcripts de Claude Code

EDIT_TOOLS = {"Edit", "MultiEdit", "Write", "NotebookEdit"}


def tool_category(name: str) -> str:
    if name in ("Read", "NotebookRead"):
        return "Lecturas de archivos"
    if name in ("Grep", "Glob", "LS"):
        return "Búsquedas (Grep/Glob)"
    if name in ("Bash", "BashOutput", "KillShell", "KillBash", "Monitor"):
        return "Salida de consola (Bash)"
    if name in EDIT_TOOLS:
        return "Ediciones (Edit/Write)"
    if name in ("WebFetch", "WebSearch"):
        return "Web"
    if name in ("Task", "Agent"):
        return "Resultados de subagentes"
    if name.startswith("mcp__"):
        return "MCP / conectores"
    if name == "Skill":
        return "Skills cargadas"
    return "Otras herramientas"


def summarize_tool_input(name: str, inp: dict) -> str:
    inp = inp or {}
    if name == "Bash":
        return short(inp.get("description") or inp.get("command"), 90)
    if name in ("Read", "Edit", "MultiEdit", "Write", "NotebookEdit"):
        p = inp.get("file_path") or inp.get("notebook_path") or ""
        return short(p, 90)
    if name in ("Grep", "Glob"):
        return short(f'{inp.get("pattern", "")}  {inp.get("path", "") or ""}', 90)
    if name in ("Task", "Agent"):
        return short(f'[{inp.get("subagent_type", "general")}] {inp.get("description", "")}', 90)
    if name == "WebFetch":
        return short(inp.get("url"), 90)
    if name == "WebSearch":
        return short(inp.get("query"), 90)
    if name == "Skill":
        return short(inp.get("skill") or inp.get("command"), 90)
    for v in inp.values():
        if isinstance(v, str) and v:
            return short(v, 90)
    return ""


def _content_len(content) -> int:
    if content is None:
        return 0
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        n = 0
        for b in content:
            if isinstance(b, dict):
                if b.get("type") == "text":
                    n += len(b.get("text", ""))
                elif b.get("type") == "image":
                    n += 6000  # ~1.5k tokens por imagen
                else:
                    n += len(json.dumps(b, default=str))
            else:
                n += len(str(b))
        return n
    return len(json.dumps(content, default=str))


class TranscriptStats:
    """Estadísticas incrementales de un transcript .jsonl de Claude Code:
    tokens en contexto, desglose estimado de en qué está ocupado, herramientas
    recientes, archivos tocados y último mensaje."""

    def __init__(self, path, skip_sidechain: bool = False):
        self.path = str(path)
        self.tail = JsonlTail(path)
        self.skip_sidechain = skip_sidechain
        self.cats: dict[str, int] = {}
        self.base_tokens: int | None = None
        self.used_tokens = 0
        self.output_total = 0
        self.model = None
        self.tool_names: dict[str, str] = {}
        self.tools: deque = deque(maxlen=60)
        self.tool_count = 0
        self.files: dict[str, int] = {}
        self.last_text = ""
        self.compactions = 0
        self.first_ts = None
        self.last_ts = None
        self.turns = 0

    def update(self) -> "TranscriptStats":
        for rec in self.tail.read_new():
            try:
                self._ingest(rec)
            except Exception:
                pass
        return self

    def _add(self, cat: str, n: int) -> None:
        self.cats[cat] = self.cats.get(cat, 0) + n

    def _ingest(self, rec: dict) -> None:
        if self.skip_sidechain and rec.get("isSidechain"):
            return
        t = rec.get("type")
        ts = rec.get("timestamp")
        if ts:
            self.first_ts = self.first_ts or ts
            self.last_ts = ts
        if t == "system" and rec.get("subtype") == "compact_boundary":
            self.cats, self.base_tokens = {}, None
            self.compactions += 1
            return
        msg = rec.get("message") or {}
        content = msg.get("content")
        if t == "assistant":
            self.turns += 1
            self.model = msg.get("model") or self.model
            u = msg.get("usage") or {}
            if u:
                inp = (u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0) + (
                    u.get("cache_read_input_tokens") or 0)
                if self.base_tokens is None and inp:
                    seen = sum(self.cats.values()) / 4
                    self.base_tokens = max(0, int(inp - seen))
                if inp:
                    self.used_tokens = inp + (u.get("output_tokens") or 0)
                self.output_total += u.get("output_tokens") or 0
            if isinstance(content, list):
                for b in content:
                    bt = b.get("type")
                    if bt == "text":
                        txt = b.get("text", "")
                        self._add("Respuestas del modelo", len(txt))
                        if txt.strip():
                            self.last_text = txt
                    elif bt == "thinking":
                        self._add("Razonamiento (thinking)", len(b.get("thinking", "")))
                    elif bt == "tool_use":
                        name = b.get("name", "?")
                        inp = b.get("input") or {}
                        self.tool_names[b.get("id")] = name
                        self.tool_count += 1
                        self.tools.append((ts, name, summarize_tool_input(name, inp)))
                        if name in EDIT_TOOLS:
                            fp = inp.get("file_path") or inp.get("notebook_path")
                            if fp:
                                self.files[fp] = self.files.get(fp, 0) + 1
                        self._add("Llamadas a herramientas", len(json.dumps(inp, default=str)))
        elif t == "user":
            label = "Resumen de compactación" if rec.get("isCompactSummary") else "Prompts y mensajes"
            if isinstance(content, str):
                self._add(label, len(content))
            elif isinstance(content, list):
                for b in content:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_result":
                        name = self.tool_names.get(b.get("tool_use_id"), "?")
                        self._add(tool_category(name), _content_len(b.get("content")))
                    else:
                        self._add(label, _content_len([b]))

    def breakdown(self) -> list[tuple[str, int]]:
        """[(categoría, tokens estimados)], escalado para que sume lo usado."""
        base = self.base_tokens or 0
        est = sum(self.cats.values()) / 4
        remaining = max(0, self.used_tokens - base)
        scale = (remaining / est) if est else 0
        items = [("Base: system prompt + tools + CLAUDE.md + memoria", base)] if base else []
        for cat, chars in sorted(self.cats.items(), key=lambda kv: -kv[1]):
            tok = int(chars / 4 * scale)
            if tok > 0:
                items.append((cat, tok))
        return items


def subagent_transcript(main_transcript: str | None, session_id: str | None, agent_id: str) -> str | None:
    """Ubica el transcript de un subagente a partir del transcript principal."""
    if not main_transcript or not agent_id:
        return None
    base = Path(main_transcript).parent
    sid = session_id or Path(main_transcript).stem
    cand = base / sid / "subagents" / f"agent-{agent_id}.jsonl"
    if cand.exists():
        return str(cand)
    hits = glob.glob(str(base / "**" / f"agent-{agent_id}.jsonl"), recursive=True)
    return hits[0] if hits else None


# ---------------------------------------------------------- documentos (docs/)

OD_HEAD = re.compile(r"^##\s+(OD-\d+)\s*[·:\-–]\s*(.+?)\s*$")
FIELD = re.compile(r"^\s*-\s*\*\*(.+?):\*\*\s*(.*)$")
TASK_LINE = re.compile(r"^\s*-\s*\[( |x|X|~|!)\]\s*(?:\*\*)?(T-[\w\-.]+)?(?:\*\*)?\s*[·:\-–]?\s*(.+)$")


def parse_open_decisions(path: Path) -> dict:
    """docs/open-decisions.md -> {OD-001: {titulo, estado, bloquea, ...}}"""
    out: dict = {}
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return out
    cur = None
    for line in text.splitlines():
        m = OD_HEAD.match(line)
        if m:
            cur = {"id": m.group(1), "titulo": m.group(2), "estado": "abierta", "fuente": "md"}
            out[m.group(1)] = cur
            continue
        if line.startswith("## "):
            cur = None
            continue
        if cur is not None:
            f = FIELD.match(line)
            if f:
                key = slugify(f.group(1)).replace("-", "_")
                cur[key] = f.group(2).strip()
    for od in out.values():
        od["abierta"] = od.get("estado", "").lower().startswith(("abiert", "open", "pendiente"))
    return out


def parse_adrs(folder: Path) -> list[dict]:
    out = []
    for p in sorted(Path(folder).glob("[0-9][0-9][0-9][0-9]-*.md")):
        if p.name.startswith("0000-template"):
            continue
        title, estado, fecha = p.stem, "?", ""
        try:
            for line in p.read_text(encoding="utf-8").splitlines()[:30]:
                line = re.sub(r"<!--.*?-->", "", line)
                if line.startswith("# ") and title == p.stem:
                    title = re.sub(r"^ADR-\d+\s*[:·\-–]\s*", "", line[2:].strip())
                m = re.search(r"Estado:\**\s*(.+)$", line)
                if m and estado == "?":
                    estado = m.group(1).strip().strip("*").strip()
                m = re.search(r"Fecha:\**\s*(.+)$", line)
                if m and not fecha:
                    fecha = m.group(1).strip()
        except Exception:
            pass
        out.append({"id": "ADR-" + p.name[:4], "titulo": title, "estado": estado, "fecha": fecha, "path": str(p)})
    return out


def parse_specs(folder: Path) -> list[dict]:
    out = []
    for p in sorted(Path(folder).glob("*/spec.md")):
        if p.parent.name.startswith("_"):
            continue
        spec = {"id": p.parent.name.split("-")[0], "slug": p.parent.name, "titulo": p.parent.name,
                "estado": "?", "tareas": [], "path": str(p)}
        in_tasks = False
        try:
            for line in p.read_text(encoding="utf-8").splitlines():
                if line.startswith("# "):
                    spec["titulo"] = re.sub(r"^#\s*(Spec:\s*)?", "", line).strip()
                line = re.sub(r"<!--.*?-->", "", line)
                m = re.match(r"^\s*-?\s*\**Estado:\**\s*(.+)$", line)
                if m and spec["estado"] == "?":
                    spec["estado"] = m.group(1).split("|")[0].strip().strip("*").strip()
                if line.startswith("## "):
                    in_tasks = line.lower().startswith(("## tareas", "## tasks"))
                    continue
                if in_tasks:
                    t = TASK_LINE.match(line)
                    if t:
                        mark = t.group(1)
                        estado = {"x": "hecha", "X": "hecha", "~": "en curso", "!": "bloqueada"}.get(mark, "pendiente")
                        spec["tareas"].append({"id": t.group(2), "titulo": t.group(3).strip(), "estado": estado})
        except Exception:
            pass
        out.append(spec)
    return out


# --------------------------------------------------------- plegado de estado

TASK_STATES = {"add": "pendiente", "todo": "pendiente", "start": "en curso", "done": "hecha",
               "block": "bloqueada", "cancel": "cancelada"}


class OrchestraState:
    """Pliega events.jsonl en un estado navegable: sesión, orquestador,
    agentes, tareas, decisiones, preguntas abiertas, consolas y log."""

    def __init__(self):
        self.session: dict = {}
        self.orch = self._new_agent("orquestador", label="orquestador", type_="orquestador")
        self.orch.update(status="inactivo", intervals=[], notification=None, last_prompt="")
        self.agents: dict[str, dict] = {}
        self.label_to_key: dict[str, str] = {}
        self.pending_spawns: list = []
        self.tasks: dict[str, dict] = {}
        self.decisions: dict[str, dict] = {}
        self.questions: dict[str, dict] = {}
        self.shells: dict[str, dict] = {}
        self.log: deque = deque(maxlen=500)
        self.compactions = 0
        self.first_ts: float | None = None
        self.last_ts: float | None = None
        self.n_events = 0
        self.pane_label: dict[str, str] = {}
        self.log_count = 0

    def _log(self, item):
        self.log.append(item)
        self.log_count += 1

    # ---- agentes
    @staticmethod
    def _new_agent(key, label=None, type_=None):
        return {"key": key, "id": None, "label": label, "type": type_, "description": "", "prompt": "",
                "status": "trabajando", "started": None, "ended": None, "transcript": None,
                "tools": deque(maxlen=40), "tool_count": 0, "current": "", "tasks": [], "decisions": [],
                "questions": [], "background": False, "files": {}, "last_tool": ""}

    def _agent_by_id(self, aid, atype=None):
        a = self.agents.get(aid)
        if a is None:
            a = self._new_agent(aid, type_=atype)
            a["id"] = aid
            self.agents[aid] = a
        if atype and not a.get("type"):
            a["type"] = atype
        return a

    def agent_by_label(self, label: str | None):
        if not label or label.lower() in ORCHESTRATOR_LABELS:
            return self.orch
        key = self.label_to_key.get(label)
        if key and key in self.agents:
            return self.agents[key]
        key = "L:" + label
        a = self.agents.get(key)
        if a is None:
            a = self._new_agent(key, label=label)
            a["status"] = "registrado"
            self.agents[key] = a
        self.label_to_key[label] = key
        return a

    def _link(self, label: str, aid: str):
        if not label or label.lower() in ORCHESTRATOR_LABELS:
            return
        a = self._agent_by_id(aid)
        lkey = "L:" + label
        if lkey in self.agents and lkey != aid:
            la = self.agents.pop(lkey)
            for k in ("tasks", "decisions", "questions"):
                a[k] = list(dict.fromkeys(a[k] + la[k]))
            a["current"] = a["current"] or la["current"]
            a["description"] = a["description"] or la["description"]
        a["label"] = label
        self.label_to_key[label] = aid

    def name_of(self, a: dict) -> str:
        if a is self.orch:
            return "orquestador"
        return a.get("label") or (a.get("type") or "agente") + "·" + str(a.get("id") or a["key"])[:6]

    def _who(self, ev):
        aid = ev.get("agent_id")
        return self._agent_by_id(aid, ev.get("agent_type")) if aid else self.orch

    # ---- plegado
    def apply(self, ev: dict) -> None:
        self.n_events += 1
        ts = parse_ts(ev.get("ts")) or time.time()
        self.first_ts = ts if self.first_ts is None else min(self.first_ts, ts)
        self.last_ts = ts if self.last_ts is None else max(self.last_ts, ts)
        kind = ev.get("ev")
        try:
            if kind == "hook":
                self._apply_hook(ev, ts)
            elif kind == "herdr":
                self._apply_herdr(ev, ts)
            else:
                self._apply_cli(kind, ev, ts)
        except Exception as e:  # nunca romper el tablero por un evento raro
            self._log((ts, "error", f"evento ilegible: {e}"))

    def _apply_hook(self, ev, ts):
        name = ev.get("name")
        who = self._who(ev)
        if name == "SessionStart":
            if ev.get("source") in (None, "startup") or not self.session:
                self.session = {"id": ev.get("session_id"), "started": ts}
            self.session.update(model=ev.get("model") or self.session.get("model"),
                                transcript=ev.get("transcript_path"), cwd=ev.get("cwd"),
                                id=ev.get("session_id") or self.session.get("id"))
            self.orch["transcript"] = ev.get("transcript_path")
            self.orch["started"] = self.orch["started"] or ts
            self._log((ts, "sesión", f"inicio de sesión ({ev.get('source', 'startup')})"))
        elif name == "UserPromptSubmit":
            self.orch.update(status="trabajando", last_prompt=ev.get("prompt", ""), notification=None)
            self.orch["intervals"].append([ts, None])
            self._log((ts, "usuario", short(ev.get("prompt"), 120)))
        elif name == "Stop":
            self.orch.update(status="esperando al usuario", current="", last_tool="")
            self._close_shells(self.orch["key"], ts)
            if self.orch["intervals"] and self.orch["intervals"][-1][1] is None:
                self.orch["intervals"][-1][1] = ts
            self._log((ts, "orquestador", "terminó su turno"))
        elif name == "Notification":
            self.orch["notification"] = ev.get("message")
            self._log((ts, "aviso", short(ev.get("message"), 120)))
        elif name == "PreCompact":
            self.compactions += 1
            self._log((ts, "contexto", f"compactación ({ev.get('trigger', '?')})"))
        elif name == "SessionEnd":
            self.orch["status"] = "sesión cerrada"
            self._close_shells(None, ts, include_background=True)
            self._log((ts, "sesión", f"fin de sesión ({ev.get('reason', '')})"))
        elif name == "PreToolUse":
            tool = ev.get("tool_name", "?")
            inp = ev.get("tool_input") or {}
            summary = summarize_tool_input(tool, inp)
            who["tools"].append((ts, tool, summary))
            who["tool_count"] += 1
            who["last_tool"] = f"{tool}: {summary}"
            if who is not self.orch and who["status"] in ("registrado",):
                who["status"] = "trabajando"
            if tool in ("Task", "Agent"):
                self.pending_spawns.append({"type": inp.get("subagent_type") or "general-purpose",
                                            "description": inp.get("description", ""),
                                            "prompt": inp.get("prompt", ""),
                                            "background": bool(inp.get("run_in_background")),
                                            "parent": who["key"], "ts": ts})
            if tool in EDIT_TOOLS:
                fp = inp.get("file_path") or inp.get("notebook_path")
                if fp:
                    who["files"][fp] = who["files"].get(fp, 0) + 1
            if tool == "Bash":
                cmd = inp.get("command", "")
                self.shells[ev.get("tool_use_id") or f"{ts}"] = {
                    "cmd": cmd, "desc": inp.get("description", ""), "agent": who["key"],
                    "background": bool(inp.get("run_in_background")), "status": "corriendo",
                    "started": ts, "ended": None}
                m = re.search(r"orch(?:\.py)?\b.*?--agent[ =]['\"]?([\w.\-]+)", cmd)
                if m and who is not self.orch:
                    self._link(m.group(1).rstrip(".-"), who["id"])
            self._log((ts, self.name_of(who), f"{tool} · {summary}"))
        elif name in ("PostToolUse", "PostToolUseFailure"):
            sh = self.shells.get(ev.get("tool_use_id") or "")
            failed = name == "PostToolUseFailure" or bool(ev.get("error"))
            if sh:
                if sh["background"] and not failed:
                    sh["status"] = "en segundo plano"
                else:
                    sh["status"] = "error" if failed else "ok"
                    sh["ended"] = ts
            if failed:
                self._log((ts, self.name_of(who), f"✗ {ev.get('tool_name')} falló: {short(ev.get('error'), 90)}"))
        elif name == "SubagentStart":
            a = self._agent_by_id(ev.get("agent_id"), ev.get("agent_type"))
            a.update(status="trabajando", started=a["started"] or ts)
            for i, sp in enumerate(self.pending_spawns):
                if sp["type"] == ev.get("agent_type") or i == len(self.pending_spawns) - 1:
                    sp = self.pending_spawns.pop(i)
                    a.update(description=sp["description"], prompt=sp["prompt"], background=sp["background"],
                             parent=sp["parent"])
                    m = re.search(r"(?:etiqueta|label|agente)\s*(?:de agente)?\s*(?:es|:)\s*[`'\"]?([\w.\-]+)",
                                  sp["prompt"], re.I)
                    if m:
                        self._link(m.group(1).rstrip(".-"), a["id"])
                    break
            self._log((ts, self.name_of(a), f"▶ subagente iniciado: {short(a['description'], 90)}"))
        elif name == "SubagentStop":
            a = self._agent_by_id(ev.get("agent_id"), ev.get("agent_type"))
            a.update(status="terminado", ended=ts)
            self._close_shells(a["key"], ts)
            if ev.get("agent_transcript_path"):
                a["transcript"] = ev["agent_transcript_path"]
            self._log((ts, self.name_of(a), "■ subagente terminado"))

    HERDR_STATUS = {"working": "trabajando", "blocked": "bloqueado", "idle": "esperando",
                    "done": "listo para revisar", "unknown": "desconocido"}

    def _apply_herdr(self, ev, ts):
        """Agentes de cualquier proveedor vistos por Herdr (herdr_bridge.py)."""
        pane = ev.get("pane_id")
        name = ev.get("name") or self.pane_label.get(pane) or f"{ev.get('kind') or 'agente'}@{pane}"
        a = self.agent_by_label(name)
        if a is not self.orch:
            a["type"] = ev.get("kind") or a.get("type")
            a["started"] = a["started"] or ts
        a["herdr"] = {"pane": pane, "workspace": ev.get("workspace_id"), "tab": ev.get("tab_id"),
                      "name": ev.get("name"), "kind": ev.get("kind"), "status": ev.get("status"),
                      "cwd": ev.get("cwd")}
        if pane:
            self.pane_label[pane] = name
        if ev.get("change") == "gone":
            if a is not self.orch:
                a.update(status="terminado", ended=ts)
            self._log((ts, name, f"■ salió de su panel de Herdr ({pane})"))
            return
        old = a["status"]
        if a is not self.orch:
            a["status"] = self.HERDR_STATUS.get(ev.get("status"), ev.get("status") or "desconocido")
            a["ended"] = None
        if ev.get("change") == "detected":
            self._log((ts, name, f"▶ {ev.get('kind')} detectado por Herdr en {pane} · {ev.get('status')}"))
        elif old != a["status"]:
            icon = {"bloqueado": "⚠", "listo para revisar": "◆", "trabajando": "▶", "esperando": "◌"}.get(a["status"], "·")
            self._log((ts, name, f"{icon} {a['status']} (Herdr)"))

    def _adopt_pane(self, pane: str, label: str):
        """Un reporte de `orch --agent X` desde un panel de Herdr: X es ese agente."""
        prev = self.pane_label.get(pane)
        self.pane_label[pane] = label
        if not prev or prev == label or label.lower() in ORCHESTRATOR_LABELS:
            return
        old = self.agents.get(self.label_to_key.get(prev, ""))
        if old is None:
            return
        new = self.agent_by_label(label)
        for k in ("tasks", "decisions", "questions"):
            new[k] = list(dict.fromkeys(new[k] + old[k]))
        for k in ("type", "herdr", "started", "description"):
            new[k] = new.get(k) or old.get(k)
        if new["status"] == "registrado":
            new["status"] = old["status"]
        self.agents.pop(old["key"], None)
        self.label_to_key.pop(prev, None)

    def _apply_cli(self, kind, ev, ts):
        if ev.get("pane") and ev.get("agent"):
            self._adopt_pane(ev["pane"], ev["agent"])
        a = self.agent_by_label(ev.get("agent"))
        who = self.name_of(a)
        if kind == "agent":
            a["description"] = ev.get("desc") or a["description"]
            if ev.get("agent_id"):
                self._link(ev["agent"], ev["agent_id"])
            self._log((ts, who, f"registrado: {short(ev.get('desc'), 90)}"))
        elif kind == "status":
            a["current"] = ev.get("text", "")
            if ev.get("state"):
                a["status"] = ev["state"]
            self._log((ts, who, f"↳ {short(ev.get('text'), 110)}"))
        elif kind == "task":
            tid = ev["id"]
            t = self.tasks.setdefault(tid, {"id": tid, "titulo": "", "estado": "pendiente", "agente": None,
                                             "spec": None, "deps": [], "creada": ts, "inicio": None, "fin": None,
                                             "nota": ""})
            act = ev.get("action", "update")
            for k_ev, k_t in (("title", "titulo"), ("spec", "spec"), ("note", "nota")):
                if ev.get(k_ev):
                    t[k_t] = ev[k_ev]
            if ev.get("deps"):
                t["deps"] = ev["deps"]
            if ev.get("agent"):
                if t["agente"] and t["agente"] != ev["agent"]:
                    old = self.agent_by_label(t["agente"])
                    if tid in old["tasks"]:
                        old["tasks"].remove(tid)
                t["agente"] = ev["agent"]
                if tid not in a["tasks"]:
                    a["tasks"].append(tid)
            if act in TASK_STATES:
                t["estado"] = TASK_STATES[act]
            if act == "start":
                t["inicio"] = t["inicio"] or ts
                a["current"] = f"{tid}: {t['titulo']}"
            if act in ("done", "cancel"):
                t["fin"] = ts
            icon = {"add": "+", "start": "▶", "done": "✔", "block": "⛔", "todo": "↺", "cancel": "✗"}.get(act, "·")
            self._log((ts, who, f"{icon} {tid} {short(t['titulo'], 80)} {('— ' + short(ev.get('note'), 60)) if ev.get('note') else ''}"))
        elif kind == "decision":
            did = ev["id"]
            self.decisions[did] = {"id": did, "titulo": ev.get("title", ""), "elegida": ev.get("chosen", ""),
                                   "opciones": ev.get("options", []), "porque": ev.get("why", ""),
                                   "nivel": ev.get("level", "menor"), "agente": who, "tarea": ev.get("task"),
                                   "adr": ev.get("adr"), "ts": ts}
            if did not in a["decisions"]:
                a["decisions"].append(did)
            self._log((ts, who, f"◆ {did} {short(ev.get('title'), 70)} → {short(ev.get('chosen'), 40)}"))
        elif kind == "ask":
            qid = ev["id"]
            self.questions[qid] = {"id": qid, "titulo": ev.get("question", ""), "estado": "abierta",
                                   "abierta": True, "bloquea": ev.get("blocks", ""), "dueno": ev.get("owner", ""),
                                   "supuesto": ev.get("assume", ""), "agente": who, "ts": ts}
            if qid not in a["questions"]:
                a["questions"].append(qid)
            self._log((ts, who, f"❓ {qid} {short(ev.get('question'), 100)}"))
        elif kind == "resolve":
            q = self.questions.setdefault(ev["id"], {"id": ev["id"], "titulo": "", "agente": who})
            q.update(estado="resuelta", abierta=False, resolucion=ev.get("answer", ""), adr=ev.get("adr"),
                     resuelta_ts=ts)
            self._log((ts, who, f"✔ {ev['id']} resuelta: {short(ev.get('answer'), 90)}"))
        elif kind == "note":
            self._log((ts, who, f"✎ {short(ev.get('text'), 120)}"))

    def _close_shells(self, agent_key, ts, include_background=False):
        """Cierra consolas que quedaron 'corriendo' sin PostToolUse (turno cortado)."""
        for sh in self.shells.values():
            if agent_key is not None and sh["agent"] != agent_key:
                continue
            if sh["status"] == "corriendo" or (include_background and sh["status"] == "en segundo plano"):
                sh["status"] = "finalizada" if sh["background"] else "interrumpida"
                sh["ended"] = ts

    # ---- vistas
    def all_agents(self) -> list[dict]:
        return list(self.agents.values())

    def counters(self) -> dict:
        ag = self.all_agents()
        active = [a for a in ag if a["status"] not in ("terminado", "sesión cerrada", "inactivo")]
        tasks = list(self.tasks.values())
        return {
            "agents_total": len(ag),
            "agents_active": len(active),
            "agents_blocked": len([a for a in ag if a["status"] == "bloqueado"]),
            "agents_review": len([a for a in ag if a["status"] == "listo para revisar"]),
            "tasks_total": len([t for t in tasks if t["estado"] != "cancelada"]),
            "tasks_done": len([t for t in tasks if t["estado"] == "hecha"]),
            "tasks_doing": len([t for t in tasks if t["estado"] == "en curso"]),
            "tasks_blocked": len([t for t in tasks if t["estado"] == "bloqueada"]),
            "decisions": len(self.decisions),
            "questions_open": len([q for q in self.questions.values() if q.get("abierta")]),
            "compactions": self.compactions,
            "shells_running": len([s for s in self.shells.values() if s["status"] in ("corriendo", "en segundo plano")]),
        }


def load_state(root: Path) -> OrchestraState:
    st = OrchestraState()
    for ev in JsonlTail(events_path(root)).read_new():
        st.apply(ev)
    return st
