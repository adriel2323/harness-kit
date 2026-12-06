"""merge_settings: el --update no pisa lo propio del proyecto en .claude/settings.json.

Caso real (2026-12-06): en entorno-ia-campaña el update regeneró el archivo y se perdieron
las denegaciones de VistaSocial (publicar, borrar, mandar mails) y las de secretos.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from merge_settings import merge  # noqa: E402

KIT = {
    "$schema_comment": "del kit",
    "hooks": {
        "PostToolUse": [{"matcher": "Edit|Write", "hooks": [
            {"type": "command", "command": "bash harness-kit/tools/test-affected.sh"}]}],
        "Stop": [{"hooks": [{"type": "command", "command": "bash harness-kit/tools/stop-hook.sh"}]}],
    },
    "permissions": {"allow": ["Bash(harness-kit/init.sh)"], "deny": ["Read(./.env)", "Read(./build/**)"]},
}

PROYECTO = {
    "$schema_comment": "Dos capas: permisos del kit de conocimiento",
    "hooks": {
        "PostToolUse": [{"matcher": "Edit|Write", "hooks": [
            {"type": "command", "command": "[ -x harness-kit/tools/test-affected.sh ] && bash harness-kit/tools/test-affected.sh || true"}]}],
        "Stop": [{"hooks": [
            {"type": "command", "command": "[ -x harness-kit/init.sh ] || exit 0; harness-kit/init.sh > /tmp/x.log"},
            {"type": "command", "command": "scripts/aviso-propio.sh"}]}],
    },
    "permissions": {
        "$deny_comment": "por qué",
        "allow": ["mcp__vistasocial__listPosts"],
        "deny": ["mcp__vistasocial__deletePost", "Read(./.env)"],
    },
    "enabledMcpjsonServers": ["pg-extras"],
}


def comandos(d):
    return [h["command"] for ev in d["hooks"].values() for m in ev for h in m["hooks"]]


class MergeSettings(unittest.TestCase):
    def setUp(self):
        self.r = merge(PROYECTO, KIT)

    def test_no_pierde_ninguna_denegacion_ni_permiso_del_proyecto(self):
        p = self.r["permissions"]
        self.assertIn("mcp__vistasocial__deletePost", p["deny"])
        self.assertIn("mcp__vistasocial__listPosts", p["allow"])
        self.assertEqual(p["$deny_comment"], "por qué")

    def test_suma_las_reglas_nuevas_del_kit_sin_duplicar(self):
        p = self.r["permissions"]
        self.assertIn("Read(./build/**)", p["deny"])
        self.assertIn("Bash(harness-kit/init.sh)", p["allow"])
        self.assertEqual(p["deny"].count("Read(./.env)"), 1)

    def test_conserva_claves_y_comentario_propios(self):
        self.assertEqual(self.r["enabledMcpjsonServers"], ["pg-extras"])
        self.assertEqual(self.r["$schema_comment"], PROYECTO["$schema_comment"])

    def test_reemplaza_los_hooks_del_kit_y_conserva_los_propios(self):
        c = comandos(self.r)
        self.assertIn("scripts/aviso-propio.sh", c)
        self.assertFalse(any("init.sh >" in x for x in c), c)
        self.assertTrue(any(x.endswith("bash harness-kit/tools/stop-hook.sh") for x in c), c)

    def test_si_el_proyecto_protegia_los_hooks_la_proteccion_sigue(self):
        for x in comandos(self.r):
            if "harness-kit/" in x:
                self.assertTrue(x.startswith("[ -"), x)

    def test_sin_proteccion_previa_los_hooks_quedan_como_en_el_kit(self):
        r = merge({"permissions": {"deny": ["X"]}}, KIT)
        self.assertEqual(sorted(comandos(r)), sorted(comandos(KIT)))
        self.assertEqual(r["permissions"]["deny"][0], "X")

    def test_es_idempotente(self):
        self.assertEqual(merge(self.r, KIT), self.r)


if __name__ == "__main__":
    unittest.main()
