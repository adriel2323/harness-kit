"""Tests de la Fase 2 (docs/plan-recursos-integrado.md, R2.1 y R2.4):
caché del hook Stop por huella del árbol y línea RESULT= en los wrappers.

Correr: python3 -m unittest discover -s tools/tests
Cada test usa una copia del kit dentro de un repo git temporal y turno aislado.
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
IGNORAR = shutil.ignore_patterns(
    ".git", "iteraciones", "__pycache__", "propuesta-orquestador",
    "analisis-modo-autonomo", "fix-testing", "*.local.md", ".env",
)
RESULT_RE = (r"\[harness\] RESULT=(pass|fail|blocked|disabled|usage) exit=(\d+) class=(\w+)"
             r"(?: run=\S+)? dur=\d+s")


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="kit-f2-")
        root = Path(self._tmp.name)
        self.kit = root / "kit"
        shutil.copytree(KIT, self.kit, ignore=IGNORAR)
        for f in (".init-last.log", ".suite-pendiente", ".suite-verde"):
            (self.kit / "progress" / f).unlink(missing_ok=True)
        conf = root / "conf" / "harness-kit"
        conf.mkdir(parents=True)
        (conf / "machine.conf").write_text("HARNESS_WATCH_INTERVAL=0.2\n")
        self.counter = root / "counter"
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("HARNESS_HEAVY_RUN_ID", "HARNESS_GUARD", "HARNESS_HEAVY_GATE")}
        self.env.update(HARNESS_HEAVY_STATE=str(root / "state"), HARNESS_HEAVY_LOCK_DIR=str(root / "locks"),
                        XDG_CONFIG_HOME=str(root / "conf"), HARNESS_MEM_MAX="off")
        self.set_cmd(f"echo run >> {self.counter}")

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

    def set_cmd(self, cmd):
        self.config(HARNESS_LANGUAGE='"python"', HARNESS_TEST_CMD=f"'{cmd}'")

    def git_init(self):
        g = ["git", "-c", "user.email=t@t", "-c", "user.name=t"]
        subprocess.run(["git", "init", "-q"], cwd=self.kit, check=True)
        subprocess.run(g + ["add", "-A"], cwd=self.kit, check=True)
        subprocess.run(g + ["commit", "-q", "-m", "base"], cwd=self.kit, check=True)

    def sh(self, *cmd, cwd=None, env=None, timeout=120):
        return subprocess.run(list(cmd), cwd=cwd or self.kit, env=env or self.env,
                              capture_output=True, text=True, timeout=timeout)

    def init(self, *flags):
        return self.sh("bash", "init.sh", *flags)

    def corridas(self):
        return len(self.counter.read_text().split()) if self.counter.exists() else 0

    @property
    def verde(self):
        p = self.kit / "progress" / ".suite-verde"
        return p.read_text() if p.exists() else None


class Cache(Base):
    def setUp(self):
        super().setUp()
        self.git_init()

    def huella(self):
        self.assertEqual(self.init().returncode, 0)
        return self.verde

    def test_huella_estable_sin_cambios(self):
        a = self.huella()
        (self.kit / "progress" / ".suite-verde").unlink()
        self.assertEqual(a, self.huella())
        self.assertRegex(a, r"^[0-9a-f]{40}$")

    def test_huella_cambia_al_editar_trackeado(self):
        a = self.huella()
        with open(self.kit / "AGENTS.md", "a") as f:
            f.write("\ncambio\n")
        self.assertNotEqual(a, self.huella())

    def test_huella_cambia_al_crear_sin_trackear(self):
        a = self.huella()
        (self.kit / "nuevo.txt").write_text("hola")
        self.assertNotEqual(a, self.huella())

    def test_huella_cambia_con_set_cmd(self):
        a = self.huella()
        self.set_cmd(f"echo run2 >> {self.counter}")
        self.assertNotEqual(a, self.huella())

    def test_segunda_corrida_usa_cache(self):
        r1 = self.init()
        self.assertEqual(r1.returncode, 0, r1.stdout)
        self.assertEqual(self.corridas(), 1)
        r2 = self.init()
        self.assertEqual(r2.returncode, 0, r2.stdout)
        self.assertEqual(self.corridas(), 1)
        self.assertIn("Suite ya verde para este estado", r2.stdout)

    def test_stop_hook_marca_cached(self):
        self.sh("bash", "tools/stop-hook.sh")
        r = self.sh("bash", "tools/stop-hook.sh")
        self.assertRegex(r.stdout, r"RESULT=pass exit=0 class=stop dur=\d+s cached=1")
        self.assertEqual(self.corridas(), 1)

    def test_no_cache_la_corre(self):
        self.init()
        r = self.init("--no-cache")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(self.corridas(), 2)
        self.assertNotIn("Suite ya verde", r.stdout)

    def test_suite_pendiente_fuerza_correr(self):
        self.init()
        (self.kit / "progress" / ".suite-pendiente").write_text("x\n")
        self.assertEqual(self.init().returncode, 0)
        self.assertEqual(self.corridas(), 2)
        self.assertFalse((self.kit / "progress" / ".suite-pendiente").exists())

    def test_rojo_borra_suite_verde(self):
        self.init()
        self.assertIsNotNone(self.verde)
        self.set_cmd("exit 1")
        r = self.init()
        self.assertNotEqual(r.returncode, 0)
        self.assertIsNone(self.verde)

    def test_sin_git_no_hay_cache(self):
        shutil.rmtree(self.kit / ".git")
        self.init()
        self.init()
        self.assertEqual(self.corridas(), 2)
        self.assertIsNone(self.verde)


class Result(Base):
    def resultado(self, out):
        lineas = [l for l in out.splitlines() if "RESULT=" in l]
        self.assertTrue(lineas, out)
        return lineas[-1]

    def test_run_tests_suite(self):
        r = self.sh("bash", "tools/run-tests.sh")
        self.assertRegex(self.resultado(r.stdout), RESULT_RE + r"$")
        self.assertIn("RESULT=pass exit=0 class=suite", r.stdout)

    def test_run_tests_one(self):
        self.config(HARNESS_TEST_ONE_CMD="'echo UNO {file}'")
        r = self.sh("bash", "tools/run-tests.sh", "--one", "tests/x.py")
        self.assertRegex(self.resultado(r.stdout), RESULT_RE + r" file=tests/x\.py$")
        self.assertIn("class=one", r.stdout)

    def test_run_tests_rojo_conserva_exit(self):
        self.set_cmd("exit 3")
        r = self.sh("bash", "tools/run-tests.sh")
        self.assertEqual(r.returncode, 3)
        self.assertIn("RESULT=fail exit=3 class=suite", r.stdout)

    def test_init(self):
        r = self.init()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertRegex(self.resultado(r.stdout), r"\[harness\] RESULT=pass exit=0 class=init dur=\d+s$")

    def test_init_rojo(self):
        self.set_cmd("exit 1")
        r = self.init()
        self.assertRegex(self.resultado(r.stdout), r"RESULT=fail exit=1 class=init dur=\d+s$")

    def test_mutate(self):
        proj = Path(self._tmp.name) / "proj"
        proj.mkdir()
        (proj / "mod.py").write_text("def add(a, b):\n    return a + b\n")
        (proj / "test_mod.py").write_text(
            "import unittest\nfrom mod import add\n\n\nclass T(unittest.TestCase):\n"
            "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n")
        env = dict(self.env, HARNESS_TEST_CMD="python3 -m unittest discover -s .")
        r = self.sh("python3", str(self.kit / "tools" / "mutate.py"), "mod.py", cwd=proj, env=env)
        self.assertIn(r.returncode, (0, 1), r.stdout + r.stderr)
        self.assertRegex(
            self.resultado(r.stdout),
            r"\[harness\] RESULT=(pass|fail) exit=[01] class=mutation dur=\d+s score=[\d.]+ "
            r"killed=\d+ lived=\d+ total=\d+ timed_out=\d+ scope=suite$")

    def test_mutate_scope_unit(self):
        proj = Path(self._tmp.name) / "proj"
        proj.mkdir()
        (proj / "mod.py").write_text("def add(a, b):\n    return a + b\n")
        (proj / "test_mod.py").write_text(
            "import unittest\nfrom mod import add\n\n\nclass T(unittest.TestCase):\n"
            "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n")
        env = dict(self.env, HARNESS_TEST_CMD="python3 -m unittest discover -s .",
                   HARNESS_MUTATION_TEST_GLOB="test_mod.py")
        r = self.sh("python3", str(self.kit / "tools" / "mutate.py"), "mod.py", cwd=proj, env=env)
        self.assertIn("scope=unit", self.resultado(r.stdout))


if __name__ == "__main__":
    unittest.main()
