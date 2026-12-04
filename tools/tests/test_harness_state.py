"""Tests de tools/harness_state.py (R2.5, R2.6, R2.8). Kit copiado a tempdir."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
IGNORAR = shutil.ignore_patterns(".git", "iteraciones", "__pycache__", "propuesta-orquestador",
                                 "analisis-modo-autonomo", "fix-testing", "*.local.md", ".env")


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="kit-hs-")
        root = Path(self._tmp.name)
        self.kit = root / "kit"
        shutil.copytree(KIT, self.kit, ignore=IGNORAR)
        (self.kit / "progress").mkdir(exist_ok=True)
        shutil.rmtree(self.kit / "progress" / ".handoff", ignore_errors=True)
        self.heavy = root / "heavy"
        (self.heavy / "runs").mkdir(parents=True)
        self.env = dict(os.environ, HARNESS_HEAVY_STATE=str(self.heavy))
        (self.kit / "progress" / "mut.md").write_text("x")

    def tearDown(self):
        self._tmp.cleanup()

    def sh(self, *args):
        return subprocess.run(["bash", str(self.kit / "tools" / "harness.sh"), *args], cwd=self.kit,
                              capture_output=True, text=True, env=self.env, timeout=60)

    def handoff(self, *extra, **kw):
        base = ["handoff", "--fase", "mutation", "--feature", "feat_a", "--status", kw.get("status", "done"),
                "--exit", str(kw.get("exit", 0)), "--next-action", kw.get("na", "close")]
        return self.sh(*base, *extra)

    def envelope(self):
        return json.loads((self.kit / "progress/.handoff/mutation-feat_a.json").read_text())

    def make_run(self, rid, exit_, project="/x", state="done", log=None):
        d = self.heavy / "runs" / rid
        d.mkdir()
        rec = {"id": rid, "state": state, "exit": exit_, "class": "mutation", "project": project}
        if log:
            rec["log"] = str(log)
        (d / "status.json").write_text(json.dumps(rec))


class Handoff(Base):
    def test_valido(self):
        r = self.handoff("--score-raw", "100", "--killed", "5", "--lived", "0", "--artifact", "progress/mut.md",
                         "--agent", "mutation_tester")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("HANDOFF fase=mutation feature=feat_a status=done exit=0 path="))
        e = self.envelope()
        self.assertEqual((e["v"], e["status"], e["exit"], e["killed"], e["next_action"]), (1, "done", 0, 5, "close"))
        self.assertIn("ts", e)
        self.assertNotIn("score_adj", e)
        self.assertNotIn("warning", e)

    def test_enum_invalido(self):
        self.assertEqual(self.handoff(status="listo").returncode, 64)
        self.assertEqual(self.handoff(na="nada").returncode, 64)

    def test_artifact_inexistente(self):
        r = self.handoff("--artifact", "progress/no.md")
        self.assertEqual(r.returncode, 64)
        self.assertIn("no existe", r.stderr)

    def test_run_exit_distinto(self):
        self.make_run("rabc123", 3)
        r = self.handoff("--run", "rabc123")
        self.assertEqual(r.returncode, 65)
        self.assertIn("mismatch=", r.stdout)
        self.assertIn("mismatch", self.envelope())

    def test_run_ok_guarda_result(self):
        log = self.heavy / "l.log"
        log.write_text("x\n[harness] RESULT=pass exit=0 class=mutation\n")
        self.make_run("rok", 0, log=log)
        r = self.handoff("--run", "rok")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("RESULT=pass", self.envelope()["run_result"])

    def test_score_bajo_umbral(self):
        r = self.handoff("--score-raw", "94.3", "--score-adj", "100", "--method", "overlay")
        self.assertEqual(r.returncode, 0)
        self.assertIn("overlay", self.envelope()["warning"])


class State(Base):
    def setUp(self):
        super().setUp()
        fl = json.loads((self.kit / "feature_list.json").read_text())
        fl["features"] = [{"id": 1, "name": "feat_a", "status": "in_progress"},
                          {"id": 2, "name": "feat_b", "status": "pending"}]
        (self.kit / "feature_list.json").write_text(json.dumps(fl))
        (self.kit / "progress" / ".suite-pendiente").write_text("")
        self.handoff("--next-reason", "r")
        self.make_run("rlive", None, project=str(self.kit), state="running")

    def test_texto(self):
        r = self.sh("state")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertLessEqual(len(r.stdout.splitlines()), 15)
        for s in ("feat_a", "in_progress", "mutation: status=done", ".suite-pendiente", "rlive"):
            self.assertIn(s, r.stdout)

    def test_json(self):
        d = json.loads(self.sh("state", "--json").stdout)
        self.assertEqual(d["feature"], "feat_a")
        self.assertEqual(len(d["sobres"]), 1)
        self.assertEqual(d["runs"][0]["id"], "rlive")
        self.assertEqual(d["suite"], [".suite-pendiente"])

    def test_handoff_show(self):
        r = self.sh("handoff-show", "mutation", "feat_a")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(len(r.stdout.strip().splitlines()), 1)
        self.assertIn("next=close", r.stdout)
        self.assertEqual(self.sh("handoff-show", "judge", "feat_a").returncode, 1)


if __name__ == "__main__":
    unittest.main()
