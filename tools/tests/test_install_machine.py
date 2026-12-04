"""install.sh --machine: todo con HOME temporal, nunca toca el HOME real."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
INSTALL = KIT / "install.sh"

PRE = {
    "hooks": {
        "PostToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": "echo post"}]}],
        "PreToolUse": [{"matcher": "Write", "hooks": [{"type": "command", "command": "echo pre"}]}],
    },
    "theme": "dark",
}
PERSONAL = {"model": "opus", "permissions": {"allow": ["Bash(ls)"]}}


class InstallMachineTest(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.home = Path(self._td.name)
        (self.home / ".claude").mkdir()
        (self.home / ".claude/settings.json").write_text(json.dumps(PRE, indent=2))
        (self.home / ".claude-trabajo").mkdir()
        (self.home / ".claude-personal").mkdir()
        (self.home / ".claude-personal/settings.json").write_text(json.dumps(PERSONAL, indent=2))
        self.cj = self.home / ".claude.json"
        self.cj.write_text('{"x": 1}')
        self.env = {
            **os.environ,
            "HOME": str(self.home),
            "XDG_CONFIG_HOME": str(self.home / ".config"),
            "XDG_DATA_HOME": str(self.home / ".local/share"),
            "XDG_STATE_HOME": str(self.home / ".local/state"),
        }
        self.env.pop("HARNESS_MACHINE_DIR", None)
        self.mdir = self.home / ".local/share/harness-kit"

    def run_install(self, *args):
        return subprocess.run(["bash", str(INSTALL), "--machine", *args], env=self.env,
                              capture_output=True, text=True, timeout=60)

    def settings(self, d):
        return json.loads((self.home / d / "settings.json").read_text())

    def count_ours(self, d):
        pre = self.settings(d)["hooks"]["PreToolUse"]
        return [h for g in pre for h in g["hooks"] if h["command"].endswith("hook-heavy.sh")]

    def test_install_idempotent_and_preserving(self):
        for _ in range(2):
            r = self.run_install()
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        want = str(self.mdir / "hook-heavy.sh")
        for d in (".claude", ".claude-trabajo", ".claude-personal"):
            ours = self.count_ours(d)
            self.assertEqual(len(ours), 1, d)
            self.assertEqual(ours[0]["command"], want)
            self.assertEqual(ours[0]["timeout"], 10)
        s = self.settings(".claude")
        self.assertEqual(s["hooks"]["PostToolUse"], PRE["hooks"]["PostToolUse"])
        self.assertEqual(s["hooks"]["PreToolUse"][0], PRE["hooks"]["PreToolUse"][0])
        self.assertEqual(s["theme"], "dark")
        p = self.settings(".claude-personal")
        self.assertEqual(p["model"], "opus")
        self.assertEqual(p["permissions"], PERSONAL["permissions"])
        self.assertEqual(self.cj.read_text(), '{"x": 1}')
        self.assertFalse(Path(str(self.cj) + ".bak-harness").exists())
        # backups: con original los hay, con el original intacto; sin original no
        bak = self.home / ".claude/settings.json.bak-harness"
        self.assertEqual(json.loads(bak.read_text()), PRE)
        self.assertEqual(json.loads((self.home / ".claude-personal/settings.json.bak-harness").read_text()), PERSONAL)
        self.assertFalse((self.home / ".claude-trabajo/settings.json.bak-harness").exists())

    def test_symlink_and_machine_conf(self):
        r = self.run_install()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        link = self.home / ".local/bin/harness-heavy"
        self.assertTrue(link.is_symlink())
        env = {**self.env, "HARNESS_HEAVY_STATE": str(self.home / "st"),
               "HARNESS_HEAVY_LOCK_DIR": str(self.home / "lk")}
        st = subprocess.run([str(link), "status"], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(st.returncode, 0, st.stdout + st.stderr)
        conf = self.home / ".config/harness-kit/machine.conf"
        self.assertIn("# HARNESS_HEAVY_CAPACITY=2", conf.read_text())
        conf.write_text("# custom\n")
        self.run_install()
        self.assertEqual(conf.read_text(), "# custom\n")
        # harness-testdb se instala solo si el kit trae tools/testdb.sh (Fase 3).
        self.assertEqual((self.home / ".local/bin/harness-testdb").exists(),
                         (KIT / "tools" / "testdb.sh").exists())

    def test_uninstall_restores(self):
        self.run_install()
        r = self.run_install("--uninstall")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.settings(".claude"), PRE)
        self.assertEqual(self.settings(".claude-personal"), PERSONAL)
        self.assertEqual(self.settings(".claude-trabajo"), {})
        self.assertFalse((self.home / ".local/bin/harness-heavy").exists())
        self.assertFalse(self.mdir.exists())
        self.assertTrue((self.home / ".config/harness-kit/machine.conf").exists())
        self.assertEqual(self.cj.read_text(), '{"x": 1}')


if __name__ == "__main__":
    unittest.main()
