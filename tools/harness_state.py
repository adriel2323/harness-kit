#!/usr/bin/env python3
"""Sobre de handoff (R2.5/R2.6) y estado del trabajo (R2.8). Ver docs/handoff.md."""
import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

def find_kit() -> Path:
    """Raíz del arnés del proyecto en el que se está trabajando, no la del
    script: un agente puede correr el harness.sh de otro árbol (el kit, un
    worktree viejo). Orden: HARNESS_KIT_DIR; subiendo desde el cwd, el primer
    dir con feature_list.json (o <dir>/harness-kit/feature_list.json, layout
    --share-harness); si no, la carpeta del script."""
    env = os.environ.get("HARNESS_KIT_DIR")
    if env and (Path(env) / "feature_list.json").exists():
        return Path(env).resolve()
    d = Path.cwd().resolve()
    for c in (d, *d.parents):
        if (c / "feature_list.json").exists():
            return c
        if (c / "harness-kit" / "feature_list.json").exists():
            return c / "harness-kit"
    return Path(__file__).resolve().parent.parent


KIT = find_kit()
PROGRESS = KIT / "progress"
HANDOFF = PROGRESS / ".handoff"
STATUS = ("done", "partial", "blocked")
NEXT = ("close", "back_to_tdd", "rerun", "widen_scope", "lead_decide", "human_decide")
EX_USAGE, EX_MISMATCH = 64, 65


def heavy_dir() -> Path:
    return Path(os.environ.get("HARNESS_HEAVY_STATE") or Path.home() / ".local/state/harness-kit/heavy")


def threshold() -> float:
    try:
        m = re.search(r'^HARNESS_MUTATION_THRESHOLD="?([0-9.]+)', (KIT / "harness.config.sh").read_text(), re.M)
        return float(m.group(1)) if m else 100.0
    except (OSError, ValueError):
        return 100.0


def load_run(rid: str):
    try:
        return json.loads((heavy_dir() / "runs" / rid / "status.json").read_text())
    except (OSError, ValueError):
        return None


def result_line(log):
    try:
        for ln in reversed(Path(log).read_text(errors="replace").splitlines()):
            if "[harness] RESULT=" in ln:
                return ln[ln.index("[harness] RESULT="):].strip()
    except (OSError, TypeError):
        pass
    return None


def cmd_handoff(a) -> int:
    for val, ok, name in ((a.status, STATUS, "--status"), (a.next_action, NEXT, "--next-action")):
        if val not in ok:
            print(f"error: {name} invalido '{val}' (validos: {', '.join(ok)})", file=sys.stderr)
            return EX_USAGE
    if a.artifact:
        p = Path(a.artifact)
        if not any(c.exists() for c in ((p,) if p.is_absolute() else (Path.cwd() / p, KIT / p, KIT.parent / p))):
            print(f"error: --artifact no existe: {a.artifact}", file=sys.stderr)
            return EX_USAGE
    env = {"v": 1, "fase": a.fase, "feature": a.feature}
    if a.agent:
        env["agent"] = a.agent
    env.update(status=a.status, exit=a.exit, ts=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    for k, v in (("score_raw", a.score_raw), ("score_adj", a.score_adj), ("method", a.method),
                 ("killed", a.killed), ("lived", a.lived), ("not_covered", a.not_covered),
                 ("artifact", a.artifact)):
        if v is not None:
            env[k] = v
    if a.run:
        env["runs"] = a.run
    env["next_action"] = a.next_action
    if a.next_reason:
        env["next_reason"] = a.next_reason
    mismatch = []
    for rid in a.run or []:
        rec = load_run(rid)
        if not rec:
            continue
        rx = rec.get("exit")
        res = result_line(rec.get("log"))
        if res:
            env["run_result"] = res
        if rx is not None and rx != a.exit:
            mismatch.append(f"run {rid} exit={rx} != declarado {a.exit}")
        elif a.status == "done" and rx not in (None, 0):
            mismatch.append(f"status=done pero run {rid} exit={rx}")
    if mismatch:
        env["mismatch"] = "; ".join(mismatch)
    if a.score_raw is not None and a.status == "done" and a.score_raw < threshold():
        env["warning"] = f"score_raw bajo el umbral; PASS depende de {a.method or 'ajuste'}"
    HANDOFF.mkdir(parents=True, exist_ok=True)
    path = HANDOFF / f"{a.fase}-{a.feature}.json"
    tmp = HANDOFF / f".{path.name}.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(env, ensure_ascii=False, indent=1))
    os.replace(tmp, path)
    print(f"HANDOFF fase={a.fase} feature={a.feature} status={a.status} exit={a.exit} path={path}"
          + (f" mismatch={env['mismatch']}" if mismatch else ""))
    return EX_MISMATCH if mismatch else 0


def one_line(e: dict) -> str:
    parts = [f"{e.get('fase')}: status={e.get('status')} exit={e.get('exit')} next={e.get('next_action')}"]
    for k in ("score_raw", "score_adj", "method", "mismatch", "warning", "next_reason"):
        if k in e:
            parts.append(f"{k}={e[k]}")
    return " ".join(parts)


def cmd_show(a) -> int:
    p = HANDOFF / f"{a.fase}-{a.feature}.json"
    try:
        print(one_line(json.loads(p.read_text())))
    except (OSError, ValueError):
        print(f"sin sobre: {p}", file=sys.stderr)
        return 1
    return 0


def git_root(d: Path):
    try:
        return subprocess.run(["git", "-C", str(d), "rev-parse", "--show-toplevel"],
                              capture_output=True, text=True, timeout=10).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def cmd_state(a) -> int:
    out = {"feature": None, "status": None, "escenarios": None, "sobres": [], "suite": [], "runs": [], "init": None}
    try:
        feats = json.loads((KIT / "feature_list.json").read_text()).get("features", [])
    except (OSError, ValueError):
        feats = []
    f = next((x for x in feats if x.get("status") == "in_progress"), None) or \
        next((x for x in feats if x.get("status") == "pending"), None)
    if f:
        out["feature"], out["status"] = f.get("name"), f.get("status")
        feat = KIT / "features" / f"{f['name']}.feature"
        out["escenarios"] = ("existe; aprobación: ver progress/current.md" if feat.exists() else "no existe")
        for p in sorted(HANDOFF.glob(f"*-{f['name']}.json")):
            try:
                out["sobres"].append(json.loads(p.read_text()))
            except (OSError, ValueError):
                pass
    out["suite"] = [n for n in (".suite-pendiente", ".suite-verde") if (PROGRESS / n).exists()]
    roots = {str(KIT), git_root(KIT)}
    for p in (heavy_dir() / "runs").glob("*/status.json"):
        try:
            r = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if r.get("state") in ("queued", "running") and (r.get("project") in roots):
            out["runs"].append({k: r.get(k) for k in ("id", "state", "class", "label")})
    out["init"] = result_line(PROGRESS / ".init-last.log")
    if a.json:
        print(json.dumps(out, ensure_ascii=False))
        return 0
    print(f"feature: {out['feature'] or '(ninguna)'} [{out['status']}]")
    if f:
        print(f"escenarios: {out['escenarios']}")
    for e in out["sobres"]:
        print(f"sobre {one_line(e)}")
    print(f"suite: {', '.join(out['suite']) or 'sin marcas'}")
    for r in out["runs"]:
        print(f"run activa: {r['id']} {r['state']} class={r['class']} {r.get('label') or ''}")
    print(f"init: {out['init'] or 'sin RESULT'}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="harness.sh")
    sub = ap.add_subparsers(dest="cmd", required=True)
    h = sub.add_parser("handoff")
    h.add_argument("--fase", required=True)
    h.add_argument("--feature", required=True)
    h.add_argument("--status", required=True)
    h.add_argument("--exit", type=int, required=True)
    h.add_argument("--score-raw", type=float)
    h.add_argument("--score-adj", type=float)
    h.add_argument("--method")
    h.add_argument("--killed", type=int)
    h.add_argument("--lived", type=int)
    h.add_argument("--not-covered", type=int)
    h.add_argument("--artifact")
    h.add_argument("--run", action="append")
    h.add_argument("--next-action", required=True)
    h.add_argument("--next-reason")
    h.add_argument("--agent")
    h.set_defaults(fn=cmd_handoff)
    s = sub.add_parser("state")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_state)
    w = sub.add_parser("handoff-show")
    w.add_argument("fase")
    w.add_argument("feature")
    w.set_defaults(fn=cmd_show)
    try:
        a = ap.parse_args()
    except SystemExit as e:
        return EX_USAGE if e.code not in (0, None) else 0
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
