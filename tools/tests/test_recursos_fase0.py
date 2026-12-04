"""Tests de la Fase 0 de docs/plan-recursos-integrado.md (R0.1, R0.2, R0.3).

Correr: python3 -m unittest discover -s tools/tests

Cada test trabaja sobre una copia mínima del kit en un directorio temporal, con
un harness.config.sh cuyo HARNESS_TEST_CMD / HARNESS_MUTATION_CMD controla el
test. No toca el kit real ni corre tests de verdad.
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
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def _systemd_memoria_delegada() -> bool:
    uid = os.getuid()
    ctrl = Path(f"/sys/fs/cgroup/user.slice/user-{uid}.slice/user@{uid}.service/cgroup.controllers")
    return shutil.which("systemd-run") is not None and ctrl.exists() and "memory" in ctrl.read_text()


class KitTemporal(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="kit-f0-")
        self.kit = Path(self._tmp.name) / "kit"
        shutil.copytree(KIT, self.kit, ignore=IGNORAR)
        (self.kit / "progress").mkdir(exist_ok=True)
        (self.kit / "progress" / ".init-last.log").unlink(missing_ok=True)
        # Turno aislado: los wrappers ahora pasan por heavy_gate (Fase 1) y
        # no deben tocar el estado ni los locks reales de la máquina.
        root = Path(self._tmp.name)
        self._env_prev = {k: os.environ.get(k) for k in ("HARNESS_HEAVY_STATE", "HARNESS_HEAVY_LOCK_DIR", "XDG_CONFIG_HOME")}
        os.environ.update(HARNESS_HEAVY_STATE=str(root / "state"), HARNESS_HEAVY_LOCK_DIR=str(root / "locks"),
                          XDG_CONFIG_HOME=str(root / "conf"))

    def tearDown(self):
        for k, v in self._env_prev.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self._tmp.cleanup()

    def config(self, **vars_):
        """Reescribe variables de harness.config.sh (una línea VAR=… por clave)."""
        cfg = self.kit / "harness.config.sh"
        texto = cfg.read_text()
        vars_.setdefault("HARNESS_LANGUAGE", "python")
        for k, v in vars_.items():
            linea = f"{k}={v}"
            texto, n = re.subn(rf"^{k}=.*$", lambda _m: linea, texto, flags=re.M)
            if n == 0:
                texto += f"\n{linea}\n"
        cfg.write_text(texto)

    def run_kit(self, *cmd):
        return subprocess.run(list(cmd), cwd=self.kit, capture_output=True, text=True, timeout=120)


class StopHook(KitTemporal):
    """R0.2: log por worktree y salida corta pensada para el agente."""

    def test_verde_una_sola_linea_y_log_en_progress(self):
        self.config(HARNESS_TEST_CMD='"echo SUITE-OK"')
        r = self.run_kit("bash", "tools/stop-hook.sh")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        lineas = r.stdout.strip().splitlines()
        self.assertEqual(len(lineas), 1, r.stdout)
        self.assertRegex(lineas[0], r"^\[harness\] RESULT=pass exit=0 class=stop dur=\d+s log=")
        log = self.kit / "progress" / ".init-last.log"
        self.assertIn(str(log), lineas[0])
        self.assertIn("SUITE-OK", log.read_text())

    def test_rojo_muestra_fallas_sin_color_y_conserva_exit(self):
        self.config(HARNESS_TEST_CMD='"echo ROTO-XYZ; exit 1"')
        r = self.run_kit("bash", "tools/stop-hook.sh")
        self.assertNotEqual(r.returncode, 0)
        self.assertTrue(r.stdout.startswith("[harness] RESULT=fail exit="), r.stdout)
        self.assertIn("[FAIL]", r.stdout)
        self.assertIn("ROTO-XYZ", r.stdout)
        self.assertIsNone(ANSI.search(r.stdout), "la salida para el agente no lleva códigos de color")

    def test_no_usa_tmp_compartido(self):
        settings = (KIT / ".claude" / "settings.json").read_text()
        self.assertNotIn("/tmp/harness_init.log", settings)
        self.assertIn("bash tools/stop-hook.sh", settings)


@unittest.skipUnless(_systemd_memoria_delegada(), "sin systemd de usuario con memoria delegada")
class SuiteConTecho(KitTemporal):
    """R0.1: la suite del gate corre dentro del scope de guard-mem."""

    def test_suite_completa_corre_en_scope_transitorio(self):
        self.config(HARNESS_TEST_CMD='"cat /proc/self/cgroup"')
        r = self.run_kit("./init.sh")
        self.assertEqual(r.returncode, 0, r.stdout[-2000:])
        self.assertRegex(r.stdout, r"/run-[^/\s]+\.scope", "la suite tiene que correr en un scope run-*.scope")

    def test_fast_con_scope_tambien_tiene_techo(self):
        # El scope de feat vive en harness.config.sh (lo puebla el tdd_craftsman).
        self.config(HARNESS_TEST_CMD='"true"', HARNESS_FEAT_SCOPE='"tests/x"',
                    HARNESS_FEAT_TEST_CMD='"cat /proc/self/cgroup # {scope}"')
        r = self.run_kit("./init.sh", "--fast")
        self.assertRegex(r.stdout, r"/run-[^/\s]+\.scope", r.stdout[-2000:])


class MutacionDeshabilitada(KitTemporal):
    """R0.3: una mutación deshabilitada sale con 78, nunca con 0 en silencio."""

    def mutar(self, cmd):
        self.config(HARNESS_MUTATION_CMD=cmd)
        return self.run_kit("bash", "tools/run-mutation.sh", "src/no_existe.py")

    def test_echo_da_78(self):
        r = self.mutar("\"echo 'E0 prototipo: sin mutación'\"")
        self.assertEqual(r.returncode, 78, r.stdout + r.stderr)
        self.assertIn("RESULT=disabled exit=78 class=mutation", r.stdout)
        self.assertIn("blocked", r.stderr)

    def test_true_off_y_dos_puntos_dan_78(self):
        for cmd in ('"true"', '"off"', '":"', '"  echo con espacios"'):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.mutar(cmd).returncode, 78)

    def test_un_mutador_real_no_se_confunde(self):
        # Un comando que empieza con otra palabra corre tal cual y propaga su exit.
        r = self.mutar("\"python3 -c 'import sys; sys.exit(3)'\"")
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertNotIn("RESULT=disabled", r.stdout)

    def test_sin_definir_sigue_dando_1(self):
        r = self.mutar('"TODO: comando de mutación"')
        self.assertEqual(r.returncode, 1)


if __name__ == "__main__":
    unittest.main()
