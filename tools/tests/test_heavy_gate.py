"""Tests de tools/heavy_gate.py.  Correr: python3 -m unittest discover -s tools/tests"""
import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent
GATE = TOOLS / "heavy_gate.py"
SPEC = importlib.util.spec_from_file_location("heavy_gate", GATE)
hg = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hg)

CONF = "HARNESS_WATCH_INTERVAL=0.2\nHARNESS_WATCH_KILL_GRACE=1\n"


class GateCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        t = Path(self._tmp.name)
        self.state, self.locks, self.xdg = t / "state", t / "locks", t / "xdg"
        self.t = t
        self.write_conf(CONF)
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("HARNESS_HEAVY_RUN_ID", "HARNESS_GUARD", "HARNESS_HEAVY_GATE",
                                 "HARNESS_HEAVY_CLASS", "HARNESS_HEAVY_MEMINFO")}
        self.env.update(HARNESS_HEAVY_STATE=str(self.state), HARNESS_HEAVY_LOCK_DIR=str(self.locks),
                        XDG_CONFIG_HOME=str(self.xdg))
        self.procs = []
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        for p in self.procs:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            try:
                p.kill()
            except OSError:
                pass
            try:
                p.wait(timeout=3)
            except Exception:
                pass
        for rec in self.all_status():
            for k in ("pid", "worker_pid"):
                if rec.get(k):
                    for fn in (os.killpg, os.kill):
                        try:
                            fn(rec[k], signal.SIGKILL)
                        except (ProcessLookupError, PermissionError, OSError):
                            pass
        self._tmp.cleanup()

    def write_conf(self, text):
        d = self.xdg / "harness-kit"
        d.mkdir(parents=True, exist_ok=True)
        (d / "machine.conf").write_text(text)

    def fake_meminfo(self, avail_kb, swap_total=0, swap_free=0):
        p = self.t / "meminfo"
        p.write_text(f"MemTotal: 16000000 kB\nMemAvailable: {avail_kb} kB\n"
                     f"SwapTotal: {swap_total} kB\nSwapFree: {swap_free} kB\n")
        self.env["HARNESS_HEAVY_MEMINFO"] = str(p)

    def gate(self, *args, timeout=15, env=None):
        return subprocess.run([sys.executable, str(GATE), *args], env=env or self.env,
                              capture_output=True, text=True, timeout=timeout)

    def popen(self, *args, env=None):
        p = subprocess.Popen([sys.executable, str(GATE), *args], env=env or self.env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             start_new_session=True)
        self.procs.append(p)
        return p

    def all_status(self):
        out = []
        for f in (self.state / "runs").glob("*/status.json"):
            try:
                out.append(json.loads(f.read_text()))
            except ValueError:
                pass
        return out

    def status_of(self, rid):
        return json.loads((self.state / "runs" / rid / "status.json").read_text())

    def until(self, pred, timeout=6):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            v = pred()
            if v:
                return v
            time.sleep(0.05)
        self.fail("timeout esperando condición")

    def submit(self, cls, *cmd):
        r = self.gate("submit", "--class", cls, "--", *cmd)
        self.assertEqual(r.returncode, 0, r.stderr)
        return re.search(r"RUN=(\w+)", r.stdout).group(1)

    def running(self, rid):
        return self.until(lambda: (lambda s: s if s.get("state") == "running" and s.get("pid") else None)(
            self.status_of(rid)))

    def kill_group(self, pid):
        try:
            os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def pid_gone(self, pid):
        def gone():
            try:
                return not Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
            except OSError:
                return True
        self.until(gone)


class RunTest(GateCase):
    def test_propaga_exit_y_status(self):
        for code in (0, 3):
            r = self.gate("run", "--class", "suite", "--", "bash", "-c", f"exit {code}")
            self.assertEqual(r.returncode, code, r.stderr)
        recs = self.all_status()
        self.assertEqual(len(recs), 2)
        self.assertTrue(all(x["state"] == "done" for x in recs))
        self.assertEqual(sorted(x["exit"] for x in recs), [0, 3])

    def test_run_sin_comando_es_uso(self):
        self.assertEqual(self.gate("run", "--class", "suite").returncode, 64)
        self.assertEqual(self.gate("run", "--class", "suite", "--").returncode, 64)

    def test_reentrada_sin_deadlock(self):
        t0 = time.monotonic()
        r = self.gate("run", "--class", "mutation", "--", "bash", "-c",
                      f"{sys.executable} {GATE} run --class suite -- echo ok")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ok", r.stdout)
        self.assertLess(time.monotonic() - t0, 5)

    def test_bypass_registra_evento(self):
        for var in ("HARNESS_GUARD", "HARNESS_HEAVY_GATE"):
            with self.subTest(var=var):
                mid = self.submit("mutation", "sleep", "4")
                self.running(mid)
                env = dict(self.env, **{var: "off"})
                r = self.gate("run", "--class", "suite", "--wait-max", "0", "--", "bash", "-c", "exit 7", env=env)
                self.assertEqual(r.returncode, 7, r.stderr)
                ev = (self.state / "events.log").read_text()
                self.assertIn('"bypass"', ev)
                self.kill_group(self.status_of(mid)["pid"])
                self.gate("wait", mid, "--max", "5")


class TurnoTest(GateCase):
    def test_mutacion_ocupa_todo(self):
        mid = self.submit("mutation", "sleep", "3")
        self.running(mid)
        r = self.gate("run", "--class", "suite", "--wait-max", "1", "--", "true")
        self.assertEqual(r.returncode, 75)
        self.assertRegex(r.stdout, r"\[harness\] RESULT=blocked .*reason=no_turn")
        w = self.gate("wait", mid, "--max", "10")
        self.assertEqual(w.returncode, 0, w.stdout)
        self.assertEqual(self.status_of(mid)["state"], "done")

    def test_dos_suites_conviven(self):
        a, b = self.submit("suite", "sleep", "2"), self.submit("suite", "sleep", "2")
        self.running(a)
        self.running(b)
        r = self.gate("run", "--class", "suite", "--wait-max", "0.5", "--", "true")
        self.assertEqual(r.returncode, 75)
        for x in (a, b):
            self.assertEqual(self.gate("wait", x, "--max", "8").returncode, 0)

    def test_sigkill_del_dueno_y_su_grupo_libera_turno(self):
        p = self.popen("run", "--class", "mutation", "--", "sleep", "30")
        rec = self.until(lambda: next((r for r in self.all_status() if r.get("pid")), None))
        p.kill()
        self.kill_group(rec["pid"])
        p.wait(timeout=3)
        self.pid_gone(rec["pid"])
        r = self.gate("run", "--class", "mutation", "--wait-max", "3", "--", "true")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_v2_hijo_vivo_mantiene_el_turno(self):
        p = self.popen("run", "--class", "mutation", "--", "sleep", "30")
        rec = self.until(lambda: next((r for r in self.all_status() if r.get("pid")), None))
        p.kill()
        p.wait(timeout=3)
        r = self.gate("run", "--class", "mutation", "--wait-max", "1", "--", "true")
        self.assertEqual(r.returncode, 75)
        self.kill_group(rec["pid"])
        self.pid_gone(rec["pid"])
        r = self.gate("run", "--class", "mutation", "--wait-max", "3", "--", "true")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_sigterm_a_run_mata_grupo(self):
        p = self.popen("run", "--class", "suite", "--", "sleep", "30")
        rec = self.until(lambda: next((r for r in self.all_status() if r.get("pid")), None))
        time.sleep(0.3)  # que el handler ya esté instalado
        p.send_signal(signal.SIGTERM)
        p.wait(timeout=6)
        self.assertEqual(p.returncode, 75)
        s = self.status_of(rec["id"])
        self.assertEqual(s["state"], "blocked")
        self.assertTrue(s["reason"].startswith("signal"), s)
        self.pid_gone(rec["pid"])


class WaitTest(GateCase):
    def test_worker_muerto_es_lost(self):
        rid = self.submit("suite", "sleep", "30")
        s = self.running(rid)
        os.kill(s["worker_pid"], signal.SIGKILL)
        self.kill_group(s["pid"])
        self.pid_gone(s["pid"])
        r = self.gate("wait", rid, "--max", "5")
        self.assertEqual(r.returncode, 75, r.stdout)
        self.assertEqual(self.status_of(rid)["state"], "lost")

    def test_wait_acotado_devuelve_99(self):
        self.assertEqual(hg.WAIT_MAX_CAP, 570)
        rid = self.submit("suite", "sleep", "5")
        self.running(rid)
        r = self.gate("wait", rid, "--max", "1")
        self.assertEqual(r.returncode, 99)
        self.assertIn("state=running", r.stdout)
        self.kill_group(self.status_of(rid)["pid"])

    def test_wait_imprime_ultimo_result(self):
        rid = self.submit("suite", "bash", "-c",
                          "echo '[harness] RESULT=pass uno'; echo '[harness] RESULT=pass final'; echo ruido")
        r = self.gate("wait", rid, "--max", "8")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("state=done", r.stdout)
        self.assertEqual(r.stdout.strip().splitlines()[-1], "[harness] RESULT=pass final")

    def test_wait_id_desconocido(self):
        self.assertEqual(self.gate("wait", "rnoexiste", "--max", "1").returncode, 64)


class EmergenciaTest(GateCase):
    def _abortada(self, **kw):
        t0 = time.monotonic()
        r = self.gate("run", "--class", "suite", "--", "sleep", "20")
        self.assertEqual(r.returncode, 75, r.stderr)
        self.assertLess(time.monotonic() - t0, 5)
        return self.all_status()[0]

    def test_mem_baja_aborta(self):
        self.fake_meminfo(500000)
        s = self._abortada()
        self.assertEqual(s["state"], "blocked")
        self.assertTrue(s["reason"].startswith("emergency_mem"), s)

    def test_swap_alto_aborta(self):
        self.fake_meminfo(8000000, 1000000, 100000)
        self.assertTrue(self._abortada()["reason"].startswith("emergency_swap"))

    def test_sano_no_aborta(self):
        self.fake_meminfo(8000000, 0, 0)
        r = self.gate("run", "--class", "suite", "--", "sleep", "1")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_umbral_del_entorno_se_ignora(self):
        self.fake_meminfo(500000)
        self.env["HARNESS_WATCH_HARD_MEM_AVAIL"] = "100M"
        self.assertTrue(self._abortada()["reason"].startswith("emergency_mem"))

    def test_umbral_de_machine_conf_si_vale(self):
        self.fake_meminfo(500000)
        self.write_conf(CONF + "HARNESS_WATCH_HARD_MEM_AVAIL=100M\n")
        r = self.gate("run", "--class", "suite", "--", "sleep", "1")
        self.assertEqual(r.returncode, 0, r.stderr)


class StatusTest(GateCase):
    def test_status_vacio(self):
        r = self.gate("status")
        self.assertEqual(r.returncode, 0)
        self.assertIn("turno libre", r.stdout)
        j = json.loads(self.gate("status", "--json").stdout)
        self.assertEqual(j, {"active": [], "recent": []})

    def test_status_con_corrida(self):
        self.gate("run", "--class", "suite", "--", "true")
        j = json.loads(self.gate("status", "--json").stdout)
        self.assertEqual(len(j["recent"]), 1)
        self.assertEqual(j["recent"][0]["state"], "done")


class LoteTest(GateCase):
    """R2.3: submit --each corre un lote bajo un solo turno; resume sigue lo pendiente."""

    SCRIPT = ('echo "[harness] RESULT=$( [ "$1" = b ] && echo fail || echo pass) exit=0 item=$1"; '
              '[ "$1" = b ] && exit 1; exit 0')

    def lote(self, *items, script=None):
        r = self.gate("submit", "--class", "mutation", "--each", *items, "--",
                      "bash", "-c", script or self.SCRIPT, "_", "{}")
        self.assertEqual(r.returncode, 0, r.stderr)
        return re.search(r"RUN=(\w+)", r.stdout).group(1)

    def test_lote_resumen_compacto_y_exit_del_primer_fallo(self):
        rid = self.lote("a", "b", "c")
        r = self.gate("wait", rid, "--max", "10")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("ITEMS total=3 ok=2 fail=1 pending=0", r.stdout)
        self.assertIn("FAIL b exit=1 [harness] RESULT=fail", r.stdout)
        self.assertNotIn("item=a", r.stdout, "los ítems verdes no se listan")
        items = self.status_of(rid)["items"]
        self.assertEqual([i["exit"] for i in items], [0, 1, 0])
        self.assertIn("item=c", items[2]["result"])

    def test_item_sin_result_no_hereda_el_del_anterior(self):
        rid = self.lote("a", "z", script='[ "$1" = a ] && echo "[harness] RESULT=pass exit=0"; exit 0')
        self.gate("wait", rid, "--max", "10")
        items = self.status_of(rid)["items"]
        self.assertIsNone(items[1].get("result"))

    def test_resume_corre_solo_lo_pendiente(self):
        rid = self.lote("x1", "x2", "x3", script='sleep 0.6; echo "[harness] RESULT=pass exit=0 item=$1"')
        st = self.until(lambda: (lambda s: s if any(i.get("exit") == 0 for i in s.get("items", [])) else None)(
            self.status_of(rid)))
        os.kill(st["worker_pid"], signal.SIGKILL)
        self.kill_group(self.status_of(rid)["pid"])
        r = self.gate("wait", rid, "--max", "5")
        self.assertEqual(r.returncode, 75)
        self.assertIn("reanudar: harness-heavy resume", r.stdout)
        r = self.gate("resume", rid)
        self.assertEqual(r.returncode, 0, r.stderr)
        nuevo = re.search(r"RUN=(\w+)", r.stdout).group(1)
        r = self.gate("wait", nuevo, "--max", "10")
        self.assertEqual(r.returncode, 0, r.stdout)
        hechos = [i["item"] for i in self.status_of(nuevo)["items"]]
        self.assertNotIn("x1", hechos)
        self.assertEqual(len(hechos), 2)

    def test_resume_de_algo_que_no_es_lote_es_uso_invalido(self):
        rid = self.submit("suite", "true")
        self.gate("wait", rid, "--max", "5")
        self.assertEqual(self.gate("resume", rid).returncode, 64)


class PuraTest(unittest.TestCase):
    def test_parse_size(self):
        self.assertEqual(hg.parse_size("1G"), 1 << 30)
        self.assertEqual(hg.parse_size("512M"), 512 << 20)
        self.assertEqual(hg.parse_size("2048"), 2048)
        self.assertEqual(hg.parse_size("1GB"), 1 << 30)

    def test_machine_conf_formatos(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "harness-kit").mkdir()
            (Path(d) / "harness-kit" / "machine.conf").write_text(
                "# comentario\n\nexport HARNESS_HEAVY_CAPACITY=3\n"
                "HARNESS_WATCH_HARD_MEM_AVAIL=\"2G\"  # inline\n"
                "HARNESS_WATCH_INTERVAL='7'\nsin_igual\n")
            old = os.environ.get("XDG_CONFIG_HOME")
            os.environ["XDG_CONFIG_HOME"] = d
            try:
                c = hg.machine_conf()
            finally:
                if old is None:
                    del os.environ["XDG_CONFIG_HOME"]
                else:
                    os.environ["XDG_CONFIG_HOME"] = old
        self.assertEqual(c["HARNESS_HEAVY_CAPACITY"], "3")
        self.assertEqual(c["HARNESS_WATCH_HARD_MEM_AVAIL"], "2G")
        self.assertEqual(c["HARNESS_WATCH_INTERVAL"], "7")
        self.assertEqual(c["HARNESS_WATCH_KILL_GRACE"], "10")


if __name__ == "__main__":
    unittest.main()
