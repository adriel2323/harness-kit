"""Tests de tools/gremlins-runner.sh (R1.4).  Correr: python3 -m unittest discover -s tools/tests

Usa un kit minimo en un tempdir (harness-env.sh + guard-mem.sh + el runner), un
`gremlins` y un `go` FALSOS puestos primero en PATH, y HARNESS_MEM_MAX=off para
no depender de systemd. El gremlins falso registra sus argumentos y su env.
"""
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]

RESUMEN_VERDE = "Killed: 5, Lived: 0, Not covered: 0\nTimed out: 0, Not viable: 2\n"
RESUMEN_SOBREVIVE = "Killed: 3, Lived: 2, Not covered: 0\nTimed out: 0, Not viable: 0\n"

FAKE_GREMLINS = """#!/usr/bin/env bash
{{ echo "ARGS $*"; echo "GOFLAGS ${{GOFLAGS:-}}"; }} >> "$FAKE_LOG"
printf '%s' "$FAKE_SUMMARY"
"""
FAKE_GO = "#!/usr/bin/env bash\nexit 0\n"


def _ejecutable(path: Path, texto: str):
    path.write_text(texto)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


class GremlinsRunner(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="kit-grem-")
        root = Path(self._tmp.name)
        self.kit = root / "kit"
        (self.kit / "tools").mkdir(parents=True)
        for n in ("gremlins-runner.sh", "harness-env.sh", "guard-mem.sh"):
            shutil.copy(TOOLS / n, self.kit / "tools" / n)
        (self.kit / "harness.config.sh").write_text('HARNESS_LANGUAGE="go"\nHARNESS_MUTATION_THRESHOLD="100"\n')
        (self.kit / "go.mod").write_text("module x\n\ngo 1.25\n")
        self.bin = root / "bin"
        self.bin.mkdir()
        _ejecutable(self.bin / "gremlins", FAKE_GREMLINS.format())
        _ejecutable(self.bin / "go", FAKE_GO)
        self.log = root / "fake.log"

    def tearDown(self):
        self._tmp.cleanup()

    def run_runner(self, *args, summary=RESUMEN_VERDE, **env):
        e = {k: v for k, v in os.environ.items() if not k.startswith("HARNESS_")}
        # HARNESS_HEAVY_RUN_ID: el runner se prueba como si ya tuviera turno
        # (reentrada). El turno en sí se prueba en test_heavy_gate/test_recursos_fase1.
        e.update(PATH=f"{self.bin}:{e['PATH']}", HARNESS_MEM_MAX="off", HARNESS_HEAVY_RUN_ID="test-unit",
                 FAKE_LOG=str(self.log), FAKE_SUMMARY=summary, GOFLAGS="")
        e.update(env)
        return subprocess.run(["bash", str(self.kit / "tools" / "gremlins-runner.sh"), *args],
                              cwd=self.kit, env=e, capture_output=True, text=True, timeout=60)

    def invocado(self) -> str:
        return self.log.read_text() if self.log.exists() else ""

    def _arbol(self):
        # o/ con dos archivos y dos subpaquetes; pg/ repite un nombre de archivo de o/.
        for rel in ("o/a.go", "o/lexico.go", "o/pg/lexico.go", "o/pg/v.go", "o/mysql/v.go"):
            f = self.kit / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("package x\n")

    def llamadas(self):
        return [l[5:].split() for l in self.invocado().splitlines() if l.startswith("ARGS ")]

    def excluidos(self, args):
        return [args[i + 1] for i, a in enumerate(args) if a == "-E"]

    def test_por_archivo_no_recorre_subpaquetes(self):
        # gremlins recorre recursivo y matchea -E contra la ruta relativa al dir:
        # pedir o/a.go no debe mutar o/pg/ ni o/mysql/.
        self._arbol()
        r = self.run_runner("o/a.go")
        self.assertEqual(r.returncode, 0, r.stderr)
        (args,) = self.llamadas()
        self.assertEqual(args[-1], "./o")
        ex = self.excluidos(args)
        self.assertIn("^lexico\\.go$", ex)
        self.assertIn("^pg/", ex)
        self.assertIn("^mysql/", ex)
        self.assertFalse(any(re.search(e, "a.go") for e in ex), ex)

    def test_exclusiones_por_directorio_no_se_cruzan(self):
        # o/lexico.go queda fuera en ./o, pero pg/lexico.go pedido se muta en ./o/pg.
        self._arbol()
        r = self.run_runner("o/a.go", "o/pg/lexico.go")
        self.assertEqual(r.returncode, 0, r.stderr)
        por_dir = {a[-1]: self.excluidos(a) for a in self.llamadas()}
        self.assertEqual(set(por_dir), {"./o", "./o/pg"})
        self.assertIn("^pg/", por_dir["./o"])
        self.assertFalse(any(re.search(e, "lexico.go") for e in por_dir["./o/pg"]), por_dir["./o/pg"])
        self.assertIn("^v\\.go$", por_dir["./o/pg"])

    def test_tags_pesados_exit_64_sin_invocar_gremlins(self):
        r = self.run_runner("-t", "integracion")
        self.assertEqual(r.returncode, 64, r.stderr)
        self.assertIn("RESULT=usage exit=64 class=mutation reason=heavy_tags", r.stdout)
        self.assertEqual(self.invocado(), "")

    def test_tags_pesados_por_env_tambien(self):
        r = self.run_runner(HARNESS_GREMLINS_TAGS="unit,e2e")
        self.assertEqual(r.returncode, 64)
        self.assertEqual(self.invocado(), "")

    def test_allow_integration_fuerza_workers_1_y_p_1(self):
        r = self.run_runner("-t", "integracion", HARNESS_MUTATION_ALLOW_INTEGRATION="1",
                            HARNESS_EFFECTIVE_WORKERS="4")
        self.assertEqual(r.returncode, 0, r.stderr)
        log = self.invocado()
        self.assertIn("--workers 1", log)
        self.assertIn("-p=1", log)
        self.assertIn("scope=integration", r.stdout)

    def test_effective_workers_manda(self):
        r = self.run_runner(HARNESS_EFFECTIVE_WORKERS="3", HARNESS_GREMLINS_WORKERS="5")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--workers 3", self.invocado())

    def test_workers_default_2_y_p_2(self):
        self.run_runner()
        log = self.invocado()
        self.assertIn("--workers 2", log)
        self.assertIn("-p=2", log)

    def test_linea_result_con_conteos(self):
        r = self.run_runner()
        self.assertEqual(r.returncode, 0, r.stderr)
        ultima = r.stdout.strip().splitlines()[-1]
        self.assertEqual(
            ultima,
            "[harness] RESULT=pass exit=0 class=mutation score=100.0 killed=5 lived=0 "
            "not_covered=0 timed_out=0 scope=unit")

    def test_sobrevivientes_exit_1(self):
        r = self.run_runner(summary=RESUMEN_SOBREVIVE)
        self.assertEqual(r.returncode, 1)
        ultima = r.stdout.strip().splitlines()[-1]
        self.assertRegex(ultima, r"RESULT=fail exit=1 class=mutation score=60\.0 killed=3 lived=2 ")

    def test_resumen_ilegible_falla_cerrado_con_interrogantes(self):
        r = self.run_runner(summary="basura\n")
        self.assertEqual(r.returncode, 1)
        self.assertRegex(r.stdout.strip().splitlines()[-1], r"RESULT=fail exit=1 .*killed=\? ")

    def test_cero_evaluados_exit_3(self):
        r = self.run_runner(summary="Killed: 0, Lived: 0, Not covered: 4\nTimed out: 0, Not viable: 0\n")
        self.assertEqual(r.returncode, 3)

    def test_suite_roja_exit_2(self):
        _ejecutable(self.bin / "go", "#!/usr/bin/env bash\nexit 1\n")
        r = self.run_runner()
        self.assertEqual(r.returncode, 2)
        self.assertEqual(self.invocado(), "")
        self.assertIn("RESULT=fail exit=2", r.stdout)


if __name__ == "__main__":
    unittest.main()
