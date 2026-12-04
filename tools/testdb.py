#!/usr/bin/env python3
"""testdb.py — Un Postgres de test compartido por máquina (v1).

POR QUE EXISTE: cada proyecto levantaba su propio Postgres de test (uno por
TestMain, uno por función de test, uno por archivo). En el cuelgue del
2026-12-04 fueron ~177 contenedores en 17 min, escribiendo 130–670 MB cada uno a
disco. Con un solo servidor en RAM, la escritura de Postgres a disco es ~0 y los
tests no pagan el arranque de un contenedor. Plan: docs/plan-testdb-compartido.md
(diseño) y docs/plan-recursos-integrado.md (alcance v1: R3.1).

Comandos (vía tools/testdb.sh o `harness-testdb`):

  up | down [--force] | status [--json]
  acquire [--worker N] [--purpose T] [--template auto|none] [--format env|json] [--pid PID]
  release LEASE
  exec [--worker N] [--purpose T] [--env-map A=B]… -- CMD…   lease + corre + libera
  who OBJETO            quién creó/tiene una base o un rol, y si está vivo
  log [--object O] [--since ISO] [--tail N]
  gc [--dry-run] [--run RUN_ID]

Diseño v1 (recortado a propósito):
- Un contenedor `harness-pg16` (labels harness.testdb=1, major, epoch), PGDATA en
  tmpfs, fsync=off, `--memory 3g`. Se levanta a demanda con flock; nunca hay
  fallback a un contenedor dedicado (P2-D3): si no levanta, falla claro.
- Cada uso pide un LEASE = un rol `tl_<lease>` (LOGIN CREATEDB, SIN CREATEROLE,
  miembro de `tp_<proyecto>`) y una base `t_<proyecto>_<run>_w<N>_<seq>` cuyo
  dueño es ese rol. Atribución exacta por dueño (P2-D8): `who` y `gc` no
  adivinan. Un proyecto no se puede conectar a la base de otro (REVOKE CONNECT).
- Vida del lease: pid + starttime del dueño, epoch del servidor y TTL. `gc` solo
  borra lo de leases muertos y sin conexiones. Nunca toca un lease vivo.
- Todo evento va a audit.jsonl (en disco: sobrevive al servidor en RAM).

Solo biblioteca estándar: habla con Postgres por `docker exec … psql`.
Exit codes: 0 ok; 1 error; 64 uso; 69 servidor/docker no disponible.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import glob
import json
import os
import random
import re
import secrets
import shutil
import string
import subprocess
import sys
import time
from pathlib import Path

EX_USAGE = 64
EX_UNAVAILABLE = 69


def cfg(name: str, default: str) -> str:
    return os.environ.get(name) or default


MAJOR = cfg("HARNESS_TESTDB_PG", "16")
CONTAINER = cfg("HARNESS_TESTDB_CONTAINER_NAME", f"harness-pg{MAJOR}")


def state_dir() -> Path:
    p = Path(cfg("HARNESS_TESTDB_STATE_DIR", str(Path.home() / ".local/state/harness-kit/testdb")))
    (p / "leases").mkdir(parents=True, exist_ok=True)
    return p


def lock_path(name: str) -> Path:
    base = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/harness-testdb-{os.getuid()}") / "harness-testdb"
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    return base / f"{name}.lock"


class Lock:
    def __init__(self, name: str):
        self.path = lock_path(name)

    def __enter__(self):
        self.fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(self.fd, fcntl.LOCK_EX)
        return self

    def __exit__(self, *_):
        fcntl.flock(self.fd, fcntl.LOCK_UN)
        os.close(self.fd)


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def die(msg: str, code: int = 1):
    print(f"[testdb] {msg}", file=sys.stderr)
    sys.exit(code)


# ── auditoría ───────────────────────────────────────────────────────────
def audit(event: str, **kw) -> None:
    path = state_dir() / "audit.jsonl"
    rec = {"ts": now_iso(), "event": event, "server": f"pg{MAJOR}", **kw}
    with Lock("audit"):
        try:
            if path.exists() and path.stat().st_size > int(cfg("HARNESS_TESTDB_LOG_MAX_BYTES", str(10 << 20))):
                for i in (2, 1):
                    old = path.with_suffix(f".jsonl.{i}")
                    if old.exists():
                        old.rename(path.with_suffix(f".jsonl.{i + 1}"))
                path.rename(path.with_suffix(".jsonl.1"))
        except OSError:
            pass
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, (json.dumps(rec, ensure_ascii=False) + "\n").encode())
        finally:
            os.close(fd)


# ── identidad del proyecto ──────────────────────────────────────────────
def git(*args: str, cwd: str | None = None) -> str:
    try:
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=5)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def project_identity(cwd: str | None = None) -> dict:
    """slug = nombre del repo + sha1(git-common-dir)[:6]: el mismo en todos los
    worktrees de un repo, distinto entre repos con el mismo nombre."""
    cwd = cwd or os.getcwd()
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=cwd)
    top = git("rev-parse", "--show-toplevel", cwd=cwd) or cwd
    key = common or os.path.realpath(top)
    base = os.path.basename(os.path.dirname(common)) if common.endswith("/.git") else os.path.basename(top)
    clean = re.sub(r"[^a-z0-9]", "", base.lower())[:12] or "proj"
    slug = f"{clean}_{hashlib.sha1(key.encode()).hexdigest()[:6]}"
    return {"slug": slug, "project": top, "branch": git("rev-parse", "--abbrev-ref", "HEAD", cwd=cwd),
            "head": git("rev-parse", "--short", "HEAD", cwd=cwd)}


def ident(s: str) -> str:
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", s):
        raise ValueError(f"identificador inválido: {s!r}")
    return s


def lit(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


# ── docker / psql ───────────────────────────────────────────────────────
def docker(*args: str, check: bool = False, timeout: int = 60, input_: str | None = None) -> subprocess.CompletedProcess:
    exe = cfg("HARNESS_TESTDB_DOCKER", "docker")
    try:
        r = subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout, input=input_)
    except FileNotFoundError:
        die("docker no está instalado. testdb necesita Docker (no hay fallback: ver P2-D3).", EX_UNAVAILABLE)
    if check and r.returncode != 0:
        die(f"docker {' '.join(args[:2])} falló: {r.stderr.strip()[:500]}", EX_UNAVAILABLE)
    return r


def psql(sql: str, db: str = "postgres", check: bool = True) -> str:
    r = docker("exec", "-i", CONTAINER, "psql", "-U", "postgres", "-d", db, "-v", "ON_ERROR_STOP=1",
               "-qAtX", input_=sql, timeout=300)
    if check and r.returncode != 0:
        raise RuntimeError(r.stderr.strip())
    return r.stdout.strip()


def cluster_epoch() -> str | None:
    """La epoch vive DENTRO del cluster (comentario de la base postgres). Con
    PGDATA en tmpfs, un `docker restart` borra todo pero conserva los labels del
    contenedor: solo el comentario delata que el servidor se perdió."""
    c = psql("SELECT shobj_description(oid,'pg_database') FROM pg_database WHERE datname='postgres'", check=False)
    m = re.search(r"harness_epoch=(\w+)", c or "")
    return m.group(1) if m else None


def stamp_epoch(epoch: str) -> None:
    psql(f"COMMENT ON DATABASE postgres IS {lit('harness_epoch=' + epoch)};")


def container_info() -> dict | None:
    r = docker("inspect", CONTAINER)
    if r.returncode != 0:
        return None
    try:
        info = json.loads(r.stdout)[0]
    except (ValueError, IndexError):
        return None
    return {"running": info["State"]["Running"], "epoch": info["Config"]["Labels"].get("harness.epoch"),
            "health": (info["State"].get("Health") or {}).get("Status")}


def port() -> int:
    return int(cfg("HARNESS_TESTDB_PORT_BASE", "55400")) + int(MAJOR)


def server_args(epoch: str) -> list[str]:
    image = f"{cfg('HARNESS_TESTDB_IMAGE_PREFIX', 'localhost:5000/postgres')}:{MAJOR}"
    pgdata = "/var/lib/postgresql/data" if int(MAJOR) < 18 else "/var/lib/postgresql"
    storage = cfg("HARNESS_TESTDB_STORAGE", "tmpfs")
    pw = admin_password()
    args = ["run", "-d", "--name", CONTAINER, "--restart=no",
            "--label", "harness.testdb=1", "--label", f"harness.major={MAJOR}", "--label", f"harness.epoch={epoch}",
            "-p", f"127.0.0.1:{port()}:5432",
            "--memory", cfg("HARNESS_TESTDB_MEM", "3g"), "--memory-swap", cfg("HARNESS_TESTDB_MEM", "3g"),
            "--cpus", cfg("HARNESS_TESTDB_CPUS", "2"), "--shm-size", "256m", "--pids-limit", "1024",
            "-e", f"POSTGRES_PASSWORD={pw}", "-e", "POSTGRES_INITDB_ARGS=--no-sync",
            "--health-cmd", "pg_isready -U postgres", "--health-interval", "1s", "--health-retries", "60"]
    if storage == "tmpfs":
        args += ["--tmpfs", f"{pgdata}:rw,size={cfg('HARNESS_TESTDB_TMPFS_SIZE', '2g')},uid=999,gid=999"]
    args += [image, "-c", "fsync=off", "-c", "synchronous_commit=off", "-c", "full_page_writes=off",
             "-c", "wal_level=minimal", "-c", "max_wal_senders=0",
             "-c", f"max_connections={cfg('HARNESS_TESTDB_MAX_CONNECTIONS', '300')}",
             "-c", f"shared_buffers={cfg('HARNESS_TESTDB_SHARED_BUFFERS', '256MB')}",
             "-c", "work_mem=4MB", "-c", "jit=off", "-c", "log_statement=ddl",
             "-c", "log_line_prefix=%m [%p] %u@%d %a "]
    return args


def admin_password() -> str:
    p = state_dir() / "admin.pass"
    if not p.exists():
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.write(fd, secrets.token_urlsafe(24).encode())
        os.close(fd)
    return p.read_text().strip()


def ensure_up() -> str:
    """Levanta el servidor si hace falta y devuelve la epoch vigente."""
    with Lock(f"pg{MAJOR}"):
        info = container_info()
        epoch_file = state_dir() / f"epoch.pg{MAJOR}"
        known = epoch_file.read_text().strip() if epoch_file.exists() else None
        if info and info["running"] and info["health"] == "healthy":
            inside = cluster_epoch()
            if inside is None:  # reiniciado sobre tmpfs: datos perdidos
                inside = "".join(random.choices(string.ascii_lowercase + string.digits, k=8))
                stamp_epoch(inside)
                audit("server_lost", old_epoch=known, epoch=inside, reason="cluster_vacio")
            elif known and inside != known:
                audit("server_lost", old_epoch=known, epoch=inside)
            epoch_file.write_text(inside)
            return inside
        if info:  # existe pero no está sano: es un servidor perdido (OOM, restart)
            if known:
                audit("server_lost", old_epoch=known, reason="no_running")
            docker("rm", "-f", CONTAINER)
        epoch = "".join(random.choices(string.ascii_lowercase + string.digits, k=8))
        docker(*server_args(epoch), check=True, timeout=120)
        for _ in range(120):
            i = container_info()
            if i and i["health"] == "healthy":
                break
            if i and not i["running"]:
                logs = docker("logs", "--tail", "20", CONTAINER).stderr
                die(f"el servidor {CONTAINER} no arrancó:\n{logs}", EX_UNAVAILABLE)
            time.sleep(0.5)
        else:
            die(f"el servidor {CONTAINER} no quedó sano en 60 s (testdb.sh status)", EX_UNAVAILABLE)
        stamp_epoch(epoch)
        epoch_file.write_text(epoch)
        audit("server_up", epoch=epoch, port=port())
        return epoch


# ── leases ──────────────────────────────────────────────────────────────
def proc_starttime(pid: int) -> str | None:
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError):
        return None


def lease_path(lid: str) -> Path:
    return state_dir() / "leases" / f"{lid}.json"


def all_leases() -> list[dict]:
    out = []
    for p in (state_dir() / "leases").glob("*.json"):
        try:
            out.append(json.loads(p.read_text()))
        except (OSError, ValueError):
            pass
    return out


def lease_alive(l: dict, epoch: str | None) -> tuple[bool, str]:
    if epoch is not None and l.get("epoch") != epoch:
        return False, "epoch"
    if time.time() - l.get("created_ts", 0) > int(cfg("HARNESS_TESTDB_LEASE_TTL", "21600")):
        return False, "ttl"
    st = proc_starttime(l.get("pid", 0))
    if st is None or (l.get("pid_start") and st != l["pid_start"]):
        return False, "pid"
    return True, "vivo"


def current_epoch() -> str | None:
    info = container_info()
    if not (info and info["running"]):
        return None
    return cluster_epoch()


def ensure_project_role(slug: str) -> str:
    role = ident(f"tp_{slug}")
    psql(f"DO $$BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname={lit(role)}) "
         f"THEN CREATE ROLE {role} NOLOGIN; END IF; END$$;")
    for r in cfg("HARNESS_TESTDB_ROLES", "").split():
        ensure_fixed_role(ident(r), slug)
        psql(f"GRANT {r} TO {role};")
    return role


def ensure_fixed_role(name: str, slug: str) -> None:
    """Roles de aplicación con nombre fijo (mcp_app, archivo_app): se crean una
    vez y quedan registrados a nombre del proyecto. Otro proyecto que declara el
    mismo nombre es un error, salvo que figure en HARNESS_TESTDB_SHARED_ROLES."""
    reg_path = state_dir() / "roles.json"
    with Lock("roles"):
        reg = json.loads(reg_path.read_text()) if reg_path.exists() else {}
        owner = reg.get(name)
        shared = name in cfg("HARNESS_TESTDB_SHARED_ROLES", "").split()
        if owner and owner != slug and not shared:
            audit("denied", object=name, kind="role", project=slug, owner=owner)
            die(f"el rol {name} ya lo declaró el proyecto {owner}. Si es compartido, "
                "agregalo a HARNESS_TESTDB_SHARED_ROLES en los dos proyectos.", 1)
        psql(f"DO $$BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname={lit(name)}) "
             f"THEN CREATE ROLE {name} NOLOGIN; END IF; END$$;")
        if not owner:
            reg[name] = slug
            reg_path.write_text(json.dumps(reg, indent=1))
            audit("role_ensure", object=name, kind="role", project=slug)


def template_for(slug: str, lease_role: str, lid: str) -> str | None:
    """Plantilla migrada: el nombre lleva el hash de las migraciones. Si cambia
    una migración, cambia el hash y se construye otra. Nunca se clona una a
    medio hacer (se construye con otro nombre y se renombra)."""
    inputs = cfg("HARNESS_TESTDB_TEMPLATE_INPUTS", "").split()
    cmd = cfg("HARNESS_TESTDB_TEMPLATE_CMD", "")
    if not inputs and not cmd:
        return None
    h = hashlib.sha256()
    for pat in inputs:
        for f in sorted(glob.glob(pat, recursive=True)):
            h.update(f.encode())
            h.update(Path(f).read_bytes())
    h.update(cmd.encode())
    h.update(cfg("HARNESS_TESTDB_ROLES", "").encode())
    h.update(MAJOR.encode())
    name = ident(f"tpl_{slug}_{h.hexdigest()[:12]}_pg{MAJOR}"[:63])
    with Lock(f"tpl_{slug}"):
        if psql(f"SELECT 1 FROM pg_database WHERE datname={lit(name)}"):
            audit("template_hit", object=name, kind="database", lease=lid)
            return name
        building = ident(f"tplb_{slug}_{os.getpid()}"[:63])
        psql(f"DROP DATABASE IF EXISTS {building};")
        psql(f"CREATE DATABASE {building} OWNER {lease_role};")
        if cmd:
            env = dict(os.environ, **conn_env(lease_role, lease_password(lid), building))
            r = subprocess.run(["bash", "-c", cmd], env=env)
            if r.returncode != 0:
                psql(f"DROP DATABASE IF EXISTS {building} WITH (FORCE);")
                die(f"HARNESS_TESTDB_TEMPLATE_CMD falló (exit {r.returncode}); no se crea plantilla", 1)
        proj_role = f"tp_{slug}"
        psql(f"REASSIGN OWNED BY {lease_role} TO {proj_role};", db=building)
        psql(f"ALTER DATABASE {building} OWNER TO {proj_role};")
        psql(f"ALTER DATABASE {building} RENAME TO {name};")
        psql(f"ALTER DATABASE {name} WITH IS_TEMPLATE true ALLOW_CONNECTIONS false;")
        audit("template_build", object=name, kind="database", lease=lid)
        keep = int(cfg("HARNESS_TESTDB_TEMPLATE_KEEP", "2"))
        olds = psql(f"SELECT datname FROM pg_database WHERE datname LIKE {lit(f'tpl_{slug}_%')} "
                    f"AND datname <> {lit(name)} ORDER BY oid DESC").split()
        for old in olds[keep - 1:]:
            psql(f"ALTER DATABASE {ident(old)} WITH IS_TEMPLATE false;")
            psql(f"DROP DATABASE IF EXISTS {ident(old)} WITH (FORCE);")
            audit("template_drop", object=old, kind="database")
        return name


def lease_password(lid: str) -> str:
    return json.loads(lease_path(lid).read_text())["password"]


def conn_env(role: str, password: str, db: str) -> dict:
    url = f"postgresql://{role}:{password}@127.0.0.1:{port()}/{db}"
    return {"DATABASE_URL": url, "PGHOST": "127.0.0.1", "PGPORT": str(port()), "PGUSER": role,
            "PGPASSWORD": password, "PGDATABASE": db}


def acquire(worker: int, purpose: str | None, template: str, owner_pid: int) -> dict:
    epoch = ensure_up()
    idn = project_identity()
    slug = idn["slug"]
    run = os.environ.get("HARNESS_HEAVY_RUN_ID") or "".join(random.choices(string.ascii_lowercase + string.digits, k=6))
    run = re.sub(r"[^a-z0-9]", "", run.lower())[:6] or "r"
    lid = f"{run}w{worker}{''.join(random.choices(string.ascii_lowercase + string.digits, k=4))}"
    role = ident(f"tl_{lid}")
    pw = secrets.token_urlsafe(18)
    lease = {"id": lid, "role": role, "password": pw, "epoch": epoch, "slug": slug, **idn,
             "run_id": os.environ.get("HARNESS_HEAVY_RUN_ID"), "worker": worker, "purpose": purpose,
             "pid": owner_pid, "pid_start": proc_starttime(owner_pid),
             "created": now_iso(), "created_ts": time.time(), "dbs": [],
             "agent": os.environ.get("HARNESS_AGENT"), "session": os.environ.get("CLAUDE_SESSION_ID")}
    fd = os.open(lease_path(lid), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.write(fd, json.dumps(lease, indent=1).encode())
    os.close(fd)
    proj_role = ensure_project_role(slug)
    secure_lease_dbs()
    limit = int(cfg("HARNESS_TESTDB_LEASE_CONN_LIMIT", "20"))
    psql(f"CREATE ROLE {role} LOGIN CREATEDB NOCREATEROLE NOSUPERUSER CONNECTION LIMIT {limit} "
         f"PASSWORD {lit(pw)} IN ROLE {proj_role};\n"
         f"ALTER ROLE {role} SET statement_timeout = {lit(cfg('HARNESS_TESTDB_STATEMENT_TIMEOUT', '300s'))};\n"
         f"ALTER ROLE {role} SET idle_in_transaction_session_timeout = "
         f"{lit(cfg('HARNESS_TESTDB_IDLE_TX_TIMEOUT', '900s'))};")
    tpl = template_for(slug, role, lid) if template == "auto" else None
    seq = len([d for d in psql(f"SELECT datname FROM pg_database WHERE datname LIKE {lit(f't_{slug}_%')}").split()])
    db = ident(f"t_{slug}_{run}_w{worker}_{seq:03d}"[:63])
    psql(f"CREATE DATABASE {db} OWNER {role}" + (f" TEMPLATE {tpl} STRATEGY wal_log" if tpl else "") + ";")
    meta = {k: lease[k] for k in ("id", "project", "run_id", "worker", "pid", "session", "created", "purpose")}
    psql(f"REVOKE CONNECT, TEMPORARY ON DATABASE {db} FROM PUBLIC;\n"
         f"GRANT CONNECT, TEMPORARY ON DATABASE {db} TO {proj_role};\n"
         f"COMMENT ON DATABASE {db} IS {lit(json.dumps(meta))};")
    if tpl:  # las tablas de la plantilla son de tp_<slug>; el lease opera por membresía
        psql(f"GRANT ALL ON SCHEMA public TO {role};", db=db)
    lease["dbs"].append(db)
    lease["template"] = tpl
    lease_path(lid).write_text(json.dumps(lease, indent=1))
    audit("acquire", object=db, kind="database", lease=lid, project=idn["project"], branch=idn["branch"],
          head=idn["head"], run_id=lease["run_id"], worker=worker, pid=owner_pid, purpose=purpose,
          epoch=epoch, template=tpl)
    return lease


def secure_lease_dbs() -> int:
    """Las bases que el código de un proyecto crea por su cuenta (con
    HARNESS_TESTDB_ADMIN_URL) nacen con CONNECT para PUBLIC: Postgres no tiene
    privilegios por defecto para bases. Se cierran acá: solo el proyecto dueño
    (tp_<slug> del rol del lease) puede conectarse. Corre en cada acquire y gc."""
    rows = psql("""SELECT d.datname, (SELECT g.rolname FROM pg_auth_members m JOIN pg_roles g ON g.oid=m.roleid
                     WHERE m.member=r.oid AND g.rolname LIKE 'tp\\_%' LIMIT 1)
                   FROM pg_database d JOIN pg_roles r ON r.oid=d.datdba
                   WHERE r.rolname LIKE 'tl\\_%'
                     AND (d.datacl IS NULL OR d.datacl::text ~ '(^|[{,])=[^,}]*c')""", check=False)
    n = 0
    for line in rows.splitlines():
        db, _, proj = line.partition("|")
        if not proj:
            continue
        psql(f"REVOKE CONNECT, TEMPORARY ON DATABASE {ident(db)} FROM PUBLIC;\n"
             f"GRANT CONNECT, TEMPORARY ON DATABASE {ident(db)} TO {ident(proj)};", check=False)
        audit("secure", object=db, kind="database", project_role=proj)
        n += 1
    return n


def release(lid: str, reason: str = "release") -> None:
    try:
        lease = json.loads(lease_path(lid).read_text())
    except (OSError, ValueError):
        die(f"lease {lid} no existe", EX_USAGE)
    drop_lease(lease, reason)


def drop_lease(lease: dict, event: str) -> None:
    role = lease["role"]
    if current_epoch() == lease.get("epoch"):
        dbs = psql(f"SELECT d.datname FROM pg_database d JOIN pg_roles r ON r.oid=d.datdba "
                   f"WHERE r.rolname={lit(role)}", check=False).split()
        for db in dbs:
            psql(f"DROP DATABASE IF EXISTS {ident(db)} WITH (FORCE);", check=False)
            audit("drop" if event == "release" else "gc_drop", object=db, kind="database", lease=lease["id"])
        psql(f"DROP OWNED BY {role};", check=False)
        psql(f"DROP ROLE IF EXISTS {role};", check=False)
    lease_path(lease["id"]).unlink(missing_ok=True)
    audit(event, lease=lease["id"], object=role, kind="role", project=lease.get("project"))


# ── comandos ────────────────────────────────────────────────────────────
def emit_env(lease: dict, fmt: str) -> None:
    db = lease["dbs"][0]
    env = conn_env(lease["role"], lease["password"], db)
    env.update(HARNESS_TESTDB_ADMIN_URL=f"postgresql://{lease['role']}:{lease['password']}@127.0.0.1:{port()}/postgres",
               HARNESS_TESTDB_CONTAINER=CONTAINER, HARNESS_TESTDB_LEASE=lease["id"],
               HARNESS_TESTDB_PREFIX=f"t_{lease['slug']}_",
               PGAPPNAME=f"{lease['slug']}/{lease.get('run_id') or '-'}/{lease['worker']}")
    if fmt == "json":
        print(json.dumps(env))
    elif fmt == "dsn":
        print(env["DATABASE_URL"])
    else:
        for k, v in env.items():
            print(f"export {k}={lit(v)}")


def cmd_up(_a) -> int:
    print(f"[testdb] {CONTAINER} arriba, epoch={ensure_up()}, puerto 127.0.0.1:{port()}")
    return 0


def cmd_down(a) -> int:
    epoch = current_epoch()
    live = [l for l in all_leases() if lease_alive(l, epoch)[0]]
    if live and not a.force:
        die(f"hay {len(live)} leases vivos ({', '.join(l['id'] for l in live)}); usá --force", 1)
    docker("rm", "-f", CONTAINER)
    audit("server_down", epoch=epoch, forced=bool(a.force))
    print(f"[testdb] {CONTAINER} detenido")
    return 0


def cmd_status(a) -> int:
    info = container_info()
    epoch = current_epoch() if info and info["running"] else None
    if info:
        info["epoch"] = epoch or info["epoch"]
    leases = []
    for l in all_leases():
        alive, why = lease_alive(l, epoch)
        leases.append({"id": l["id"], "project": l.get("project"), "worker": l.get("worker"),
                       "dbs": l.get("dbs"), "alive": alive, "why": why, "created": l.get("created")})
    if a.json:
        print(json.dumps({"container": CONTAINER, "info": info, "port": port(), "leases": leases}))
        return 0
    if not info:
        print(f"[testdb] {CONTAINER}: no existe (se levanta solo en el próximo acquire/exec)")
    else:
        print(f"[testdb] {CONTAINER}: {'arriba' if info['running'] else 'detenido'} "
              f"health={info['health']} epoch={info['epoch']} puerto=127.0.0.1:{port()}")
    for l in leases:
        print(f"  lease {l['id']} {'VIVO' if l['alive'] else 'muerto(' + l['why'] + ')'} "
              f"w{l['worker']} {l['project']} {' '.join(l['dbs'] or [])}")
    return 0


def cmd_acquire(a) -> int:
    lease = acquire(a.worker, a.purpose, a.template, a.pid or os.getppid())
    emit_env(lease, a.format)
    return 0


def cmd_release(a) -> int:
    release(a.lease)
    return 0


def cmd_exec(a) -> int:
    lease = acquire(a.worker, a.purpose, a.template, os.getpid())
    db = lease["dbs"][0]
    env = dict(os.environ, **conn_env(lease["role"], lease["password"], db))
    env.update(HARNESS_TESTDB_ADMIN_URL=f"postgresql://{lease['role']}:{lease['password']}@127.0.0.1:{port()}/postgres",
               HARNESS_TESTDB_LEASE=lease["id"], HARNESS_TESTDB_CONTAINER=CONTAINER,
               HARNESS_TESTDB_PREFIX=f"t_{lease['slug']}_",
               PGAPPNAME=f"{lease['slug']}/{lease.get('run_id') or '-'}/{lease['worker']}")
    for m in a.env_map or []:
        dst, _, src = m.partition("=")
        if src in env:
            env[dst] = env[src]
    try:
        rc = subprocess.run(a.cmd, env=env).returncode
    finally:
        release(lease["id"])
    return rc


def cmd_who(a) -> int:
    obj = a.object
    epoch = current_epoch()
    owner = None
    if epoch:
        owner = psql(f"SELECT r.rolname FROM pg_database d JOIN pg_roles r ON r.oid=d.datdba "
                     f"WHERE d.datname={lit(obj)}", check=False) or (obj if obj.startswith("tl_") else None)
    lease = next((l for l in all_leases() if l["role"] == owner or obj in (l.get("dbs") or [])), None)
    print(f"objeto: {obj}")
    print(f"dueño: {owner or 'desconocido'}")
    if lease:
        alive, why = lease_alive(lease, epoch)
        print(f"lease: {lease['id']} {'VIVO' if alive else 'muerto(' + why + ')'} proyecto={lease.get('project')} "
              f"rama={lease.get('branch')} run={lease.get('run_id')} worker={lease.get('worker')} "
              f"pid={lease.get('pid')} creado={lease.get('created')} propósito={lease.get('purpose')}")
    elif owner and owner.startswith("tp_"):
        print("es una plantilla del proyecto (dueño tp_<proyecto>)")
    if epoch and owner:
        n = psql(f"SELECT count(*) FROM pg_stat_activity WHERE datname={lit(obj)} OR usename={lit(owner)}", check=False)
        print(f"conexiones activas: {n}")
    if epoch:
        c = psql(f"SELECT shobj_description(oid,'pg_database') FROM pg_database WHERE datname={lit(obj)}", check=False)
        if c:
            print(f"comentario: {c}")
    evs = [e for e in read_audit() if e.get("object") == obj or (lease and e.get("lease") == lease["id"])]
    for e in evs[-10:]:
        print(f"  {e['ts']} {e['event']} {e.get('object', '')} lease={e.get('lease', '')}")
    return 0


def read_audit() -> list[dict]:
    out = []
    p = state_dir() / "audit.jsonl"
    if p.exists():
        for line in p.read_text().splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def cmd_log(a) -> int:
    evs = read_audit()
    if a.object:
        evs = [e for e in evs if e.get("object") == a.object or e.get("lease") == a.object]
    if a.since:
        evs = [e for e in evs if e["ts"] >= a.since]
    for e in evs[-a.tail:]:
        rest = {k: v for k, v in e.items() if k not in ("ts", "event")}
        print(f"{e['ts']} {e['event']} " + " ".join(f"{k}={v}" for k, v in rest.items() if v not in (None, "")))
    return 0


def cmd_gc(a) -> int:
    epoch = current_epoch()
    if epoch and not a.dry_run:
        secure_lease_dbs()
    dead = []
    for l in all_leases():
        if a.run and l.get("run_id") != a.run:
            continue
        alive, why = lease_alive(l, epoch)
        if alive:
            continue
        if epoch == l.get("epoch"):
            n = psql(f"SELECT count(*) FROM pg_stat_activity WHERE usename={lit(l['role'])}", check=False)
            if n and n != "0":
                print(f"[testdb] {l['id']}: muerto pero con {n} conexiones; no se toca")
                continue
        dead.append((l, why))
    for l, why in dead:
        print(f"[testdb] {'borraría' if a.dry_run else 'borrando'} lease {l['id']} ({why}) {' '.join(l.get('dbs') or [])}")
        if not a.dry_run:
            drop_lease(l, "gc_drop" if why != "epoch" else "lease_lost")
    # Apagado por inactividad: sin leases vivos y sin actividad reciente.
    if not a.dry_run and epoch and not a.run:
        if not any(lease_alive(l, epoch)[0] for l in all_leases()):
            last = max((e["ts"] for e in read_audit() if e["event"] in ("acquire", "release", "server_up")), default="")
            idle = int(cfg("HARNESS_TESTDB_IDLE_STOP", "1800"))
            if last and time.time() - time.mktime(time.strptime(last[:19], "%Y-%m-%dT%H:%M:%S")) > idle:
                docker("rm", "-f", CONTAINER)
                audit("server_down", epoch=epoch, reason="idle")
                print(f"[testdb] {CONTAINER} apagado por inactividad")
    print(f"[testdb] gc: {len(dead)} leases muertos {'(dry-run)' if a.dry_run else 'borrados'}")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="testdb", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="op", required=True)
    sub.add_parser("up")
    sub.add_parser("down").add_argument("--force", action="store_true")
    sub.add_parser("status").add_argument("--json", action="store_true")
    for name in ("acquire", "exec"):
        p = sub.add_parser(name)
        p.add_argument("--worker", type=int, default=0)
        p.add_argument("--purpose")
        p.add_argument("--template", choices=("auto", "none"), default="auto")
        if name == "acquire":
            p.add_argument("--format", choices=("env", "json", "dsn"), default="env")
            p.add_argument("--pid", type=int)
        else:
            p.add_argument("--env-map", action="append")
            p.add_argument("cmd", nargs=argparse.REMAINDER)
    sub.add_parser("release").add_argument("lease")
    sub.add_parser("who").add_argument("object")
    p = sub.add_parser("log")
    p.add_argument("--object")
    p.add_argument("--since")
    p.add_argument("--tail", type=int, default=50)
    p = sub.add_parser("gc")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--run")
    a = ap.parse_args(argv)
    if a.op == "exec":
        if a.cmd and a.cmd[0] == "--":
            a.cmd = a.cmd[1:]
        if not a.cmd:
            die("falta el comando después de --", EX_USAGE)
    try:
        return {"up": cmd_up, "down": cmd_down, "status": cmd_status, "acquire": cmd_acquire,
                "release": cmd_release, "exec": cmd_exec, "who": cmd_who, "log": cmd_log, "gc": cmd_gc}[a.op](a)
    except RuntimeError as e:
        die(f"Postgres respondió error: {e}", 1)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
