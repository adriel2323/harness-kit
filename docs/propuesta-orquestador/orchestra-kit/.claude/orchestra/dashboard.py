#!/usr/bin/env python3
"""
dashboard.py — tablero interactivo de consola para seguir la orquestación.

Abrilo en una terminal (o panel de tmux / Windows Terminal) al lado de Claude Code:

    python3 .claude/orchestra/dashboard.py          # o:  orch dash  /  orch dash --tmux

Pestañas
  1 Orquestación  árbol orquestador → agentes → tareas/decisiones/preguntas/actividad
                  (Enter o → despliega; el panel derecho muestra el detalle)
  2 Roadmap       specs con progreso + línea de tiempo por agente
  3 Decisiones    decisiones abiertas (OD), registro de decisiones (D) y ADRs
  4 Contexto      ocupación de la ventana de contexto de cada agente y con qué está ocupada
  5 Procesos      procesos de Claude Code y sus hijos + consolas lanzadas por los agentes
  6 Eventos       log en vivo

Requiere: pip install textual psutil
"""
from __future__ import annotations

import os
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from rich.console import Group
    from rich.panel import Panel
    from rich.table import Table
    from rich.text import Text
    from textual.app import App, ComposeResult
    from textual.binding import Binding
    from textual.containers import Horizontal, Vertical, VerticalScroll
    from textual.widgets import DataTable, Footer, Header, RichLog, Static, TabbedContent, TabPane, Tree
except ImportError:
    sys.exit("Falta Textual. Instalalo con:  pip install textual psutil")

try:
    import psutil
except ImportError:  # el tablero funciona igual, sin la parte de recursos
    psutil = None

from orchestra_core import (  # noqa: E402
    DEFAULT_WINDOW, JsonlTail, OrchestraState, TranscriptStats, docs_paths, events_path, find_root,
    fmt_dur, fmt_tokens, parse_adrs, parse_open_decisions, parse_specs, parse_ts, read_json, short,
    status_path, subagent_transcript,
)

STATUS_STYLE = {
    "trabajando": ("◉", "green"),
    "registrado": ("○", "yellow"),
    "esperando": ("◌", "yellow"),
    "esperando al usuario": ("◌", "cyan"),
    "bloqueado": ("⊘", "red"),
    "terminado": ("✔", "grey50"),
    "inactivo": ("○", "grey50"),
    "sesión cerrada": ("■", "grey50"),
    "listo para revisar": ("◆", "cyan"),
    "desconocido": ("?", "grey62"),
}
TASK_STYLE = {
    "pendiente": ("○", "grey62"),
    "en curso": ("▶", "cyan"),
    "bloqueada": ("⊘", "red"),
    "hecha": ("✔", "green"),
    "cancelada": ("✗", "grey50"),
}
CAT_COLORS = ["magenta", "cyan", "yellow", "green", "blue", "red", "bright_magenta", "bright_cyan",
              "bright_yellow", "bright_green", "bright_blue", "grey62"]


def pct_color(p):
    if p is None:
        return "grey50"
    return "red" if p >= 85 else "yellow" if p >= 60 else "green"


def bar(frac: float | None, width: int = 20, color: str | None = None) -> Text:
    if frac is None:
        return Text("░" * width, style="grey35")
    frac = max(0.0, min(1.0, frac))
    n = round(frac * width)
    return Text.assemble(("█" * n, color or pct_color(frac * 100)), ("░" * (width - n), "grey35"))


def hhmm(ts: float | None) -> str:
    return datetime.fromtimestamp(ts).strftime("%H:%M:%S") if ts else "—"


def kv_table(rows) -> Table:
    t = Table.grid(padding=(0, 2))
    t.add_column(style="grey62", no_wrap=True)
    t.add_column()
    for k, v in rows:
        if v not in (None, "", []):
            t.add_row(k, v if isinstance(v, Text) else Text(str(v)))
    return t


def herdr_cli(args: list[str]) -> tuple[bool, str]:
    import shutil
    import subprocess

    exe = os.environ.get("HERDR_BIN_PATH") or shutil.which("herdr")
    if not exe:
        return False, "no encuentro `herdr` en el PATH"
    try:
        out = subprocess.run([exe] + args, capture_output=True, text=True, timeout=5)
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)
    return out.returncode == 0, (out.stdout if out.returncode == 0 else (out.stderr or out.stdout)).strip()


# --------------------------------------------------------------------- modelo


class Model:
    """Lee incrementalmente events.jsonl, status.json, docs/ y transcripts."""

    def __init__(self, root: Path):
        self.root = root
        self.tail = JsonlTail(events_path(root))
        self.state = OrchestraState()
        self.tstats: dict[str, TranscriptStats] = {}
        self.status: dict = {}
        self.adrs, self.specs, self.ods = [], [], {}
        self._docs_t = 0.0
        self.proc_cache: dict = {}

    def refresh(self) -> int:
        new = self.tail.read_new()
        for ev in new:
            self.state.apply(ev)
        self.status = read_json(status_path(self.root), {}) or {}
        if time.time() - self._docs_t > 3:
            d = docs_paths(self.root)
            self.adrs = parse_adrs(d["decisions"])
            self.specs = parse_specs(d["specs"])
            self.ods = parse_open_decisions(d["open"])
            self._docs_t = time.time()
        for a in [self.state.orch] + self.state.all_agents():
            self.stats_for(a)
        return len(new)

    # ---- transcripts
    def main_transcript(self):
        return self.state.session.get("transcript") or self.status.get("transcript_path")

    def stats_for(self, agent: dict) -> TranscriptStats | None:
        is_orch = agent is self.state.orch
        path = self.main_transcript() if is_orch else agent.get("transcript")
        if not path and not is_orch and agent.get("id"):
            path = subagent_transcript(self.main_transcript(), self.state.session.get("id"), agent["id"])
            if path:
                agent["transcript"] = path
        if not path or not os.path.exists(path):
            return None
        ts = self.tstats.get(path)
        if ts is None:
            ts = self.tstats[path] = TranscriptStats(path, skip_sidechain=is_orch)
        return ts.update()

    def window(self) -> int:
        return (self.status.get("context_window") or {}).get("context_window_size") or DEFAULT_WINDOW

    def status_fresh(self) -> bool:
        return bool(self.status) and time.time() - (self.status.get("_saved_at") or 0) < 120

    def context_of(self, agent: dict):
        """(usados, ventana, %) — exacto para el orquestador si hay statusline fresca."""
        win = self.window()
        if agent is self.state.orch and self.status_fresh():
            cw = self.status.get("context_window") or {}
            if cw.get("used_percentage") is not None:
                pct = float(cw["used_percentage"])
                return pct / 100 * win, win, pct
        ts = self.stats_for(agent)
        if ts and ts.used_tokens:
            return ts.used_tokens, win, ts.used_tokens / win * 100
        return None, win, None

    def open_questions(self) -> dict:
        qs = {k: dict(v) for k, v in self.ods.items()}
        for k, v in self.state.questions.items():
            qs.setdefault(k, {}).update({kk: vv for kk, vv in v.items() if vv not in (None, "")})
        return qs

    # ---- procesos
    def claude_processes(self) -> list:
        if not psutil:
            return []
        roots = []
        for p in psutil.process_iter(["pid", "name", "cmdline"]):
            try:
                name = (p.info["name"] or "").lower()
                cmd = p.info["cmdline"] or []
                exe = os.path.basename(cmd[0]).lower() if cmd else ""
                is_node = exe.startswith("node") and len(cmd) > 1 and "claude" in cmd[1].lower()
                if name in ("claude", "claude.exe") or exe in ("claude", "claude.exe") or is_node:
                    roots.append(p)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        seen, rows = set(), []
        for r in roots:
            try:
                family = [r] + r.children(recursive=True)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
            for p in family:
                if p.pid in seen or p.pid == os.getpid():
                    continue
                seen.add(p.pid)
                cached = self.proc_cache.setdefault(p.pid, p)
                try:
                    with cached.oneshot():
                        rows.append({
                            "pid": p.pid, "ppid": cached.ppid(), "name": cached.name(),
                            "cpu": cached.cpu_percent(None), "mem": cached.memory_info().rss / 1e6,
                            "age": time.time() - cached.create_time(),
                            "cmd": " ".join(cached.cmdline()) or cached.name(),
                            "root": p is r,
                        })
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
        alive = {r["pid"] for r in rows}
        for pid in list(self.proc_cache):
            if pid not in alive:
                self.proc_cache.pop(pid, None)
        return rows


# ------------------------------------------------------------------ aplicación


class OrchestraApp(App):
    TITLE = "Orchestra"
    CSS = """
    Screen { background: $surface; overflow: hidden; }
    #cards { height: 9; }
    TabbedContent { height: 1fr; }
    TabbedContent > ContentSwitcher { height: 1fr; }
    TabPane { height: 1fr; padding: 0; }
    .card { width: 1fr; border: round $primary-darken-1; padding: 0 1; }
    #orq-split { height: 1fr; }
    #tree { width: 46%; border: round $primary-darken-2; padding: 0 1; }
    #detail-scroll { width: 1fr; border: round $primary-darken-2; padding: 0 1; }
    .scroll { padding: 0 1; }
    .tbl-title { height: 1; color: $accent; text-style: bold; margin-top: 1; }
    DataTable { height: auto; max-height: 16; }
    #log { border: round $primary-darken-2; }
    """
    BINDINGS = [
        Binding("q", "quit", "Salir"),
        Binding("1", "tab('orq')", "Orquestación"),
        Binding("2", "tab('roadmap')", "Roadmap"),
        Binding("3", "tab('decisiones')", "Decisiones"),
        Binding("4", "tab('contexto')", "Contexto"),
        Binding("5", "tab('procesos')", "Procesos"),
        Binding("6", "tab('eventos')", "Eventos"),
        Binding("t", "toggle_done", "Ver/ocultar terminados"),
        Binding("e", "expand_all", "Expandir"),
        Binding("c", "collapse_all", "Colapsar"),
        Binding("p", "pause", "Pausa"),
        Binding("f", "herdr_focus", "Ir al panel (Herdr)"),
    ]

    def __init__(self, root: Path, interval: float = 1.0):
        super().__init__()
        self.model = Model(root)
        self.interval = interval
        self.show_done = True
        self.paused = False
        self.selected = ("agent", "__orch__")
        self.agent_nodes: dict = {}
        self.group_nodes: dict = {}
        self.group_sig: dict = {}
        self.table_sig: dict = {}
        self.log_seen = 0
        self.started_at = time.time()

    # ---- layout
    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Horizontal(id="cards"):
            yield Static(id="card-ctx", classes="card")
            yield Static(id="card-usage", classes="card")
            yield Static(id="card-res", classes="card")
            yield Static(id="card-proj", classes="card")
        with TabbedContent(initial="orq"):
            with TabPane("1 Orquestación", id="orq"):
                with Horizontal(id="orq-split"):
                    yield Tree("orquestador", id="tree")
                    with VerticalScroll(id="detail-scroll"):
                        yield Static(id="detail")
            with TabPane("2 Roadmap", id="roadmap"):
                with VerticalScroll(classes="scroll"):
                    yield Static(id="roadmap-view")
            with TabPane("3 Decisiones", id="decisiones"):
                with VerticalScroll(classes="scroll"):
                    yield Static("❓ Decisiones abiertas (docs/open-decisions.md)", classes="tbl-title")
                    yield DataTable(id="tbl-od", zebra_stripes=True)
                    yield Static("◆ Registro de decisiones de los agentes (orch decide)", classes="tbl-title")
                    yield DataTable(id="tbl-dec", zebra_stripes=True)
                    yield Static("▤ ADRs (docs/decisions/)", classes="tbl-title")
                    yield DataTable(id="tbl-adr", zebra_stripes=True)
            with TabPane("4 Contexto", id="contexto"):
                with VerticalScroll(classes="scroll"):
                    yield Static(id="context-view")
            with TabPane("5 Procesos", id="procesos"):
                with VerticalScroll(classes="scroll"):
                    yield Static("▣ Procesos de Claude Code y sus hijos", classes="tbl-title")
                    yield DataTable(id="tbl-proc", zebra_stripes=True)
                    yield Static("$ Consolas lanzadas por orquestador y agentes (Bash)", classes="tbl-title")
                    yield DataTable(id="tbl-shell", zebra_stripes=True)
            with TabPane("6 Eventos", id="eventos"):
                yield RichLog(id="log", wrap=True, markup=False, max_lines=2000)
        yield Footer()

    def on_mount(self) -> None:
        self.sub_title = str(self.model.root)
        self.query_one("#tbl-od", DataTable).add_columns("ID", "Pregunta", "Estado", "Bloquea", "Dueño",
                                                         "Supuesto mientras tanto", "Planteó")
        self.query_one("#tbl-dec", DataTable).add_columns("ID", "Hora", "Agente", "Nivel", "Decisión",
                                                          "Elegida", "Alternativas", "Por qué", "Tarea/ADR")
        self.query_one("#tbl-adr", DataTable).add_columns("ADR", "Título", "Estado", "Fecha")
        self.query_one("#tbl-proc", DataTable).add_columns("PID", "PPID", "Proceso", "CPU %", "RAM MB",
                                                           "Vivo hace", "Comando")
        self.query_one("#tbl-shell", DataTable).add_columns("Agente", "Comando", "Modo", "Estado", "Inicio",
                                                            "Duración")
        tree = self.query_one("#tree", Tree)
        tree.root.data = ("agent", "__orch__")
        tree.root.expand()
        tree.show_root = True
        tree.focus()
        if psutil:
            psutil.cpu_percent(None)
        self.tick()
        self.set_interval(self.interval, self.tick)

    # ---- acciones
    def action_tab(self, tab: str) -> None:
        self.query_one(TabbedContent).active = tab

    def action_toggle_done(self) -> None:
        self.show_done = not self.show_done
        self.notify("Mostrando terminados" if self.show_done else "Ocultando terminados", timeout=2)
        self.tick(force=True)

    def _selected_agent(self):
        kind, key = self.selected
        if kind != "agent":
            return None
        st = self.model.state
        return st.orch if key == "__orch__" else st.agents.get(key)

    def action_herdr_focus(self) -> None:
        a = self._selected_agent()
        h = (a or {}).get("herdr") or {}
        target = h.get("name") or h.get("pane")
        if not target:
            self.notify("Ese agente no corre en un panel de Herdr", timeout=3)
            return
        ok, out = herdr_cli(["agent", "focus", target])
        self.notify(f"Herdr: foco en {target}" if ok else f"Herdr: {out}", timeout=3,
                    severity="information" if ok else "warning")

    def action_pause(self) -> None:
        self.paused = not self.paused
        self.notify("Pausado" if self.paused else "En vivo", timeout=2)

    def action_expand_all(self) -> None:
        self.query_one("#tree", Tree).root.expand_all()

    def action_collapse_all(self) -> None:
        tree = self.query_one("#tree", Tree)
        tree.root.collapse_all()
        tree.root.expand()

    def on_tree_node_highlighted(self, event: Tree.NodeHighlighted) -> None:
        if event.node.data:
            self.selected = event.node.data
            self.render_detail()

    # ---- ciclo
    def tick(self, force: bool = False) -> None:
        if self.paused and not force:
            return
        try:
            self.model.refresh()
        except Exception as exc:  # noqa: BLE001
            self.notify(f"Error leyendo datos: {exc}", severity="error", timeout=4)
            return
        st = self.model.state
        sid = (st.session.get("id") or self.model.status.get("session_id") or "")[:8]
        model = (self.model.status.get("model") or {}).get("display_name") or st.session.get("model") or ""
        self.title = f"Orchestra · {self.model.root.name}"
        self.sub_title = " · ".join(x for x in (model, f"sesión {sid}" if sid else "",
                                                f"{st.n_events} eventos") if x)
        self.render_cards()
        self.sync_tree()
        self.render_detail()
        active = self.query_one(TabbedContent).active
        if active == "roadmap" or force:
            self.render_roadmap()
        if active == "decisiones" or force:
            self.render_decisions()
        if active == "contexto" or force:
            self.render_context()
        if active == "procesos" or force:
            self.render_processes()
        self.render_log()

    def on_tabbed_content_tab_activated(self, event) -> None:
        self.tick(force=True)

    # ---- tarjetas superiores
    @staticmethod
    def _card(lines: list) -> Group:
        for t in lines:
            if isinstance(t, Text):
                t.no_wrap = True
                t.overflow = "ellipsis"
        return Group(*lines)

    def render_cards(self) -> None:
        m, st = self.model, self.model.state
        bw = max(6, min(22, self.size.width // 4 - 22))
        used, win, pct = m.context_of(st.orch)
        ts = m.stats_for(st.orch)
        lines = [Text.assemble(("Contexto del orquestador", "bold")),
                 Text.assemble(bar(pct / 100 if pct is not None else None, bw), "  ",
                               (f"{pct:.0f}%" if pct is not None else "—", pct_color(pct))),
                 Text(f"{fmt_tokens(used)} usados · {fmt_tokens((win - used) if used else None)} libres de {fmt_tokens(win)}",
                      style="grey70")]
        if ts:
            for cat, tok in ts.breakdown()[:3]:
                lines.append(Text(f"· {short(cat, 30)}  {fmt_tokens(tok)}", style="grey62"))
        if st.compactions:
            lines.append(Text(f"compactaciones: {st.compactions}", style="yellow"))
        self.query_one("#card-ctx", Static).update(self._card(lines))

        s = m.status
        rl = s.get("rate_limits") or {}
        cost = s.get("cost") or {}
        ul = [Text("Uso del plan y sesión", style="bold")]
        for key, label in (("five_hour", "5 h"), ("seven_day", "7 d")):
            r = rl.get(key) or {}
            p = r.get("used_percentage")
            reset = parse_ts(r.get("resets_at"))
            ul.append(Text.assemble((f"{label:<4}", "grey70"), bar(p / 100 if p is not None else None, bw - 4), " ",
                                    (f"{p:.0f}%" if p is not None else "—", pct_color(p)),
                                    (f"  ↻ {fmt_dur(reset - time.time())}" if reset else "", "grey62")))
        if cost:
            ul.append(Text(f"costo sesión ${cost.get('total_cost_usd', 0):.2f} · "
                           f"{fmt_dur((cost.get('total_duration_ms') or 0) / 1000)} · "
                           f"API {fmt_dur((cost.get('total_api_duration_ms') or 0) / 1000)}", style="grey70"))
            if cost.get("total_lines_added") is not None:
                ul.append(Text.assemble(("líneas ", "grey70"), (f"+{cost.get('total_lines_added', 0)}", "green"),
                                        " ", (f"-{cost.get('total_lines_removed', 0)}", "red")))
        if not m.status_fresh():
            ul.append(Text("sin datos recientes de la statusline", style="yellow"))
        self.query_one("#card-usage", Static).update(self._card(ul))

        rs = [Text("Recursos de la máquina", style="bold")]
        if psutil:
            cpu = psutil.cpu_percent(None)
            vm = psutil.virtual_memory()
            try:
                du = psutil.disk_usage(str(m.root))
                disk = du.percent
            except Exception:
                disk, du = None, None
            rs.append(Text.assemble(("CPU  ", "grey70"), bar(cpu / 100, bw - 4), f" {cpu:.0f}%"))
            rs.append(Text.assemble(("RAM  ", "grey70"), bar(vm.percent / 100, bw - 4),
                                    f" {vm.percent:.0f}% {vm.used / 1e9:.1f}/{vm.total / 1e9:.0f}G"))
            if du:
                rs.append(Text.assemble(("Disco", "grey70"), " ", bar(disk / 100, bw - 4), f" {disk:.0f}%"))
            try:
                la = os.getloadavg()
                rs.append(Text(f"carga {la[0]:.2f} {la[1]:.2f} {la[2]:.2f}", style="grey62"))
            except (OSError, AttributeError):
                pass
        else:
            rs.append(Text("instalá psutil para ver CPU/RAM", style="yellow"))
        c = st.counters()
        rs.append(Text(f"consolas activas: {c['shells_running']}", style="grey70"))
        self.query_one("#card-res", Static).update(self._card(rs))

        ods_open = len([q for q in m.open_questions().values() if q.get("abierta")])
        tot = c["tasks_total"] or 0
        pl = [Text("Pulso del proyecto", style="bold"),
              Text.assemble(("agentes  ", "grey70"), (f"{c['agents_active']} activos", "green"),
                            f" / {c['agents_total']}"),
              Text.assemble(("tareas   ", "grey70"), bar(c["tasks_done"] / tot if tot else None, max(4, bw - 10), "green"),
                            f" {c['tasks_done']}/{tot}",
                            (f"  ▶{c['tasks_doing']}", "cyan") if c["tasks_doing"] else "",
                            (f"  ⊘{c['tasks_blocked']}", "red") if c["tasks_blocked"] else ""),
              Text.assemble(("abiertas ", "grey70"), (f"{ods_open} OD", "yellow" if ods_open else "grey62"),
                            ("   decisiones ", "grey70"), str(c["decisions"]), ("   ADRs ", "grey70"),
                            str(len(m.adrs))),
              Text.assemble(("orquestador ", "grey70"), (st.orch["status"], STATUS_STYLE.get(
                  st.orch["status"], ("", "white"))[1]))]
        if st.orch.get("notification"):
            pl.append(Text(f"⚠ {short(st.orch['notification'], 40)}", style="bold yellow"))
        self.query_one("#card-proj", Static).update(self._card(pl))

    # ---- árbol
    def agent_label(self, a: dict) -> Text:
        st = self.model.state
        icon, color = STATUS_STYLE.get(a["status"], ("●", "white"))
        now = time.time()
        el = fmt_dur((a["ended"] or now) - a["started"]) if a.get("started") else ""
        used, win, pct = self.model.context_of(a)
        t = Text.assemble((f"{icon} ", color), (st.name_of(a), "bold " + color))
        if a is not st.orch and a.get("type"):
            t.append(f" [{a['type']}]", style="grey62")
        if el:
            t.append(f" {el}", style="grey70")
        if pct is not None:
            t.append(f" ctx {pct:.0f}%", style=pct_color(pct))
        now_txt = a.get("current") or a.get("last_tool")
        if now_txt and a["status"] != "terminado":
            t.append(f"  {short(now_txt, 46)}", style="italic grey70")
        return t

    def _sync_group(self, parent, key: tuple, title: str, leaves: list) -> None:
        node = self.group_nodes.get(key)
        if not leaves:
            if node is not None:
                node.remove()
                self.group_nodes.pop(key, None)
                self.group_sig.pop(key, None)
            return
        label = Text.assemble((title, "bold grey78"), (f" ({len(leaves)})", "grey62"))
        if node is None:
            node = parent.add(label, data=None, expand=key[1] == "tareas")
            self.group_nodes[key] = node
        else:
            node.set_label(label)
        sig = tuple((str(lbl), str(data)) for lbl, data in leaves)
        if self.group_sig.get(key) != sig:
            node.remove_children()
            for lbl, data in leaves:
                node.add_leaf(lbl, data=data)
            self.group_sig[key] = sig

    def _agent_groups(self, a: dict, node) -> None:
        st = self.model.state
        k = a["key"]
        task_ids = list(a["tasks"])
        if a is st.orch:
            task_ids += [t for t, v in st.tasks.items() if not v.get("agente")]
        tl = []
        for tid in task_ids:
            t = st.tasks.get(tid)
            if not t:
                continue
            icon, col = TASK_STYLE.get(t["estado"], ("·", "white"))
            tl.append((Text.assemble((f"{icon} ", col), (tid, "bold"), f" {short(t['titulo'], 60)}"),
                       ("task", tid)))
        self._sync_group(node, (k, "tareas"), "Tareas", tl)
        dl = [(Text.assemble(("◆ ", "magenta"), (did, "bold"), f" {short(st.decisions[did]['titulo'], 44)} → ",
                             (short(st.decisions[did]['elegida'], 24), "green")), ("decision", did))
              for did in a["decisions"] if did in st.decisions]
        self._sync_group(node, (k, "decisiones"), "Decisiones", dl)
        qs = self.model.open_questions()
        ql = []
        for qid in a["questions"]:
            q = qs.get(qid, {})
            ok = not q.get("abierta", True)
            ql.append((Text.assemble(("✔ " if ok else "? ", "green" if ok else "yellow"), (qid, "bold"),
                                     f" {short(q.get('titulo'), 60)}"), ("question", qid)))
        self._sync_group(node, (k, "preguntas"), "Preguntas abiertas por este agente", ql)
        tools = list(a["tools"])[-10:]
        ts = self.model.stats_for(a) if a is not st.orch else None
        if ts and len(ts.tools) > len(tools):
            tools = list(ts.tools)[-10:]
        al = []
        for ts_, tool, summ in reversed(tools):
            tsv = parse_ts(ts_) if not isinstance(ts_, (int, float)) else ts_
            al.append((Text.assemble((hhmm(tsv)[:5] + " ", "grey50"), (tool, "cyan"), f" {short(summ, 54)}"),
                       ("agent", k)))
        self._sync_group(node, (k, "actividad"), "Actividad reciente", al)

    def sync_tree(self) -> None:
        tree = self.query_one("#tree", Tree)
        st = self.model.state
        tree.root.set_label(self.agent_label(st.orch))
        self._agent_groups(st.orch, tree.root)
        agents = sorted(st.all_agents(), key=lambda a: (a["status"] == "terminado", a.get("started") or 0))
        visible = {a["key"] for a in agents if self.show_done or a["status"] != "terminado"}
        for key in list(self.agent_nodes):
            if key not in visible:
                self.agent_nodes.pop(key).remove()
                for g in [g for g in self.group_nodes if g[0] == key]:
                    self.group_nodes.pop(g, None)
                    self.group_sig.pop(g, None)
        for a in agents:
            if a["key"] not in visible:
                continue
            node = self.agent_nodes.get(a["key"])
            if node is None:
                node = tree.root.add(self.agent_label(a), data=("agent", a["key"]),
                                     expand=a["status"] != "terminado")
                self.agent_nodes[a["key"]] = node
            else:
                node.set_label(self.agent_label(a))
            self._agent_groups(a, node)

    # ---- detalle
    def context_block(self, a: dict, width: int = 28) -> Group:
        used, win, pct = self.model.context_of(a)
        ts = self.model.stats_for(a)
        rows = [Text.assemble(("Contexto  ", "bold"), bar(pct / 100 if pct is not None else None, width), "  ",
                              (f"{pct:.0f}%" if pct is not None else "sin datos", pct_color(pct)),
                              (f"   {fmt_tokens(used)} usados · {fmt_tokens(win - used) if used else '—'} libres",
                               "grey70"))]
        if ts:
            items = ts.breakdown()
            total = sum(t for _, t in items) or 1
            stack = Text()
            for i, (cat, tok) in enumerate(items):
                stack.append("█" * max(1, round(tok / win * 60)), CAT_COLORS[i % len(CAT_COLORS)])
            if used:
                stack.append("░" * max(0, 60 - len(stack.plain)), "grey30")
            rows.append(stack)
            t = Table.grid(padding=(0, 2))
            t.add_column(no_wrap=True, overflow="ellipsis")
            t.add_column(justify="right", style="grey78", no_wrap=True, min_width=6)
            t.add_column(justify="right", style="grey62", no_wrap=True, min_width=4)
            for i, (cat, tok) in enumerate(items[:9]):
                t.add_row(Text.assemble(("■ ", CAT_COLORS[i % len(CAT_COLORS)]), cat), fmt_tokens(tok),
                          f"{tok / total * 100:.0f}%")
            rows.append(t)
            rows.append(Text("Desglose estimado a partir del transcript (≈4 caracteres por token).", style="grey50"))
        return Group(*rows)

    def render_detail(self) -> None:
        kind, key = self.selected
        st, m = self.model.state, self.model
        try:
            if kind == "agent":
                a = st.orch if key == "__orch__" else st.agents.get(key)
                if a is None:
                    self.selected = ("agent", "__orch__")
                    a = st.orch
                body = self.detail_agent(a)
            elif kind == "task":
                body = self.detail_task(st.tasks.get(key))
            elif kind == "decision":
                body = self.detail_decision(st.decisions.get(key))
            elif kind == "question":
                body = self.detail_question(key, m.open_questions().get(key))
            else:
                body = Text("")
        except Exception as exc:  # noqa: BLE001
            body = Text(f"No pude mostrar el detalle: {exc}", style="red")
        self.query_one("#detail", Static).update(body)

    def detail_agent(self, a: dict):
        st = self.model.state
        ts = self.model.stats_for(a)
        now = time.time()
        icon, color = STATUS_STYLE.get(a["status"], ("●", "white"))
        parts = [Text.assemble((f"{icon} {st.name_of(a)}", "bold " + color), ("   " + a["status"], color))]
        rows = [("Tipo", a.get("type")), ("ID", a.get("id")), ("Etiqueta", a.get("label")),
                ("Inicio", hhmm(a.get("started")) if a.get("started") else None),
                ("Duración", fmt_dur((a["ended"] or now) - a["started"]) if a.get("started") else None),
                ("Segundo plano", "sí" if a.get("background") else None),
                ("Herramientas", str(max(a["tool_count"], ts.tool_count if ts else 0)) or None),
                ("Modelo", ts.model if ts else None),
                ("Turnos", str(ts.turns) if ts else None),
                ("Dice que hace", short(a.get("current"), 120) if a.get("current") else None),
                ("Última herramienta", short(a.get("last_tool"), 120) if a.get("last_tool") else None)]
        if a is st.orch:
            rows.insert(0, ("Último pedido", short(a.get("last_prompt"), 160)))
            if a.get("notification"):
                rows.insert(0, ("⚠ Aviso", Text(a["notification"], style="bold yellow")))
        parts.append(kv_table(rows))
        if a.get("description") or a.get("prompt"):
            parts.append(Panel(Text(short(a.get("description"), 200) + "\n\n" + (a.get("prompt") or "")[:1500],
                                    style="grey85"), title="Encargo", border_style="grey42", title_align="left"))
        h = a.get("herdr")
        if h:
            parts.append(Panel(kv_table([
                ("Agente", f"{h.get('kind')}" + (f"  (nombre en Herdr: {h['name']})" if h.get("name") else "")),
                ("Estado en Herdr", Text(str(h.get("status")), STATUS_STYLE.get(a["status"], ("", "white"))[1])),
                ("Panel", f"{h.get('pane')}  ·  workspace {h.get('workspace')}"),
                ("Directorio", short(h.get("cwd"), 100)),
                ("Acciones", "f = ir a este panel en Herdr")]),
                title="Herdr", border_style="magenta", title_align="left"))
            screen = self.herdr_screen(h)
            if screen:
                parts.append(Panel(Text(screen, style="grey85"), title="Pantalla del agente (herdr agent read)",
                                   border_style="grey42", title_align="left"))
        parts.append(Text(""))
        if h and not ts:
            parts.append(Text(f"Contexto: Herdr no expone el uso de tokens de {h.get('kind')}; "
                              "por ahora solo se mide para Claude Code.", style="grey50"))
        else:
            parts.append(self.context_block(a))
        tasks = [st.tasks[t] for t in a["tasks"] if t in st.tasks]
        if a is st.orch:
            tasks += [t for t in st.tasks.values() if not t.get("agente")]
        if tasks:
            tt = Table(title="Tareas", title_justify="left", show_edge=False, header_style="bold grey70")
            for col in ("", "ID", "Tarea", "Estado", "Duración", "Nota"):
                tt.add_column(col)
            for t in tasks:
                icon2, col = TASK_STYLE.get(t["estado"], ("·", "white"))
                dur = fmt_dur((t["fin"] or now) - t["inicio"]) if t.get("inicio") else ""
                tt.add_row(Text(icon2, col), t["id"], short(t["titulo"], 50), Text(t["estado"], col), dur,
                           short(t.get("nota"), 40))
            parts.append(tt)
        decs = [st.decisions[d] for d in a["decisions"] if d in st.decisions]
        if decs:
            dt = Table(title="Decisiones tomadas", title_justify="left", show_edge=False, header_style="bold grey70")
            for col in ("ID", "Nivel", "Decisión", "Elegida", "Por qué"):
                dt.add_column(col)
            for d in decs:
                dt.add_row(d["id"], d["nivel"], short(d["titulo"], 40), Text(short(d["elegida"], 26), "green"),
                           short(d["porque"], 60))
            parts.append(dt)
        tools = list(ts.tools) if ts and ts.tools else list(a["tools"])
        if tools:
            at = Table(title="Últimas herramientas", title_justify="left", show_edge=False, header_style="bold grey70")
            for col in ("Hora", "Herramienta", "Detalle"):
                at.add_column(col)
            for ts_, tool, summ in list(reversed(tools))[:15]:
                tsv = parse_ts(ts_) if not isinstance(ts_, (int, float)) else ts_
                at.add_row(hhmm(tsv), Text(tool, "cyan"), short(summ, 90))
            parts.append(at)
        files = dict(a.get("files") or {})
        if ts:
            for f, n in ts.files.items():
                files[f] = max(files.get(f, 0), n)
        if files:
            parts.append(Text("Archivos modificados", style="bold"))
            for f, n in sorted(files.items(), key=lambda kv: -kv[1])[:15]:
                parts.append(Text(f"  ✎ {f}  ×{n}", style="grey78"))
        if ts and ts.last_text:
            parts.append(Panel(Text(ts.last_text[-1500:], style="grey85"), title="Último mensaje del agente",
                               border_style="grey42", title_align="left"))
        return Group(*parts)

    def detail_task(self, t):
        if not t:
            return Text("Tarea no encontrada")
        now = time.time()
        icon, col = TASK_STYLE.get(t["estado"], ("·", "white"))
        return Group(
            Text.assemble((f"{icon} {t['id']}", "bold " + col), f"  {t['titulo']}"),
            kv_table([("Estado", Text(t["estado"], col)), ("Agente", t.get("agente") or "sin asignar"),
                      ("Spec", t.get("spec")), ("Depende de", ", ".join(t.get("deps") or [])),
                      ("Creada", hhmm(t.get("creada"))), ("Inicio", hhmm(t.get("inicio")) if t.get("inicio") else None),
                      ("Fin", hhmm(t.get("fin")) if t.get("fin") else None),
                      ("Duración", fmt_dur((t["fin"] or now) - t["inicio"]) if t.get("inicio") else None),
                      ("Nota", t.get("nota"))]))

    def detail_decision(self, d):
        if not d:
            return Text("Decisión no encontrada")
        opts = Text()
        for o in d.get("opciones") or []:
            chosen = o.strip().lower() == str(d.get("elegida", "")).strip().lower()
            opts.append(("✔ " if chosen else "· ") + o.strip() + "\n", "green" if chosen else "grey70")
        return Group(
            Text.assemble((f"◆ {d['id']}", "bold magenta"), f"  {d['titulo']}"),
            kv_table([("Elegida", Text(d.get("elegida", ""), "bold green")), ("Nivel", d.get("nivel")),
                      ("Agente", d.get("agente")), ("Hora", hhmm(d.get("ts"))), ("Tarea", d.get("tarea")),
                      ("ADR", d.get("adr")), ("Por qué", d.get("porque"))]),
            Panel(opts or Text("—"), title="Alternativas", border_style="grey42", title_align="left"))

    def detail_question(self, qid, q):
        if not q:
            return Text("Pregunta no encontrada")
        ok = not q.get("abierta", True)
        return Group(
            Text.assemble((f"{'✔' if ok else '?'} {qid}", "bold " + ("green" if ok else "yellow")),
                          f"  {q.get('titulo', '')}"),
            kv_table([("Estado", q.get("estado")), ("Bloquea", q.get("bloquea")),
                      ("Dueño", q.get("dueno") or q.get("dueño")), ("Fecha límite", q.get("fecha_limite")),
                      ("Planteada por", q.get("planteada_por") or q.get("agente")),
                      ("Supuesto", q.get("supuesto_mientras_tanto") or q.get("supuesto")),
                      ("Resolución", q.get("resolucion")), ("ADR", q.get("adr"))]),
            Text("Se resuelve con:  orch resolve " + qid + ' --answer "…" [--adr ADR-NNNN]', style="grey50"))

    def herdr_screen(self, h: dict) -> str:
        """Últimas líneas del panel del agente, cacheadas 3 s (sirve para Codex,
        OpenCode y cualquier agente del que no leemos transcript)."""
        target = h.get("pane")
        cache = getattr(self, "_screen_cache", {})
        self._screen_cache = cache
        hit = cache.get(target)
        if hit and time.time() - hit[0] < 3:
            return hit[1]
        text = ""
        # Las TUIs de agentes suelen usar la pantalla alternativa, que no entra al
        # scrollback: si "recent" viene vacío, leemos lo visible.
        for args in (["agent", "read", h.get("name") or target, "--source", "recent-unwrapped", "--lines", "40"],
                     ["pane", "read", target, "--source", "visible"]):
            ok, out = herdr_cli(args)
            text = "\n".join(ln.rstrip() for ln in out.splitlines() if ln.strip())[-2500:] if ok else ""
            if text:
                break
        cache[target] = (time.time(), text)
        return text

    # ---- roadmap
    def render_roadmap(self) -> None:
        m, st = self.model, self.model.state
        now = time.time()
        width = max(40, self.size.width - 34)
        parts = [Text("Specs y tareas", style="bold underline")]
        used_tasks = set()
        for sp in m.specs:
            rows = {}
            for t in sp["tareas"]:
                rows[t["id"] or t["titulo"]] = {"id": t["id"] or "", "titulo": t["titulo"], "estado": t["estado"],
                                                "agente": "", "dur": ""}
            for t in st.tasks.values():
                if str(t.get("spec") or "").removeprefix("spec-") == sp["id"] or (t["id"] in rows):
                    rows[t["id"]] = {"id": t["id"], "titulo": t["titulo"] or rows.get(t["id"], {}).get("titulo", ""),
                                     "estado": t["estado"], "agente": t.get("agente") or "",
                                     "dur": fmt_dur((t["fin"] or now) - t["inicio"]) if t.get("inicio") else ""}
                    used_tasks.add(t["id"])
            total = len([r for r in rows.values() if r["estado"] != "cancelada"])
            done = len([r for r in rows.values() if r["estado"] == "hecha"])
            blocking = [q for q in m.open_questions().values()
                        if q.get("abierta") and sp["id"] in (q.get("bloquea") or "")]
            head = Text.assemble((f"\n{sp['id']} · {sp['titulo']}", "bold cyan"), (f"  [{sp['estado']}]", "grey70"),
                                 "  ", bar(done / total if total else None, 24, "green"), f" {done}/{total}")
            if blocking:
                head.append(f"  ⊘ bloqueada por {', '.join(q['id'] for q in blocking)}", style="red")
            parts.append(head)
            for r in rows.values():
                icon, col = TASK_STYLE.get(r["estado"], ("·", "white"))
                parts.append(Text.assemble(("   " + icon + " ", col), (f"{r['id']:<10}", "bold"),
                                           f"{short(r['titulo'], 60):<62}", (f"{r['agente']:<14}", "magenta"),
                                           (r["dur"], "grey62")))
        loose = [t for t in st.tasks.values() if t["id"] not in used_tasks]
        if loose:
            parts.append(Text("\nTareas sin spec", style="bold cyan"))
            for t in loose:
                icon, col = TASK_STYLE.get(t["estado"], ("·", "white"))
                parts.append(Text.assemble(("   " + icon + " ", col), (f"{t['id']:<10}", "bold"),
                                           f"{short(t['titulo'], 60):<62}", (f"{t.get('agente') or '':<14}", "magenta")))
        if not m.specs and not st.tasks:
            parts.append(Text("Todavía no hay specs (docs/specs/) ni tareas registradas con orch.", style="grey62"))

        # línea de tiempo
        t0 = min([x for x in (st.session.get("started"), st.first_ts) if x] or [now - 600])
        t1 = max(now, t0 + 60)
        span = t1 - t0

        def col(ts):
            return max(0, min(width - 1, int((ts - t0) / span * (width - 1))))

        parts.append(Text("\nLínea de tiempo", style="bold underline"))
        axis = [" "] * width
        labels = Text(" " * 22)
        marks = {0: hhmm(t0)[:5], width // 2: hhmm(t0 + span / 2)[:5], width - 5: hhmm(t1)[:5]}
        lab = [" "] * width
        for c, s in marks.items():
            for i, ch in enumerate(s):
                if 0 <= c + i < width:
                    lab[c + i] = ch
            axis[min(c, width - 1)] = "┬"
        labels.append("".join(lab), style="grey62")
        parts.append(labels)
        parts.append(Text(" " * 22 + "".join(ch if ch != " " else "─" for ch in axis), style="grey42"))

        def lane(name, color, intervals, markers):
            cells = [Text("·", style="grey23") for _ in range(width)]
            for s, e in intervals:
                if not s:
                    continue
                a, b = col(s), col(e or now)
                for i in range(a, max(a, b) + 1):
                    cells[i] = Text("━", style=color)
                if e is None:
                    cells[b] = Text("▶", style="bold " + color)
            for ts_, ch, c in markers:
                if ts_:
                    cells[col(ts_)] = Text(ch, style="bold " + c)
            line = Text(f"{short(name, 20):<21} ", style="bold " + color)
            for c_ in cells:
                line.append_text(c_)
            return line

        orch_marks = [(d["ts"], "◆", "magenta") for d in st.decisions.values() if d["agente"] == "orquestador"]
        parts.append(lane("orquestador", "cyan", [tuple(i) for i in st.orch["intervals"]] or
                          [(st.orch.get("started"), None)], orch_marks))
        for a in sorted(st.all_agents(), key=lambda x: x.get("started") or now):
            name = st.name_of(a)
            _, color = STATUS_STYLE.get(a["status"], ("", "white"))
            color = "green" if a["status"] == "trabajando" else color
            mk = [(st.decisions[d]["ts"], "◆", "magenta") for d in a["decisions"] if d in st.decisions]
            mk += [(st.questions[q]["ts"], "?", "yellow") for q in a["questions"] if q in st.questions]
            for tid in a["tasks"]:
                t = st.tasks.get(tid)
                if t and t.get("fin") and t["estado"] == "hecha":
                    mk.append((t["fin"], "✔", "green"))
                if t and t["estado"] == "bloqueada":
                    mk.append((now, "⊘", "red"))
            start = a.get("started") or (min([st.tasks[t]["creada"] for t in a["tasks"] if t in st.tasks] or [None])
                                         if a["tasks"] else None)
            parts.append(lane(name, color, [(start, a.get("ended"))], mk))
        parts.append(Text("\n━ trabajando  ▶ en curso  ◆ decisión  ? pregunta abierta  ✔ tarea hecha  ⊘ bloqueada",
                          style="grey50"))
        self.query_one("#roadmap-view", Static).update(Group(*parts))

    # ---- decisiones
    def _fill(self, table_id: str, rows: list) -> None:
        sig = tuple(tuple(str(c) for c in r) for r in rows)
        if self.table_sig.get(table_id) == sig:
            return
        self.table_sig[table_id] = sig
        tbl = self.query_one(table_id, DataTable)
        tbl.clear()
        for r in rows:
            tbl.add_row(*r)

    def render_decisions(self) -> None:
        m, st = self.model, self.model.state
        qs = sorted(m.open_questions().values(), key=lambda q: (not q.get("abierta"), q.get("id", "")))
        self._fill("#tbl-od", [(
            Text(q.get("id", ""), "bold yellow" if q.get("abierta") else "green"), short(q.get("titulo"), 60),
            Text(short(q.get("estado"), 22), "yellow" if q.get("abierta") else "green"), short(q.get("bloquea"), 24),
            short(q.get("dueno") or q.get("dueño"), 16),
            short(q.get("supuesto_mientras_tanto") or q.get("supuesto"), 40),
            short(q.get("planteada_por") or q.get("agente"), 22)) for q in qs])
        self._fill("#tbl-dec", [(
            Text(d["id"], "bold magenta"), hhmm(d["ts"])[:5], d["agente"],
            Text(d["nivel"], "red" if d["nivel"] == "arquitectura" else "yellow" if d["nivel"] == "diseño" else "grey70"),
            short(d["titulo"], 40), Text(short(d["elegida"], 24), "green"),
            short(" | ".join(d.get("opciones") or []), 36), short(d["porque"], 50),
            " ".join(x for x in (d.get("tarea"), d.get("adr")) if x)) for d in reversed(list(st.decisions.values()))])
        self._fill("#tbl-adr", [(Text(a["id"], "bold cyan"), short(a["titulo"], 70), a["estado"], a["fecha"])
                                for a in reversed(m.adrs)])

    # ---- contexto
    def render_context(self) -> None:
        st = self.model.state
        parts = [Text("Ventana de contexto por agente", style="bold underline"),
                 Text("El orquestador usa el dato exacto de la statusline; los subagentes, su transcript.\n",
                      style="grey50")]
        agents = [st.orch] + sorted(st.all_agents(), key=lambda a: (a["status"] == "terminado",
                                                                    -(a.get("started") or 0)))
        for a in agents:
            if a is not st.orch and not self.show_done and a["status"] == "terminado":
                continue
            icon, color = STATUS_STYLE.get(a["status"], ("●", "white"))
            parts.append(Text.assemble((f"{icon} {st.name_of(a)}", "bold " + color), (f"  {a['status']}", "grey62")))
            parts.append(self.context_block(a, width=36))
            parts.append(Text(""))
        self.query_one("#context-view", Static).update(Group(*parts))

    # ---- procesos
    def render_processes(self) -> None:
        rows = self.model.claude_processes()
        self._fill("#tbl-proc", [(
            Text(str(r["pid"]), "bold cyan" if r["root"] else "white"), str(r["ppid"]), short(r["name"], 18),
            Text(f"{r['cpu']:.0f}", pct_color(r["cpu"])), f"{r['mem']:.0f}", fmt_dur(r["age"]),
            short(r["cmd"], 90)) for r in sorted(rows, key=lambda r: -r["cpu"])] or
            [("—", "", "no encontré procesos de Claude Code" if psutil else "instalá psutil", "", "", "", "")])
        now = time.time()
        sh = sorted(self.model.state.shells.values(), key=lambda s: -s["started"])[:60]
        self._fill("#tbl-shell", [(
            self._agent_name(s["agent"]), short(" · ".join(x for x in (s["desc"], s["cmd"]) if x), 90), "2º plano" if s["background"] else "normal",
            Text(s["status"], {"corriendo": "cyan", "en segundo plano": "yellow", "ok": "green",
                               "error": "red"}.get(s["status"], "white")),
            hhmm(s["started"]), fmt_dur((s["ended"] or now) - s["started"])) for s in sh])

    def _agent_name(self, key: str) -> str:
        st = self.model.state
        if key == st.orch["key"]:
            return "orquestador"
        a = st.agents.get(key) or st.agents.get(st.label_to_key.get(key, ""), None)
        return st.name_of(a) if a else str(key)

    # ---- log
    def render_log(self) -> None:
        st = self.model.state
        new = st.log_count - self.log_seen
        if new <= 0:
            return
        entries = list(st.log)[-min(new, len(st.log)):]
        self.log_seen = st.log_count
        log = self.query_one("#log", RichLog)
        colors = {"usuario": "bold cyan", "orquestador": "cyan", "aviso": "bold yellow", "error": "red",
                  "contexto": "yellow", "sesión": "grey62"}
        for ts, who, msg in entries:
            log.write(Text.assemble((hhmm(ts) + " ", "grey50"), (f"{short(who, 18):<18} ", colors.get(who, "magenta")),
                                    msg))


def main():
    import argparse

    p = argparse.ArgumentParser(description="Tablero de orquestación de agentes (Orchestra)")
    p.add_argument("--root", help="raíz del proyecto (por defecto se detecta)")
    p.add_argument("--interval", type=float, default=1.0, help="segundos entre refrescos")
    a = p.parse_args()
    root = Path(a.root).resolve() if a.root else find_root()
    OrchestraApp(root, a.interval).run()


if __name__ == "__main__":
    main()
