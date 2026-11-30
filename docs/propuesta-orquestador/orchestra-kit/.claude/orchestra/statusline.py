#!/usr/bin/env python3
"""
statusline.py — barra de estado de 2 líneas para Claude Code.

Línea 1: modelo · contexto (barra) · límites de uso 5h/7d · costo · duración
Línea 2: agentes activos · tareas · bloqueadas · decisiones abiertas · consolas · avisos

Además guarda la foto que manda Claude Code en .orchestra/status.json para que
el tablero (dashboard.py) muestre contexto y uso aunque corra en otra terminal.
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from orchestra_core import (  # noqa: E402
    docs_paths, fmt_dur, fmt_tokens, load_state, parse_open_decisions, parse_ts,
    status_path, write_json_atomic, find_root,
)

R = "\033[0m"
DIM = "\033[2m"
B = "\033[1m"
C = {"g": "\033[32m", "y": "\033[33m", "r": "\033[31m", "c": "\033[36m", "m": "\033[35m", "b": "\033[34m"}


def color_for(pct):
    if pct is None:
        return DIM
    return C["r"] if pct >= 85 else C["y"] if pct >= 60 else C["g"]


def bar(pct, width=10):
    if pct is None:
        return DIM + "░" * width + R
    n = max(0, min(width, round(pct / 100 * width)))
    return color_for(pct) + "█" * n + DIM + "░" * (width - n) + R


def resets_in(value):
    ts = parse_ts(value)
    return fmt_dur(ts - time.time()) if ts else ""


def main():
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except Exception:
        data = {}
    ws = data.get("workspace") or {}
    root = find_root(ws.get("project_dir") or data.get("cwd") or ws.get("current_dir"))
    try:
        write_json_atomic(status_path(root), {**data, "_saved_at": time.time()})
    except Exception:
        pass

    model = (data.get("model") or {}).get("display_name") or "Claude"
    cw = data.get("context_window") or {}
    pct = cw.get("used_percentage")
    size = cw.get("context_window_size") or 200_000
    used = (pct / 100 * size) if pct is not None else None
    cost = (data.get("cost") or {}).get("total_cost_usd")
    dur = (data.get("cost") or {}).get("total_duration_ms")
    rl = data.get("rate_limits") or {}
    five = (rl.get("five_hour") or {})
    seven = (rl.get("seven_day") or {})

    parts1 = [f"{C['c']}{B}◆ {model}{R}"]
    parts1.append(f"ctx {bar(pct)} {color_for(pct)}{(pct or 0):.0f}%{R} {DIM}{fmt_tokens(used)}/{fmt_tokens(size)}{R}")
    if five or seven:
        f = five.get("used_percentage")
        s = seven.get("used_percentage")
        txt = []
        if f is not None:
            txt.append(f"5h {color_for(f)}{f:.0f}%{R}{DIM}↻{resets_in(five.get('resets_at'))}{R}")
        if s is not None:
            txt.append(f"7d {color_for(s)}{s:.0f}%{R}")
        parts1.append(" ".join(txt))
    if cost is not None:
        parts1.append(f"{DIM}${cost:.2f}{R}")
    if dur:
        parts1.append(f"{DIM}⏱ {fmt_dur(dur / 1000)}{R}")

    try:
        st = load_state(root)
        c = st.counters()
        ods = parse_open_decisions(docs_paths(root)["open"])
        for k, v in st.questions.items():
            ods.setdefault(k, v)
            if not v.get("abierta"):
                ods[k]["abierta"] = False
        open_q = len([q for q in ods.values() if q.get("abierta")])
        parts2 = [f"{C['m']}⚙ agentes {B}{c['agents_active']}{R}{C['m']}/{c['agents_total']}{R}"]
        if c.get("agents_blocked"):
            parts2.append(f"{C['y']}{B}⚠ {c['agents_blocked']} esperan decisión{R}")
        if c.get("agents_review"):
            parts2.append(f"{C['c']}◆ {c['agents_review']} para revisar{R}")
        if c["tasks_total"]:
            parts2.append(f"✔ tareas {c['tasks_done']}/{c['tasks_total']}" +
                          (f" {C['b']}▶{c['tasks_doing']}{R}" if c["tasks_doing"] else ""))
        if c["tasks_blocked"]:
            parts2.append(f"{C['r']}⊘ {c['tasks_blocked']} bloq{R}")
        parts2.append((C["y"] if open_q else DIM) + f"❓ OD {open_q}{R}")
        if c["decisions"]:
            parts2.append(f"{DIM}◆ {c['decisions']} dec{R}")
        if c["shells_running"]:
            parts2.append(f"{DIM}▣ {c['shells_running']} consolas{R}")
        if st.orch.get("notification"):
            parts2.append(f"{C['y']}⚠ {st.orch['notification'][:40]}{R}")
    except Exception as exc:
        parts2 = [f"{DIM}orchestra: {exc}{R}"]

    sep = f" {DIM}│{R} "
    print(sep.join(parts1))
    print(sep.join(parts2))


if __name__ == "__main__":
    main()
