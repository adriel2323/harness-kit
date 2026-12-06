"""install.sh --update y el .gitignore del proyecto: estable entre updates y sin ignorar lo versionado."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]


def sh(*a, cwd):
    return subprocess.run(list(a), cwd=cwd, capture_output=True, text=True, check=True)


class InstallGitignore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = Path(self.tmp.name)
        sh("git", "init", "-q", cwd=self.p)
        (self.p / ".gitignore").write_text("node_modules/\n")
        (self.p / ".claude").mkdir()
        (self.p / ".claude/settings.json").write_text(json.dumps({"permissions": {"deny": ["X"]}}))
        sh("git", "add", ".", cwd=self.p)
        sh("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x", cwd=self.p)
        sh("bash", str(KIT / "install.sh"), str(self.p), cwd=self.p)
        self.registro = (KIT / ".harness-installs")

    def tearDown(self):
        # El install registra la ruta; no la dejamos en el registro real del kit.
        if self.registro.exists():
            lineas = [l for l in self.registro.read_text().splitlines(True) if str(self.p) not in l]
            self.registro.write_text("".join(lineas))
        self.tmp.cleanup()

    def update(self):
        sh("bash", str(KIT / "install.sh"), str(self.p), "--update", cwd=self.p)
        return (self.p / ".gitignore").read_text()

    def test_el_gitignore_no_crece_entre_updates(self):
        primero = self.update()
        self.assertEqual(self.update(), primero)
        self.assertEqual(self.update(), primero)

    def test_no_ignora_un_archivo_que_el_proyecto_versiona(self):
        gi = self.update()
        self.assertNotIn("/.claude/settings.json\n", gi)
        self.assertIn("/harness-kit/\n", gi)
        r = subprocess.run(["git", "check-ignore", "-q", ".claude/settings.json"], cwd=self.p)
        self.assertNotEqual(r.returncode, 0)

    def test_conserva_las_reglas_propias(self):
        self.assertTrue(self.update().startswith("node_modules/\n"))


if __name__ == "__main__":
    unittest.main()
