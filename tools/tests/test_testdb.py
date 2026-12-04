"""Tests de integración de tools/testdb.py (R3.1, Fase 3).

Usan un contenedor real con nombre y puerto propios (no tocan harness-pg16).
Se saltean si no hay Docker o la imagen de Postgres 16. Son lentos (~20 s):
el contenedor se levanta una vez por clase.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
TDB = KIT / "tools" / "testdb.py"
NAME = f"harness-pg16-unittest-{os.getpid()}"


def docker_ok() -> bool:
    if not shutil.which("docker"):
        return False
    r = subprocess.run(["docker", "image", "inspect", "localhost:5000/postgres:16"], capture_output=True)
    return r.returncode == 0


@unittest.skipUnless(docker_ok(), "sin docker o sin la imagen localhost:5000/postgres:16")
class TestdbTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="tdb-"))
        cls.env = dict(os.environ, HARNESS_TESTDB_STATE_DIR=str(cls.tmp / "state"),
                       HARNESS_TESTDB_CONTAINER_NAME=NAME, HARNESS_TESTDB_PORT_BASE="57400",
                       HARNESS_TESTDB_MEM="1g", XDG_RUNTIME_DIR=str(cls.tmp))
        cls.env.pop("HARNESS_HEAVY_RUN_ID", None)
        for p in ("a", "b"):
            d = cls.tmp / p
            d.mkdir()
            subprocess.run(["git", "init", "-q"], cwd=d, check=True)
        r = cls.tdb("up")
        assert r.returncode == 0, r.stderr

    @classmethod
    def tearDownClass(cls):
        subprocess.run(["docker", "rm", "-f", NAME], capture_output=True)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def tdb(cls, *args, cwd=None):
        return subprocess.run([sys.executable, str(TDB), *args], cwd=cwd or cls.tmp, env=cls.env,
                              capture_output=True, text=True, timeout=180)

    def acquire(self, proj, pid):
        r = self.tdb("acquire", "--format", "json", "--pid", str(pid), cwd=self.tmp / proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def q(self, env, db, sql):
        return subprocess.run(["docker", "exec", "-e", f"PGPASSWORD={env['PGPASSWORD']}", NAME, "psql",
                               "-h", "127.0.0.1", "-U", env["PGUSER"], "-d", db, "-Atc", sql],
                              capture_output=True, text=True)

    def sleeper(self):
        p = subprocess.Popen(["sleep", "120"])
        self.addCleanup(lambda: (p.kill(), p.wait()))
        return p

    def test_aislamiento_entre_proyectos_y_privilegios(self):
        a = self.acquire("a", self.sleeper().pid)
        b = self.acquire("b", self.sleeper().pid)
        self.assertEqual(self.q(a, a["PGDATABASE"], "select 1").stdout.strip(), "1")
        self.assertIn("CONNECT privilege", self.q(a, b["PGDATABASE"], "select 1").stderr)
        self.assertIn("CREATEROLE", self.q(a, a["PGDATABASE"], "create role x").stderr)
        # una base creada por su cuenta queda cerrada al otro proyecto tras el barrido
        self.assertEqual(self.q(a, "postgres", "create database t_propia_a").returncode, 0)
        self.acquire("b", self.sleeper().pid)
        self.assertIn("CONNECT privilege", self.q(b, "t_propia_a", "select 1").stderr)
        self.assertEqual(self.q(a, "t_propia_a", "select 1").returncode, 0)

    def test_exec_libera_al_terminar_y_devuelve_el_exit(self):
        r = self.tdb("exec", "--", "bash", "-c", 'echo "DB=$PGDATABASE"; exit 3', cwd=self.tmp / "a")
        self.assertEqual(r.returncode, 3, r.stderr)
        db = r.stdout.split("DB=")[1].strip()
        st = json.loads(self.tdb("status", "--json").stdout)
        self.assertFalse(any(db in (l["dbs"] or []) for l in st["leases"]))

    def test_gc_borra_solo_leases_muertos(self):
        vivo = self.sleeper()
        muerto = self.sleeper()
        lv = self.acquire("a", vivo.pid)
        lm = self.acquire("a", muerto.pid)
        muerto.kill()
        muerto.wait()
        r = self.tdb("gc")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(lm["HARNESS_TESTDB_LEASE"], r.stdout)
        self.assertNotIn(lv["HARNESS_TESTDB_LEASE"], r.stdout)
        who = self.tdb("who", lv["PGDATABASE"]).stdout
        self.assertIn("VIVO", who)

    def test_zz_restart_sobre_tmpfs_se_detecta_como_servidor_perdido(self):
        l = self.acquire("a", self.sleeper().pid)
        subprocess.run(["docker", "restart", NAME], capture_output=True, check=True)
        r = self.tdb("up")
        self.assertEqual(r.returncode, 0, r.stderr)
        st = json.loads(self.tdb("status", "--json").stdout)
        mine = [x for x in st["leases"] if x["id"] == l["HARNESS_TESTDB_LEASE"]][0]
        self.assertEqual((mine["alive"], mine["why"]), (False, "epoch"))
        self.assertIn("server_lost", self.tdb("log", "--tail", "5").stdout)


if __name__ == "__main__":
    unittest.main()
