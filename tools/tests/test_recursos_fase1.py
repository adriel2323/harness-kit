"""Tests de integración de la Fase 1 (docs/plan-recursos-integrado.md, R1.3):
los wrappers del kit conectados al turno de tools/heavy_gate.py.

Correr: python3 -m unittest discover -s tools/tests
Cada test usa una copia del kit y estado/locks/config del turno en tempdirs.
"""
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
IGNORAR = shutil.ignore_patterns(
    ".git", "iteraciones", "__pycache__", "propuesta-orquestador",
    "analisis-modo-autonomo", "fix-testing", "*.local.md", ".env",
)


class KitConTurno(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="kit-f1-")
        root = Path(self._tmp.name)
        self.kit = root / "kit"
        shutil.copytree(KIT, self.kit, ignore=IGNORAR)
        for f in (".init-last.log", ".suite-pendiente"):
            (self.kit / "progress" / f).unlink(missing_ok=True)
        conf = root / "conf" / "harness-kit"
        conf.mkdir(parents=True)
        (conf / "machine.conf").write_text("HARNESS_WATCH_INTERVAL=0.2\n")
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("HARNESS_HEAVY_RUN_ID", "HARNESS_GUARD", "HARNESS_HEAVY_GATE")}
        self.env.update(HARNESS_HEAVY_STATE=str(root / "state"), HARNESS_HEAVY_LOCK_DIR=str(root / "locks"),
                        XDG_CONFIG_HOME=str(root / "conf"), HARNESS_MEM_MAX="off")
        self.config(HARNESS_LANGUAGE='"python"', HARNESS_TEST_CMD='"echo SUITE-OK"')

    def tearDown(self):
        subprocess.run(["pkill", "-f", self._tmp.name], capture_output=True)
        self._tmp.cleanup()

    def config(self, **vars_):
        cfg = self.kit / "harness.config.sh"
        texto = cfg.read_text()
        for k, v in vars_.items():
            texto, n = re.subn(rf"^{k}=.*$", lambda _m: f"{k}={v}", texto, flags=re.M)
            if n == 0:
                texto += f"\n{k}={v}\n"
        cfg.write_text(texto)

    def sh(self, *cmd, env=None, cwd=None, timeout=60):
        return subprocess.run(list(cmd), cwd=cwd or self.kit, env=env or self.env,
                              capture_output=True, text=True, timeout=timeout)

    def ocupar_con_mutacion(self, segundos=20):
        r = self.sh("bash", "tools/heavy.sh", "submit", "--class", "mutation", "--", "sleep", str(segundos))
        rid = re.search(r"RUN=(\S+)", r.stdout).group(1)
        for _ in range(50):  # esperar a que tome el turno
            if '"running"' in (Path(self.env["HARNESS_HEAVY_STATE"]) / "runs" / rid / "status.json").read_text():
                return rid
            time.sleep(0.1)
        self.fail("la mutación de relleno no tomó el turno")


class SuiteYStop(KitConTurno):
    def test_suite_toma_turno_y_pasa(self):
        r = self.sh("bash", "tools/run-tests.sh")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("SUITE-OK", r.stdout)
        self.assertIn("turno=ok", r.stderr)

    def test_one_no_pide_turno(self):
        self.config(HARNESS_TEST_ONE_CMD='"echo UNO {file}"')
        self.ocupar_con_mutacion()
        t0 = time.monotonic()
        r = self.sh("bash", "tools/run-tests.sh", "--one", "tests/x.py")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertLess(time.monotonic() - t0, 5)
        self.assertNotIn("turno=", r.stderr)

    def test_stop_sin_turno_avisa_no_es_verde_y_no_falla(self):
        self.ocupar_con_mutacion()
        env = dict(self.env, HARNESS_STOP_SUITE_WAIT_MAX="1")
        r = self.sh("bash", "tools/stop-hook.sh", env=env)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("RESULT=blocked exit=75 class=stop", r.stdout)
        self.assertIn("NO es verde", r.stdout)
        self.assertTrue((self.kit / "progress" / ".suite-pendiente").exists())

    def test_init_sin_turno_sale_75_y_luego_verde_borra_la_marca(self):
        self.ocupar_con_mutacion(segundos=3)
        env = dict(self.env, HARNESS_HEAVY_FG_WAIT_MAX="1")
        r = self.sh("./init.sh", env=env)
        self.assertEqual(r.returncode, 75, r.stdout[-1500:])
        marca = self.kit / "progress" / ".suite-pendiente"
        self.assertTrue(marca.exists())
        r = self.sh("./init.sh", env=dict(self.env, HARNESS_HEAVY_FG_WAIT_MAX="20"))
        self.assertEqual(r.returncode, 0, r.stdout[-1500:])
        self.assertFalse(marca.exists())


class MutacionConTurno(KitConTurno):
    def test_reentrada_mutacion_que_corre_la_suite_no_se_traba(self):
        # El "mutador" llama a la suite completa: sin reentrada sería deadlock.
        self.config(HARNESS_MUTATION_CMD="'bash \"$HARNESS_KIT_DIR/tools/run-tests.sh\"'")
        t0 = time.monotonic()
        r = self.sh("bash", "tools/run-mutation.sh", "src/a.py", timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("SUITE-OK", r.stdout)
        self.assertLess(time.monotonic() - t0, 10)

    def test_mutacion_sin_turno_da_75_y_no_corre(self):
        self.config(HARNESS_MUTATION_CMD="'bash -c \"echo NO-DEBERIA-CORRER >&2\"'")
        self.ocupar_con_mutacion()
        r = self.sh("bash", "tools/run-mutation.sh", "src/a.py",
                    env=dict(self.env, HARNESS_HEAVY_FG_WAIT_MAX="1"))
        self.assertEqual(r.returncode, 75)
        self.assertIn("RESULT=blocked", r.stdout)
        self.assertNotIn("NO-DEBERIA-CORRER", r.stderr)

    def test_deshabilitada_da_78_sin_esperar_turno(self):
        self.config(HARNESS_MUTATION_CMD="\"echo off\"")
        self.ocupar_con_mutacion()
        t0 = time.monotonic()
        r = self.sh("bash", "tools/run-mutation.sh", "src/a.py")
        self.assertEqual(r.returncode, 78)
        self.assertLess(time.monotonic() - t0, 3)

    def test_guard_off_corre_directo(self):
        self.config(HARNESS_MUTATION_CMD="'bash -c \"echo DIRECTO\"'")
        self.ocupar_con_mutacion()
        r = self.sh("bash", "tools/run-mutation.sh", "src/a.py", env=dict(self.env, HARNESS_GUARD="off"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("DIRECTO", r.stdout)


class Worktree(unittest.TestCase):
    """harness-env.sh: en otro worktree del mismo repo, la raíz es el worktree."""

    def test_raiz_es_el_worktree(self):
        with tempfile.TemporaryDirectory(prefix="kit-wt-") as d:
            d = Path(d)
            main = d / "repo"
            sub = main / "app"
            (sub / "harness-kit" / "tools").mkdir(parents=True)
            shutil.copy(KIT / "tools" / "harness-env.sh", sub / "harness-kit" / "tools")
            (sub / "harness-kit" / "harness.config.sh").write_text('HARNESS_PROJECT_ROOT=".."\n')
            (sub / "x.txt").write_text("x")
            g = lambda *a, cwd=main: subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True)
            g("init", "-q")
            g("-c", "user.email=t@t", "-c", "user.name=t", "add", "app/x.txt")
            g("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "x")
            g("worktree", "add", "-q", str(d / "wt"))
            probe = f'. {sub}/harness-kit/tools/harness-env.sh && echo "$HARNESS_PROJECT_ROOT_ABS"'
            desde_main = subprocess.run(["bash", "-c", probe], cwd=main, capture_output=True, text=True)
            desde_wt = subprocess.run(["bash", "-c", probe], cwd=d / "wt", capture_output=True, text=True)
            self.assertEqual(desde_main.stdout.strip(), str(sub))
            self.assertEqual(desde_wt.stdout.strip(), str(d / "wt" / "app"))
            otro = d / "otro"
            otro.mkdir()
            subprocess.run(["git", "init", "-q"], cwd=otro, check=True)
            desde_otro = subprocess.run(["bash", "-c", probe], cwd=otro, capture_output=True, text=True)
            self.assertEqual(desde_otro.stdout.strip(), str(sub), "otro repo no cambia la raíz")


if __name__ == "__main__":
    unittest.main()
