#!/usr/bin/env python3
"""
hook.py — registra los eventos de Claude Code en .orchestra/events.jsonl.

Se engancha a: SessionStart, SessionEnd, UserPromptSubmit, PreToolUse,
PostToolUse, PostToolUseFailure, SubagentStart, SubagentStop, Stop,
PreCompact y Notification (ver settings.json).

Reglas de diseño:
  * Nunca bloquea ni modifica nada: siempre sale con código 0 y sin stdout.
  * Es rápido (solo stdlib, una escritura append).
  * Recorta entradas grandes para que el log no crezca sin control.
"""
import json
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

MAX_STR = 400
MAX_PROMPT = 4000
ROTATE_BYTES = 25 * 1024 * 1024


def trim(value, limit=MAX_STR):
    if isinstance(value, str):
        return value if len(value) <= limit else value[:limit] + "…"
    if isinstance(value, dict):
        return {k: trim(v, limit) for k, v in list(value.items())[:20]}
    if isinstance(value, list):
        return [trim(v, limit) for v in value[:20]]
    return value


def build_event(data: dict) -> dict:
    name = data.get("hook_event_name", "?")
    ev = {"ev": "hook", "name": name, "session_id": data.get("session_id")}
    for k in ("agent_id", "agent_type", "tool_name", "tool_use_id", "source", "model", "reason",
              "trigger", "message", "notification_type", "permission_mode", "is_interrupt"):
        if data.get(k) not in (None, ""):
            ev[k] = data[k]
    if name in ("SessionStart", "SubagentStop", "SubagentStart"):
        ev["transcript_path"] = data.get("transcript_path")
        ev["cwd"] = data.get("cwd")
        if data.get("agent_transcript_path"):
            ev["agent_transcript_path"] = data["agent_transcript_path"]
    if name == "UserPromptSubmit":
        ev["prompt"] = trim(data.get("prompt", ""), 1500)
    tool_input = data.get("tool_input")
    if isinstance(tool_input, dict):
        if data.get("tool_name") in ("Task", "Agent"):
            ti = trim(tool_input)
            ti["prompt"] = trim(tool_input.get("prompt", ""), MAX_PROMPT)
            ev["tool_input"] = ti
        elif name == "PreToolUse":
            ev["tool_input"] = trim(tool_input)
    if name in ("PostToolUse", "PostToolUseFailure"):
        if data.get("error"):
            ev["error"] = trim(str(data["error"]), 300)
    return ev


def main() -> None:
    try:
        raw = sys.stdin.read()
        data = json.loads(raw) if raw.strip() else {}
    except Exception:
        return
    try:
        from orchestra_core import append_event, events_path, find_root

        root = find_root(data.get("cwd"))
        if os.environ.get("ORCH_DISABLE") == "1":
            return
        ev_path = events_path(root)
        # Rotación simple al iniciar sesión si el log es muy grande.
        if data.get("hook_event_name") == "SessionStart" and data.get("source") == "startup":
            try:
                if ev_path.stat().st_size > ROTATE_BYTES:
                    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                    ev_path.rename(ev_path.with_name(f"events-{stamp}.jsonl"))
            except FileNotFoundError:
                pass
        append_event(root, build_event(data))
    except Exception as exc:  # jamás romper la sesión de Claude Code
        try:
            sys.stderr.write(f"[orchestra] hook ignorado: {exc}\n")
        except Exception:
            pass


if __name__ == "__main__":
    main()
    sys.exit(0)
