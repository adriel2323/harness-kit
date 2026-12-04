#!/usr/bin/env python3
"""heavy_gate.py — Turno global para lo pesado (mutación, suite completa).

POR QUE EXISTE (2026-12-04): la notebook se colgó. Dos subagentes lanzaron con
`nohup … &` sendas mutaciones de integración (4 `go test` a la vez, un Postgres
por mutante, ~177 contenedores en 17 min). Nada coordinaba entre corridas, y los
agentes no tenían un camino del arnés para algo que dura más que los 600 s de una
llamada a Bash. Este módulo es ese camino. Plan: docs/plan-recursos-integrado.md
(R1.1-R1.3). Reglas para los agentes: docs/recursos-agentes.md.

Comandos (vía tools/heavy.sh o `harness-heavy`):

  run    --class mutation|suite [--wait-max S] -- CMD…   turno + corrida en primer plano
  submit --class mutation|suite [--label T] [--each I…] -- CMD…
                                                          igual, desacoplado; vuelve al instante.
                                                          --each: lote, CMD por ítem bajo un solo turno
  resume ID [--include-failed]                            relanza los ítems sin veredicto de un lote
  wait   ID [--max S]                                     espera (<= 570 s) y da el estado
  status [--json]                                         quién corre, quién espera, recientes
  reap   [--testcontainers]                               limpia corridas muertas y contenedores
  sample [--log]                                          métricas de la máquina (calibración)

El turno: HARNESS_HEAVY_CAPACITY lugares (default 2, solo desde machine.conf).
La mutación los toma TODOS (corre sola, decisión P1-D1); una suite toma 1. Los
lugares son `flock` sobre archivos en $XDG_RUNTIME_DIR/harness-heavy/: si el
dueño muere (incluso con SIGKILL), el kernel los libera. El descriptor se hereda
a la corrida, así que el turno dura lo que dura la corrida.

Reentrada: dentro de una corrida (HARNESS_HEAVY_RUN_ID presente) todo corre
directo, sin pedir turno. Sin esto, una mutación que llama a run-tests.sh se
esperaría a sí misma (deadlock comprobado el 2026-12-04, validación V1).

Vigilante (solo emergencia en la Fase 1): MemAvailable < 1G o swap > 60% →
TERM al grupo de la corrida, KILL a los 10 s, exit 75. Los umbrales se leen SOLO
de ~/.config/harness-kit/machine.conf (P1-D6): ni el entorno ni harness.config.sh
pueden relajarlos.

Exit codes propios: 75 sin turno o abortada por recursos (no es veredicto);
64 uso inválido; 99 (`wait`) la corrida sigue. Si no, el exit de la corrida.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import random
import shutil
import signal
import string
import subprocess
import sys
import time
from pathlib import Path

EX_BLOCKED = 75
EX_USAGE = 64
EX_RUNNING = 99
TERMINAL = ("done", "blocked", "lost")
WAIT_MAX_CAP = 570  # una llamada a Bash dura como mucho 600 s

MACHINE_DEFAULTS = {
    "HARNESS_HEAVY_CAPACITY": "2",
    "HARNESS_WATCH_INTERVAL": "5",
    "HARNESS_WATCH_HARD_MEM_AVAIL": "1G",
    "HARNESS_WATCH_HARD_SWAP_PCT": "60",
    "HARNESS_WATCH_KILL_GRACE": "10",
}


# ── entorno y archivos ───────────────────────────────────────────────────
def state_dir() -> Path:
    d = os.environ.get("HARNESS_HEAVY_STATE") or str(Path.home() / ".local/state/harness-kit/heavy")
    p = Path(d)
    (p / "runs").mkdir(parents=True, exist_ok=True)
    return p


def lock_dir() -> Path:
    d = os.environ.get("HARNESS_HEAVY_LOCK_DIR")
    if not d:
        base = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/harness-heavy-{os.getuid()}"
        d = os.path.join(base, "harness-heavy")
    p = Path(d)
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    return p


def machine_conf() -> dict:
    """Umbrales de máquina: defaults + ~/.config/harness-kit/machine.conf. El
    entorno NO los pisa (P1-D6): un proyecto o un agente no puede relajarlos."""
    conf = dict(MACHINE_DEFAULTS)
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    path = Path(base) / "harness-kit" / "machine.conf"
    try:
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip().removeprefix("export ").strip()
            conf[k] = v.split("#", 1)[0].strip().strip("'\"")
    except OSError:
        pass
    return conf


def parse_size(s: str) -> int:
    s = s.strip().upper().removesuffix("B")
    mult = {"K": 1 << 10, "M": 1 << 20, "G": 1 << 30, "T": 1 << 40}
    if s and s[-1] in mult:
        return int(float(s[:-1]) * mult[s[-1]])
    return int(s)


def env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


def new_id() -> str:
    return "r" + "".join(random.choices(string.ascii_lowercase + string.digits, k=6))


def run_dir(rid: str) -> Path:
    return state_dir() / "runs" / rid


def load(rid: str) -> dict | None:
    try:
        return json.loads((run_dir(rid) / "status.json").read_text())
    except (OSError, ValueError):
        return None


def save(rec: dict) -> None:
    d = run_dir(rec["id"])
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / f".status.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(rec, ensure_ascii=False, indent=1))
    os.replace(tmp, d / "status.json")


def log_event(event: str, **kw) -> None:
    try:
        with open(state_dir() / "events.log", "a") as fh:
            fh.write(json.dumps({"ts": now_iso(), "event": event, **kw}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def proc_starttime(pid: int) -> str | None:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
        return stat.rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError):
        return None


def alive(pid: int | None, starttime: str | None) -> bool:
    if not pid:
        return False
    st = proc_starttime(pid)
    return st is not None and (starttime is None or st == starttime)


def git_toplevel(cwd: str) -> str | None:
    try:
        r = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cwd,
                           capture_output=True, text=True, timeout=3)
        return r.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


# ── métricas de la máquina ──────────────────────────────────────────────
def meminfo() -> dict:
    path = os.environ.get("HARNESS_HEAVY_MEMINFO", "/proc/meminfo")
    out = {}
    try:
        for line in Path(path).read_text().splitlines():
            k, _, rest = line.partition(":")
            out[k.strip()] = int(rest.split()[0]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return out


def mem_metrics() -> tuple[int | None, float]:
    m = meminfo()
    avail = m.get("MemAvailable")
    total, free = m.get("SwapTotal", 0), m.get("SwapFree", 0)
    swap_pct = 100.0 * (total - free) / total if total else 0.0
    return avail, swap_pct


def psi(resource: str) -> dict:
    out = {}
    try:
        for line in Path(f"/proc/pressure/{resource}").read_text().splitlines():
            kind, *fields = line.split()
            for f in fields:
                k, v = f.split("=")
                if k in ("avg10", "avg60"):
                    out[f"{kind}_{k}"] = float(v)
    except (OSError, ValueError):
        pass
    return out


def emergency(conf: dict) -> str | None:
    avail, swap_pct = mem_metrics()
    if avail is not None and avail < parse_size(conf["HARNESS_WATCH_HARD_MEM_AVAIL"]):
        return f"emergency_mem avail={avail >> 20}M"
    if swap_pct > float(conf["HARNESS_WATCH_HARD_SWAP_PCT"]):
        return f"emergency_swap swap={swap_pct:.0f}%"
    return None


# ── el turno ────────────────────────────────────────────────────────────
def acquire(cls: str, wait_max: float) -> list[int] | None:
    """Toma los lugares del turno. Devuelve los fds tomados o None si venció la
    espera. Quien espera lo hace con queue.lock tomado: así una mutación que ya
    tiene un lugar no se queda sin el otro por una suite que llegó después."""
    cap = max(1, int(machine_conf()["HARNESS_HEAVY_CAPACITY"]))
    need = cap if cls == "mutation" else 1
    d = lock_dir()
    deadline = time.monotonic() + max(0.0, wait_max)
    q = os.open(d / "queue.lock", os.O_RDWR | os.O_CREAT, 0o600)
    slots = [os.open(d / f"slot{i}.lock", os.O_RDWR | os.O_CREAT, 0o600) for i in range(cap)]
    held: list[int] = []
    try:
        while True:
            try:
                fcntl.flock(q, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    return None
                time.sleep(0.3)
        while len(held) < need:
            for fd in slots:
                if fd in held or len(held) >= need:
                    continue
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    held.append(fd)
                except BlockingIOError:
                    pass
            if len(held) < need:
                if time.monotonic() >= deadline:
                    for fd in held:
                        fcntl.flock(fd, fcntl.LOCK_UN)
                    held = []
                    return None
                time.sleep(0.3)
        for fd in held:
            os.set_inheritable(fd, True)
        return held
    finally:
        os.close(q)
        for fd in slots:
            if fd not in held:
                os.close(fd)


def release(fds: list[int]) -> None:
    for fd in fds:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
        except OSError:
            pass


def who_has_turn() -> str:
    live = [r for r in all_runs() if r.get("state") == "running" and alive(r.get("pid"), r.get("pid_start"))]
    if not live:
        return "nadie registrado (puede ser una instalación sin actualizar)"
    return "; ".join(f"{r['id']} {r['class']} {r.get('project') or r.get('cwd')}" for r in live)


# ── ejecutar ────────────────────────────────────────────────────────────
def reap_docker(rid: str) -> list[str]:
    if not shutil.which("docker"):
        return []
    labels = [f"harness.run={rid}"] + os.environ.get("HARNESS_DOCKER_REAP_LABELS", "").split()
    removed = []
    for lab in labels:
        try:
            r = subprocess.run(["docker", "ps", "-aq", "--filter", f"label={lab}"],
                               capture_output=True, text=True, timeout=10)
            ids = r.stdout.split()
            # Nunca el servidor de test compartido (plan testdb).
            ids = [i for i in ids if not _is_testdb(i)]
            if ids:
                subprocess.run(["docker", "rm", "-f", *ids], capture_output=True, timeout=60)
                removed += ids
        except (OSError, subprocess.SubprocessError):
            pass
    return removed


def _is_testdb(cid: str) -> bool:
    try:
        r = subprocess.run(["docker", "inspect", "-f", '{{index .Config.Labels "harness.testdb"}}', cid],
                           capture_output=True, text=True, timeout=10)
        return r.stdout.strip() not in ("", "<no value>")
    except (OSError, subprocess.SubprocessError):
        return False


def item_cmd(template: list[str], item: str) -> list[str]:
    """Comando de un ítem del lote: reemplaza `{}` en los argumentos; si no hay
    `{}`, el ítem va al final."""
    if any("{}" in t for t in template):
        return [t.replace("{}", item) for t in template]
    return [*template, item]


def execute(rec: dict, fds: list[int], stdout=None) -> int:
    """Corre rec['cmd'] (o cada ítem de rec['items']) con el turno tomado,
    vigilando la emergencia. Un lote usa el MISMO turno para todos los ítems:
    nadie se mete entre archivo y archivo (lección de mcp-datos, que cedía el
    turno entre archivos a mano)."""
    conf = machine_conf()
    interval = float(conf["HARNESS_WATCH_INTERVAL"])
    grace = float(conf["HARNESS_WATCH_KILL_GRACE"])
    env = dict(os.environ, HARNESS_HEAVY_RUN_ID=rec["id"], HARNESS_HEAVY_CLASS=rec["class"])
    t0 = time.monotonic()
    current: dict = {}
    reason: list[str] = []

    def stop(why: str) -> None:
        if reason:
            return
        reason.append(why)
        p = current.get("p")
        if p is None:
            return
        try:
            os.killpg(p.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        try:
            p.wait(timeout=grace)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def on_signal(signum, _frame):
        stop(f"signal {signal.Signals(signum).name}")

    for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(s, on_signal)

    def run_one(cmd: list[str]) -> int:
        if stdout is not None:
            stdout.flush()
        p = subprocess.Popen(cmd, cwd=rec["cwd"], env=env, pass_fds=fds,
                             start_new_session=True, stdout=stdout,
                             stderr=subprocess.STDOUT if stdout else None)
        current["p"] = p
        rec.update(state="running", pid=p.pid, pid_start=proc_starttime(p.pid))
        rec.setdefault("started", now_iso())
        save(rec)
        while True:
            try:
                rc = p.wait(timeout=interval)
                break
            except subprocess.TimeoutExpired:
                why = emergency(conf)
                if why:
                    stop(why)
        try:  # nietos huérfanos del grupo
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        return rc if rc >= 0 else 128 - rc

    items = rec.get("items")
    if items is None:
        rc = run_one(rec["cmd"])
    else:
        rc = 0
        log_path = rec.get("log")
        for it in items:
            if it.get("exit") is not None or reason:
                continue
            ti = time.monotonic()
            print(f"[harness-heavy] ITEM {it['item']} …", flush=True)
            pos = os.path.getsize(log_path) if log_path and os.path.exists(log_path) else 0
            irc = run_one(item_cmd(rec["cmd"], it["item"]))
            if reason:
                it.update(state="blocked", reason=reason[0])
                break
            it.update(exit=irc, dur=round(time.monotonic() - ti), result=last_result_line(log_path, since=pos))
            save(rec)
            if irc != 0 and rc == 0:
                rc = irc
    release(fds)
    removed = reap_docker(rec["id"])
    dur = round(time.monotonic() - t0)
    if reason:
        rec.update(state="blocked", exit=EX_BLOCKED, reason=reason[0])
        rc = EX_BLOCKED
    else:
        rec.update(state="done", exit=rc)
    rec.update(ended=now_iso(), dur=dur, containers_removed=removed)
    save(rec)
    log_event("end", run=rec["id"], cls=rec["class"], exit=rc, reason=rec.get("reason"), dur=dur)
    return rc


def items_summary(rec: dict) -> list[str]:
    """Resumen compacto de un lote: una línea de conteos + una por ítem no verde."""
    items = rec.get("items") or []
    ok = [i for i in items if i.get("exit") == 0]
    bad = [i for i in items if i.get("exit") not in (None, 0)]
    pend = [i for i in items if i.get("exit") is None]
    out = [f"ITEMS total={len(items)} ok={len(ok)} fail={len(bad)} pending={len(pend)}"
           + (f" (reanudar: harness-heavy resume {rec['id']})" if pend else "")]
    for i in bad:
        out.append(f"  FAIL {i['item']} exit={i['exit']} {i.get('result') or ''}".rstrip())
    return out


def blocked_msg(rec: dict, waited: float) -> None:
    print(f"[harness] RESULT=blocked exit={EX_BLOCKED} class={rec['class']} run={rec['id']} "
          f"reason=no_turn waited={round(waited)}s")
    print(f"[harness-heavy] No hubo turno: la máquina está ocupada con: {who_has_turn()}. "
          "Esto NO es PASS ni FAIL. Reintentá una vez más tarde o reportá blocked "
          "(ver docs/recursos-agentes.md).", file=sys.stderr)


def new_record(cls: str, cmd: list[str], label: str | None) -> dict:
    cwd = os.getcwd()
    return {"id": new_id(), "class": cls, "cmd": cmd, "cwd": cwd, "label": label,
            "project": git_toplevel(cwd), "state": "queued", "created": now_iso(),
            "session": os.environ.get("CLAUDE_SESSION_ID") or os.environ.get("CLAUDE_CODE_SESSION_ID")}


def bypass(cmd: list[str], why: str) -> None:
    log_event("bypass", why=why, cmd=cmd, cwd=os.getcwd())
    # Marcar la corrida como "dentro": si no, un wrapper que se relanza vía
    # heavy.sh volvería a entrar acá para siempre (bucle visto en los tests).
    os.environ["HARNESS_HEAVY_RUN_ID"] = "bypass"
    os.execvp(cmd[0], cmd)


def gate_off() -> str | None:
    if os.environ.get("HARNESS_HEAVY_RUN_ID"):
        return None  # reentrada: no se registra, es lo normal
    if os.environ.get("HARNESS_GUARD") == "off":
        return "HARNESS_GUARD=off"
    if os.environ.get("HARNESS_HEAVY_GATE") == "off":
        return "HARNESS_HEAVY_GATE=off"
    return None


# ── comandos ────────────────────────────────────────────────────────────
def cmd_run(a) -> int:
    if os.environ.get("HARNESS_HEAVY_RUN_ID"):
        os.execvp(a.cmd[0], a.cmd)
    off = gate_off()
    if off:
        bypass(a.cmd, off)
    wait_max = a.wait_max if a.wait_max is not None else env_int("HARNESS_HEAVY_FG_WAIT_MAX", 240)
    rec = new_record(a.cls, a.cmd, a.label)
    save(rec)
    t0 = time.monotonic()
    fds = acquire(a.cls, wait_max)
    if fds is None:
        rec.update(state="blocked", exit=EX_BLOCKED, reason="no_turn", ended=now_iso())
        save(rec)
        blocked_msg(rec, time.monotonic() - t0)
        return EX_BLOCKED
    waited = round(time.monotonic() - t0)
    print(f"[harness-heavy] RUN={rec['id']} class={a.cls} turno=ok espera={waited}s", file=sys.stderr, flush=True)
    rc = execute(rec, fds)
    if rec["state"] == "blocked":
        print(f"[harness] RESULT=blocked exit={EX_BLOCKED} class={a.cls} run={rec['id']} reason={rec['reason']}")
    print(f"[harness-heavy] RUN={rec['id']} state={rec['state']} exit={rc} dur={rec['dur']}s", file=sys.stderr)
    return rc


def cmd_submit(a) -> int:
    if os.environ.get("HARNESS_HEAVY_RUN_ID"):
        os.execvp(a.cmd[0], a.cmd)
    off = gate_off()
    if off:
        bypass(a.cmd, off)
    rec = new_record(a.cls, a.cmd, a.label)
    if a.each:
        rec["items"] = [{"item": i} for i in a.each]
    rec["wait_max"] = a.wait_max if a.wait_max is not None else (
        env_int("HARNESS_MUTATION_WAIT_MAX", 1800) if a.cls == "mutation" else env_int("HARNESS_SUITE_WAIT_MAX", 600))
    log = run_dir(rec["id"]) / "log"
    rec["log"] = str(log)
    save(rec)
    with open(log, "ab") as fh:
        w = subprocess.Popen([sys.executable, os.path.abspath(__file__), "_worker", rec["id"]],
                             start_new_session=True, stdin=subprocess.DEVNULL, stdout=fh,
                             stderr=subprocess.STDOUT, cwd=rec["cwd"])
    rec.update(worker_pid=w.pid, worker_start=proc_starttime(w.pid))
    save(rec)
    print(f"RUN={rec['id']} state=queued log={log}")
    print(f"[harness-heavy] Esperá con: harness-heavy wait {rec['id']} --max 540", file=sys.stderr)
    return 0


def cmd_worker(a) -> int:
    rec = load(a.id)
    if rec is None:
        return EX_USAGE
    t0 = time.monotonic()
    fds = acquire(rec["class"], float(rec.get("wait_max", 600)))
    if fds is None:
        rec.update(state="blocked", exit=EX_BLOCKED, reason="no_turn", ended=now_iso())
        save(rec)
        blocked_msg(rec, time.monotonic() - t0)
        return EX_BLOCKED
    rec["waited"] = round(time.monotonic() - t0)
    print(f"[harness-heavy] RUN={rec['id']} turno=ok espera={rec['waited']}s", flush=True)
    sys.stdout.flush()
    rc = execute(rec, fds, stdout=sys.stdout)
    print(f"[harness-heavy] RUN={rec['id']} state={rec['state']} exit={rc} dur={rec['dur']}s")
    return rc


def last_result_line(log: str | None, since: int = 0) -> str | None:
    """Última línea `[harness] RESULT=` del log (a partir del byte `since`)."""
    if not log:
        return None
    try:
        with open(log, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(since, fh.tell() - 65536))
            lines = fh.read().decode(errors="replace").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        if "RESULT=" in line and line.lstrip().startswith("[harness]"):
            return line.strip()
    return None


def cmd_wait(a) -> int:
    rec = load(a.id)
    if rec is None:
        print(f"RUN={a.id} state=unknown", file=sys.stderr)
        return EX_USAGE
    max_s = min(float(a.max), WAIT_MAX_CAP)
    deadline = time.monotonic() + max_s
    t0 = time.monotonic()
    while True:
        rec = load(a.id) or rec
        st = rec.get("state")
        if st in TERMINAL:
            break
        pid, start = (rec.get("pid"), rec.get("pid_start")) if st == "running" else (rec.get("worker_pid"), rec.get("worker_start"))
        if not alive(pid, start) and not alive(rec.get("worker_pid"), rec.get("worker_start")):
            rec.update(state="lost", exit=EX_BLOCKED, reason="worker_lost", ended=now_iso())
            save(rec)
            break
        if time.monotonic() >= deadline:
            break
        time.sleep(min(2.0, max(0.1, deadline - time.monotonic())))
    st = rec.get("state")
    waited = round(time.monotonic() - t0)
    if st in TERMINAL:
        rc = rec.get("exit", EX_BLOCKED)
        print(f"RUN={a.id} state={st} exit={rc} dur={rec.get('dur', '?')}s log={rec.get('log')}")
        if rec.get("items") is not None:
            for line in items_summary(rec):
                print(line)
        else:
            res = last_result_line(rec.get("log"))
            if res:
                print(res)
            elif st != "done":
                print(f"[harness] RESULT=blocked exit={EX_BLOCKED} class={rec['class']} run={a.id} reason={rec.get('reason')}")
        return rc if st == "done" else EX_BLOCKED
    print(f"RUN={a.id} state={st} exit={EX_RUNNING} waited={waited}s log={rec.get('log')}")
    return EX_RUNNING


def cmd_resume(a) -> int:
    """Relanza un lote con los ítems sin veredicto (y, con --include-failed,
    también los que fallaron). Es un run nuevo: el viejo queda como registro."""
    old = load(a.id)
    if old is None or old.get("items") is None:
        print(f"[harness-heavy] {a.id}: no existe o no es un lote (submit --each)", file=sys.stderr)
        return EX_USAGE
    if old.get("state") not in TERMINAL:
        print(f"[harness-heavy] {a.id} sigue {old.get('state')}: esperá con wait", file=sys.stderr)
        return EX_USAGE
    keep = [i["item"] for i in old["items"]
            if i.get("exit") is None or (a.include_failed and i.get("exit") != 0)]
    if not keep:
        print(f"[harness-heavy] {a.id}: no quedan ítems pendientes")
        return 0
    os.chdir(old["cwd"])
    ns = argparse.Namespace(cls=old["class"], cmd=old["cmd"], label=f"resume de {a.id}",
                            wait_max=None, each=keep)
    return cmd_submit(ns)


def all_runs() -> list[dict]:
    out = []
    for p in (state_dir() / "runs").glob("*/status.json"):
        try:
            out.append(json.loads(p.read_text()))
        except (OSError, ValueError):
            pass
    out.sort(key=lambda r: r.get("created", ""))
    return out


def cmd_status(a) -> int:
    runs = all_runs()
    active = [r for r in runs if r.get("state") in ("queued", "running")]
    recent = [r for r in runs if r.get("state") in TERMINAL][-a.recent:]
    if a.json:
        print(json.dumps({"active": active, "recent": recent}, ensure_ascii=False))
        return 0
    if not active:
        print("[harness-heavy] turno libre: no hay corridas activas")
    for r in active:
        ok = alive(r.get("pid"), r.get("pid_start")) or alive(r.get("worker_pid"), r.get("worker_start"))
        print(f"RUN={r['id']} state={r['state']}{'' if ok else '(muerta: harness-heavy reap)'} "
              f"class={r['class']} since={r.get('started') or r.get('created')} "
              f"project={r.get('project') or r.get('cwd')} label={r.get('label') or ''}")
    for r in recent:
        print(f"  {r['id']} {r['state']} exit={r.get('exit')} class={r['class']} "
              f"end={r.get('ended')} project={r.get('project') or r.get('cwd')}"
              + (f" reason={r['reason']}" if r.get("reason") else ""))
    return 0


def cmd_reap(a) -> int:
    n = 0
    for r in all_runs():
        if r.get("state") in ("queued", "running"):
            if not alive(r.get("pid"), r.get("pid_start")) and not alive(r.get("worker_pid"), r.get("worker_start")):
                r.update(state="lost", exit=EX_BLOCKED, reason="reaped", ended=now_iso())
                save(r)
                removed = reap_docker(r["id"])
                print(f"[harness-heavy] {r['id']}: marcada lost; contenedores borrados: {len(removed)}")
                n += 1
    if a.testcontainers and shutil.which("docker"):
        busy = [r for r in all_runs() if r.get("state") == "running"]
        if busy:
            print("[harness-heavy] hay corridas activas: no se tocan contenedores de testcontainers")
        else:
            r = subprocess.run(["docker", "ps", "-aq", "--filter", "label=org.testcontainers=true"],
                               capture_output=True, text=True, timeout=10)
            ids = r.stdout.split()
            if ids:
                subprocess.run(["docker", "rm", "-f", *ids], capture_output=True, timeout=120)
            print(f"[harness-heavy] testcontainers huérfanos borrados: {len(ids)}")
    print(f"[harness-heavy] reap: {n} corridas muertas")
    return 0


def cmd_sample(a) -> int:
    avail, swap_pct = mem_metrics()
    m, io, cpu = psi("memory"), psi("io"), psi("cpu")
    try:
        load1 = os.getloadavg()[0] / (os.cpu_count() or 1)
    except OSError:
        load1 = -1
    containers = None
    if shutil.which("docker"):
        try:
            r = subprocess.run(["docker", "ps", "-q"], capture_output=True, text=True, timeout=5)
            containers = len(r.stdout.split())
        except (OSError, subprocess.SubprocessError):
            pass
    active = sum(1 for r in all_runs() if r.get("state") == "running")
    s = {"ts": now_iso(), "mem_avail_mb": (avail or 0) >> 20, "swap_pct": round(swap_pct, 1),
         "psi_mem_full10": m.get("full_avg10"), "psi_mem_full60": m.get("full_avg60"),
         "psi_io_full10": io.get("full_avg10"), "psi_io_full60": io.get("full_avg60"),
         "psi_io_some10": io.get("some_avg10"), "psi_cpu_some10": cpu.get("some_avg10"),
         "load_per_cpu": round(load1, 2), "containers": containers, "heavy_runs": active}
    print(" ".join(f"{k}={v}" for k, v in s.items()))
    if a.log:
        with open(state_dir() / "samples.jsonl", "a") as fh:
            fh.write(json.dumps(s) + "\n")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="harness-heavy", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="op", required=True)
    for name in ("run", "submit"):
        p = sub.add_parser(name)
        p.add_argument("--class", dest="cls", choices=("mutation", "suite"), required=True)
        p.add_argument("--label")
        p.add_argument("--wait-max", type=float)
        if name == "submit":
            p.add_argument("--each", nargs="+", metavar="ITEM",
                           help="lote: corre CMD una vez por ítem ({} = el ítem; si no, va al final)")
        p.add_argument("cmd", nargs=argparse.REMAINDER)
    p = sub.add_parser("wait")
    p.add_argument("id")
    p.add_argument("--max", type=float, default=540)
    p = sub.add_parser("resume")
    p.add_argument("id")
    p.add_argument("--include-failed", action="store_true")
    p = sub.add_parser("status")
    p.add_argument("--json", action="store_true")
    p.add_argument("--recent", type=int, default=5)
    p = sub.add_parser("reap")
    p.add_argument("--testcontainers", action="store_true")
    p = sub.add_parser("sample")
    p.add_argument("--log", action="store_true")
    p = sub.add_parser("_worker")
    p.add_argument("id")
    a = ap.parse_args(argv)
    if a.op in ("run", "submit"):
        a.each = getattr(a, "each", None)
        if a.cmd and a.cmd[0] == "--":
            a.cmd = a.cmd[1:]
        if not a.cmd:
            print("[harness-heavy] falta el comando después de --", file=sys.stderr)
            return EX_USAGE
    return {"run": cmd_run, "submit": cmd_submit, "wait": cmd_wait, "status": cmd_status,
            "reap": cmd_reap, "sample": cmd_sample, "resume": cmd_resume,
            "_worker": cmd_worker}[a.op](a)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
