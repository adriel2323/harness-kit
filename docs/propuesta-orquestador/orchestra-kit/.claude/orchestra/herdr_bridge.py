#!/usr/bin/env python3
"""
herdr_bridge.py — conecta Herdr (https://herdr.dev) con Orchestra.

Herdr ve TODOS los agentes de terminal que corren en sus paneles (Claude Code,
Codex, OpenCode, Gemini, Copilot, Cursor, Kimi…) y sabe si están trabajando,
bloqueados esperando una decisión, inactivos o listos para revisar. Este puente
lee ese estado y lo escribe en el .orchestra/events.jsonl de cada proyecto, para
que el tablero y la statusline muestren agentes de cualquier proveedor junto a
las tareas, decisiones y preguntas abiertas que reportan con `orch`.

    python3 .claude/orchestra/herdr_bridge.py            # en vivo (Ctrl+C para cortar)
    python3 .claude/orchestra/herdr_bridge.py --once     # una pasada (diagnóstico)

Recomendado: correrlo en un panel de Herdr junto al tablero (ver README), así
sobrevive a que cierres la terminal igual que los agentes.

Cómo decide a qué proyecto va cada agente: por el directorio de trabajo del panel.
Sube hasta encontrar un .orchestra/ (o el repo principal si es un git worktree).
Agentes fuera de proyectos con Orchestra se ignoran, salvo que pases --root.

Transporte: socket local de Herdr (JSON por línea) en Linux/macOS; en Windows,
o si el socket no responde, usa la CLI `herdr agent list`.
Solo stdlib.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from orchestra_core import ORCH_DIRNAME, append_event, find_root  # noqa: E402

STATUS_ES = {"working": "trabajando", "blocked": "bloqueado", "idle": "esperando",
             "done": "listo para revisar", "unknown": "desconocido"}


class HerdrClient:
    def __init__(self, session: str | None = None, herdr_bin: str | None = None):
        self.session = session or os.environ.get("HERDR_SESSION")
        self.bin = herdr_bin or os.environ.get("HERDR_BIN_PATH") or shutil.which("herdr")
        self.sock = self._socket_path()
        self._n = 0

    def _socket_path(self) -> Path | None:
        if os.name == "nt":
            return None  # named pipe: usamos la CLI
        if os.environ.get("HERDR_SOCKET_PATH") and not self.session:
            return Path(os.environ["HERDR_SOCKET_PATH"])
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "herdr"
        return base / "sessions" / self.session / "herdr.sock" if self.session else base / "herdr.sock"

    def _socket_call(self, method: str, params: dict) -> dict:
        self._n += 1
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(5)
            s.connect(str(self.sock))
            s.sendall((json.dumps({"id": f"orchestra_{self._n}", "method": method, "params": params}) + "\n").encode())
            buf = b""
            while not buf.endswith(b"\n"):
                chunk = s.recv(65536)
                if not chunk:
                    break
                buf += chunk
        return json.loads(buf.decode("utf-8", "replace"))

    def _cli_call(self, args: list[str]) -> dict:
        if not self.bin:
            raise RuntimeError("no encuentro el binario `herdr` en el PATH")
        cmd = [self.bin] + (["--session", self.session] if self.session else []) + args
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        if out.returncode != 0:
            raise RuntimeError(out.stderr.strip() or out.stdout.strip() or f"herdr salió con {out.returncode}")
        return json.loads(out.stdout)

    def agents(self) -> list[dict]:
        if self.sock and self.sock.exists():
            try:
                res = self._socket_call("agent.list", {})
                if "result" in res:
                    return res["result"].get("agents", [])
            except OSError:
                pass  # probamos con la CLI
        return self._cli_call(["agent", "list"])["result"].get("agents", [])


def project_root(cwd: str | None, forced: Path | None) -> Path | None:
    if forced:
        return forced
    if not cwd:
        return None
    env = os.environ.pop("ORCH_ROOT", None)
    try:
        r = find_root(cwd)
    finally:
        if env is not None:
            os.environ["ORCH_ROOT"] = env
    return r if (r / ORCH_DIRNAME).is_dir() else None


def event_for(a: dict, change: str) -> dict:
    return {"ev": "herdr", "change": change, "pane_id": a.get("pane_id"), "workspace_id": a.get("workspace_id"),
            "tab_id": a.get("tab_id"), "name": a.get("name"), "kind": a.get("agent"),
            "status": a.get("agent_status"), "cwd": a.get("foreground_cwd") or a.get("cwd"),
            "seq": a.get("state_change_seq")}


def fingerprint(a: dict) -> tuple:
    return a.get("name"), a.get("agent"), a.get("agent_status"), a.get("foreground_cwd") or a.get("cwd")


def run(client: HerdrClient, forced_root: Path | None, interval: float, once: bool, verbose: bool) -> None:
    prev: dict[str, dict] = {}
    down_logged = False
    while True:
        try:
            agents = client.agents()
            if down_logged:
                print("[orchestra] Herdr respondió de nuevo.", file=sys.stderr)
            down_logged = False
        except Exception as exc:  # Herdr apagado, socket viejo, etc.
            if not down_logged:
                print(f"[orchestra] no pude hablar con Herdr: {exc}. Reintento cada {interval:.0f}s…", file=sys.stderr)
                down_logged = True
            if once:
                sys.exit(1)
            time.sleep(interval)
            continue
        cur = {a["pane_id"]: a for a in agents if a.get("pane_id")}
        changes = []
        for pid, a in cur.items():
            old = prev.get(pid)
            if old is None:
                changes.append((a, "detected"))
            elif fingerprint(old) != fingerprint(a):
                changes.append((a, "status"))
        for pid in prev.keys() - cur.keys():
            changes.append((prev[pid], "gone"))
        for a, change in changes:
            root = project_root(a.get("foreground_cwd") or a.get("cwd"), forced_root)
            if root is None:
                continue
            append_event(root, event_for(a, change))
            if verbose:
                print(f"{time.strftime('%H:%M:%S')} {root.name}: {a.get('name') or a.get('agent')} "
                      f"[{a.get('agent')}] {change} → {STATUS_ES.get(a.get('agent_status'), a.get('agent_status'))}")
        prev = cur
        if once:
            if verbose and not changes:
                print("sin agentes en proyectos con Orchestra")
            return
        time.sleep(interval)


def main():
    p = argparse.ArgumentParser(description="Puente Herdr → Orchestra (estado de agentes de cualquier proveedor)")
    p.add_argument("--root", help="mandar todos los agentes a este proyecto (por defecto: según el cwd del panel)")
    p.add_argument("--session", help="sesión nombrada de Herdr (por defecto la principal)")
    p.add_argument("--interval", type=float, default=1.0, help="segundos entre lecturas (por defecto 1)")
    p.add_argument("--once", action="store_true", help="una sola pasada y salir")
    p.add_argument("-q", "--quiet", action="store_true")
    a = p.parse_args()
    forced = Path(a.root).resolve() if a.root else None
    if forced:
        (forced / ORCH_DIRNAME).mkdir(parents=True, exist_ok=True)
    try:
        run(HerdrClient(a.session), forced, a.interval, a.once, not a.quiet)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
