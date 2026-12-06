"""Tests de tools/hook_heavy.py.  Correr: python3 -m unittest discover -s tools/tests"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / "hook_heavy.py"
SPEC = importlib.util.spec_from_file_location("hook_heavy", HOOK)
hh = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hh)

CASES = [
    ("gremlins --help", "allow"),
    ("gremlins version", "allow"),
    ('grep -rn "gremlins unleash" .', "allow"),
    ("echo 'stryker run'", "allow"),
    ("cat tools/mutate.py", "allow"),
    ("timeout 540 bash -c 'until grep -q ALLDONE x.log; do sleep 10; done'", "allow"),
    ("env GOFLAGS=-count=1 gremlins unleash ./...", "block"),
    ("cd x && npx stryker run", "block"),
    ("python3 tools/mutate.py src/a.py", "block"),
    ("mutmut run", "block"),
    ("cargo mutants", "block"),
    ("mvn org.pitest:pitest-maven:mutationCoverage", "block"),
    ("bash <<'EOF'\ngremlins unleash\nEOF", "block"),
    ("go-mutesting ./...", "block"),
    ("cosmic-ray exec cfg.toml", "block"),
    ("nohup timeout 600 gremlins unleash ./... &", "block"),
    ("bash -c 'gremlins unleash'", "block"),
    ("echo hi | gremlins unleash", "block"),
    ("bash tools/run-mutation.sh src/a.go", "allow"),
    ("bash harness-kit/tools/run-tests.sh", "allow"),
    ("go test ./...", "allow"),
    ("./init.sh", "allow"),
    ("harness-heavy submit --class mutation -- bash tools/run-mutation.sh a.go", "allow"),
    ("nohup harness-heavy submit --class suite -- go test ./... &", "allow"),
    ("nohup go test ./... &", "block"),
    ("go test -race ./... &", "block"),
    ("setsid bash tools/run-mutation.sh a.go", "block"),
    ("nohup ./init.sh > l 2>&1 &", "block"),
    ("nohup pytest -x > l 2>&1 &", "block"),
    ("go test -tags integracion ./...", "warn"),
    ("go test -count=1 -tags=integration ./x", "warn"),
    ("docker run -d --rm localhost:5000/postgres:17", "warn"),
    # lo que ya pasa por el turno o por un lease no se avisa (falso positivo visto en R3.2)
    ("harness-heavy submit --class suite --label \"a b\" -- go test -tags integracion ./...", "allow"),
    ("cd /x && harness-heavy submit --class suite -- env PATH=/a go test -tags integracion ./... | sed -n x > /t/r", "allow"),
    ("id=$(harness-heavy submit --class suite -- go test -tags integracion ./... | sed -n x); echo $id", "allow"),
    ("echo $(harness-heavy submit --class suite -- go test -tags integracion ./...)", "allow"),
    ("id=$(go test -tags integracion ./...)", "warn"),
    ("harness-testdb exec -- go test -tags integracion ./...", "allow"),
    ("harness-heavy status; go test -tags integracion ./...", "warn"),
    ("bash -c \"docker run -d postgres:16\"", "warn"),
    ("npm run build &", "allow"),
    ("sleep 5 &", "allow"),
    ("ls & wait", "allow"),
    ("go build ./... && go vet ./...", "allow"),
    ("git commit -m \"nota sobre gremlins unleash\"", "allow"),
    ("git commit -F - <<'EOF'\nmensaje gremlins unleash\nEOF", "allow"),
]


class TestEvaluar(unittest.TestCase):
    def test_tabla(self):
        with tempfile.TemporaryDirectory() as d:
            for cmd, want in CASES:
                with self.subTest(cmd=cmd):
                    got, msg = hh.evaluar(cmd, d)
                    self.assertEqual(got, want, msg)
                    if want == "block":
                        self.assertIn("BLOQUEADO", msg)

    def test_incidente_nohup_script(self):
        with tempfile.TemporaryDirectory() as s:
            Path(s, "run_gremlins.sh").write_text(
                "#!/bin/bash\n# gremlins unleash comentado\ngremlins unleash -i --workers 2 -t integracion ./...\n")
            for cmd in (f"nohup bash {s}/run_gremlins.sh > x.log 2>&1 &", "bash run_gremlins.sh",
                        "nohup bash run_gremlins.sh &"):
                with self.subTest(cmd=cmd):
                    v, msg = hh.evaluar(cmd, s)
                    self.assertEqual(v, "block")
                    self.assertIn("run-mutation.sh", msg)

    def test_script_pesado_en_background(self):
        with tempfile.TemporaryDirectory() as s:
            Path(s, "t.sh").write_text("go test ./...\n")
            Path(s, "c.sh").write_text("# gremlins unleash\necho ok\n")
            self.assertEqual(hh.evaluar("nohup bash t.sh &", s)[0], "block")
            self.assertEqual(hh.evaluar("bash t.sh", s)[0], "allow")
            self.assertEqual(hh.evaluar("bash c.sh", s)[0], "allow")

    def test_script_anidado_prof2(self):
        with tempfile.TemporaryDirectory() as s:
            Path(s, "a.sh").write_text("bash b.sh\n")
            Path(s, "b.sh").write_text("gremlins unleash ./...\n")
            self.assertEqual(hh.evaluar("bash a.sh", s)[0], "block")

    def test_script_grande_se_ignora(self):
        with tempfile.TemporaryDirectory() as s:
            Path(s, "big.sh").write_text("gremlins unleash\n" + "#" * (300 * 1024))
            self.assertEqual(hh.evaluar("bash big.sh", s)[0], "allow")


class TestSubprocess(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.tmp = Path(self._t.name)
        self.state = self.tmp / "state"
        self.addCleanup(self._t.cleanup)

    def run_hook(self, payload, env_extra=None, raw=None):
        env = {k: v for k, v in os.environ.items() if k != "HARNESS_GUARD"}
        env["HARNESS_HEAVY_STATE"] = str(self.state)
        env.update(env_extra or {})
        inp = raw if raw is not None else json.dumps(payload)
        return subprocess.run([sys.executable, str(HOOK)], input=inp, capture_output=True, text=True, env=env)

    def bash(self, cmd, cwd=None):
        return {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": str(cwd or self.tmp), "session_id": "s"}

    def test_block_exit2_stderr(self):
        p = self.run_hook(self.bash("gremlins unleash ./..."))
        self.assertEqual(p.returncode, 2)
        self.assertIn("BLOQUEADO", p.stderr)
        self.assertIn("blocked", (self.state / "hook.log").read_text())

    def test_warn_json_stdout(self):
        t0 = time.time()
        p = self.run_hook(self.bash("go test -tags integracion ./..."))
        self.assertEqual(p.returncode, 0)
        out = json.loads(p.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        self.assertIn("harness-heavy run", out["additionalContext"])
        self.assertIn("warned", (self.state / "hook.log").read_text())
        self.assertLess(time.time() - t0, 1.0)

    def test_allow_silencioso(self):
        p = self.run_hook(self.bash("ls -la"))
        self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))

    def test_guard_off_env(self):
        p = self.run_hook(self.bash("gremlins unleash"), {"HARNESS_GUARD": "off"})
        self.assertEqual(p.returncode, 0)
        self.assertIn("guard_off_env", (self.state / "hook.log").read_text())

    def test_guard_off_file_ancestro(self):
        (self.tmp / "a" / "b" / "c").mkdir(parents=True)
        (self.tmp / "a" / ".harness-guard-off").write_text("")
        p = self.run_hook(self.bash("gremlins unleash", self.tmp / "a" / "b" / "c"))
        self.assertEqual(p.returncode, 0)
        log = (self.state / "hook.log").read_text()
        self.assertIn("guard_off_file", log)
        self.assertIn(".harness-guard-off", log)

    def test_json_roto_falla_abierto(self):
        p = self.run_hook(None, raw="{no es json")
        self.assertEqual(p.returncode, 0)
        self.assertTrue((self.state / "hook-errors.log").read_text().strip())

    def test_tool_no_bash(self):
        p = self.run_hook({"tool_name": "Read", "tool_input": {"command": "gremlins unleash"}, "cwd": str(self.tmp)})
        self.assertEqual(p.returncode, 0)

    def test_latencia(self):
        self.run_hook(self.bash("ls"))
        t0 = time.time()
        self.run_hook(self.bash("ls"))
        self.assertLess(time.time() - t0, 0.5)


if __name__ == "__main__":
    unittest.main()
