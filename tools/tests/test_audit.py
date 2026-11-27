"""Tests de tools/audit.py.  Correr: python3 -m unittest discover -s tools/tests"""
import argparse
import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("audit", Path(__file__).resolve().parent.parent / "audit.py")
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)

PANEL = {
    "min_vendors": 2,
    "auditors": [
        {"alias": "astra", "vendor": "openai", "channel": "opencode", "model": "openai/gpt-6-astra", "variant": "max"},
        {"alias": "sol", "vendor": "openai", "channel": "opencode", "model": "openai/gpt-6.1-sol"},
        {"alias": "glm", "vendor": "zhipu", "channel": "opencode", "model": "opencode-go/glm-5.2"},
        {"alias": "opus", "vendor": "anthropic", "channel": "agent", "model": "opus"},
    ],
    "modes": {"plan": {"lenses": ["L1", "L2", "L3", "L4"], "per_lens": 2},
              "hito": {"lenses": ["L3"], "per_lens": 1}},
}

DOC = """# Técnico
El rol compras_app no tiene privilegios de escritura sobre el esquema rafam.
Otra línea.
Otra más.
La API inserta en **rafam.sync_pedido** cada refresco puntual.
""" + "\n".join(f"relleno {i}" for i in range(40)) + "\nUPSERT donde cambió _hash y _visto_en = now().\n"


def finding(fid, sev="P1", lines="2", quote="no tiene privilegios", **kw):
    return {"id": fid, "severidad": sev, "tipo": "contradiccion",
            "evidencia": [{"doc": "T", "lineas": lines, "cita": quote}], **kw}


class CitasTest(unittest.TestCase):
    def setUp(self):
        self.lines = DOC.splitlines()

    def test_cita_en_su_linea_es_verificada(self):
        self.assertEqual(audit.check_quote(self.lines, "2", "no tiene privilegios de escritura"), "verificada")

    def test_ignora_markdown_espacios_y_mayusculas(self):
        self.assertEqual(audit.check_quote(self.lines, "5", "la API  inserta en rafam.sync_pedido"), "verificada")

    def test_rango_con_guion_largo(self):
        self.assertEqual(audit.check_quote(self.lines, "1–3", "esquema rafam"), "verificada")

    def test_cita_lejos_de_la_linea_es_desplazada(self):
        self.assertEqual(audit.check_quote(self.lines, "2", "_visto_en = now()"), "desplazada")

    def test_cita_inventada_no_se_encuentra(self):
        self.assertEqual(audit.check_quote(self.lines, "2", "la cola usa un broker"), "no_encontrada")

    def test_elipsis_exige_fragmentos_en_orden(self):
        self.assertEqual(audit.check_quote(self.lines, "2", "compras_app … esquema rafam"), "verificada")
        self.assertEqual(audit.check_quote(self.lines, "2", "esquema rafam … compras_app"), "no_encontrada")

    def test_evidencia_como_mapa_suelto(self):
        f = {"evidencia": {"doc": "T", "lineas": "2", "cita": "x"}}
        self.assertEqual(audit.evidences(f), [{"doc": "T", "lineas": "2", "cita": "x"}])
        self.assertEqual(audit.evidence_spans(f), [("T", 2, 2)])

    def test_cita_vacia(self):
        self.assertEqual(audit.check_quote(self.lines, "2", "  "), "no_encontrada")


class BloquesTest(unittest.TestCase):
    def test_extrae_solo_el_tipo_pedido_y_reporta_yaml_roto(self):
        text = ("```yaml hallazgo\nid: A\nseveridad: P1\n```\n"
                "```yaml verificacion\nid: A\nresultado: CONFIRMADO\n```\n"
                "```yaml hallazgo\nid: [roto\n```\n"
                "```yaml\nid: sin-etiqueta\n```\n")
        found, errors = audit.parse_blocks(text, "hallazgo")
        self.assertEqual([f["id"] for f in found], ["A"])
        self.assertEqual(len(errors), 1)
        self.assertEqual(audit.parse_blocks(text, "verificacion")[0][0]["resultado"], "CONFIRMADO")


class AgrupacionYVeredictoTest(unittest.TestCase):
    @staticmethod
    def prepared(f, cita="verificada", r3=None):
        f.update({"_alias": f["id"].split("-")[1], "_cita": cita, "_r3": r3})
        return f

    def test_misma_evidencia_solapada_es_un_grupo(self):
        a = finding("L2-astra-1", lines="2-5")
        b = finding("L2-glm-1", lines="6")
        c = finding("L1-glm-2", lines="40")
        groups = audit.group_findings([a, b, c])
        self.assertEqual(sorted(len(g) for g in groups), [1, 2])

    def test_documentos_distintos_no_se_agrupan(self):
        a = finding("L2-astra-1")
        b = finding("L2-glm-1")
        b["evidencia"][0]["doc"] = "P"
        self.assertEqual(len(audit.group_findings([a, b])), 2)

    def test_p0_confirmado_es_no_listo(self):
        f = self.prepared(finding("L2-astra-1", sev="P0"), r3={"resultado": "CONFIRMADO"})
        self.assertEqual(audit.derive_verdict([[f]]), ("NO LISTO PARA DESARROLLAR", False))

    def test_p1_que_bloquea_es_revision_sustancial(self):
        f = self.prepared(finding("L2-astra-1", bloquea_proxima_fase=True),
                          r3={"resultado": "PARCIALMENTE_CONFIRMADO"})
        self.assertEqual(audit.derive_verdict([[f]])[0], "REQUIERE REVISIÓN SUSTANCIAL")

    def test_p1_que_no_bloquea_es_con_condiciones(self):
        f = self.prepared(finding("L2-astra-1", bloquea_proxima_fase=False), r3={"resultado": "CONFIRMADO"})
        self.assertEqual(audit.derive_verdict([[f]])[0], "LISTO CON CONDICIONES")

    def test_sobrevalorado_baja_la_severidad(self):
        f = self.prepared(finding("L2-astra-1", sev="P0"),
                          r3={"resultado": "SOBREVALORADO", "severidad_sugerida": "P2"})
        self.assertEqual(audit.derive_verdict([[f]])[0], "LISTO PARA DESARROLLAR")

    def test_cita_no_encontrada_descarta_aunque_r3_confirme(self):
        f = self.prepared(finding("L2-astra-1", sev="P0"), cita="no_encontrada", r3={"resultado": "CONFIRMADO"})
        self.assertEqual(audit.effective(f), ("P0", "descartado"))
        self.assertEqual(audit.derive_verdict([[f]])[0], "LISTO PARA DESARROLLAR")

    def test_incorrecto_descarta(self):
        f = self.prepared(finding("L2-astra-1", sev="P0"), r3={"resultado": "INCORRECTO"})
        self.assertEqual(audit.effective(f)[1], "descartado")

    def test_p1_sin_verificar_no_cuenta_pero_vuelve_provisional(self):
        f = self.prepared(finding("L2-astra-1", bloquea_proxima_fase=True))
        self.assertEqual(audit.derive_verdict([[f]]), ("LISTO PARA DESARROLLAR", True))


class PanelTest(unittest.TestCase):
    def test_r1_proveedores_distintos_por_lente_y_fuera_del_autor(self):
        runs = audit.pick_r1(PANEL, "plan", "anthropic")
        self.assertEqual(len(runs), 8)
        for lens in ("L1", "L2", "L3", "L4"):
            vendors = [r["auditor"]["vendor"] for r in runs if r["lens"] == lens]
            self.assertEqual(len(set(vendors)), 2, lens)
            self.assertNotIn("anthropic", vendors, lens)

    def test_r1_reparte_carga_dentro_del_mismo_proveedor(self):
        aliases = [r["auditor"]["alias"] for r in audit.pick_r1(PANEL, "plan", "anthropic")]
        self.assertIn("astra", aliases)
        self.assertIn("sol", aliases)

    def test_r1_usa_al_autor_solo_si_no_queda_otro(self):
        panel = {**PANEL, "auditors": [a for a in PANEL["auditors"] if a["vendor"] in ("openai", "anthropic")]}
        vendors = {r["auditor"]["vendor"] for r in audit.pick_r1(panel, "plan", "anthropic")}
        self.assertEqual(vendors, {"openai", "anthropic"})

    def test_r3_nunca_verifica_el_mismo_proveedor(self):
        reports = [Path("r1/L2__astra.md"), Path("r1/L2__glm.md"), Path("r1/L3__sol.md")]
        vendor = {a["alias"]: a["vendor"] for a in PANEL["auditors"]}
        for r in audit.pick_r3(PANEL, reports, "anthropic"):
            src = audit.report_meta(Path(r["source"]))["alias"]
            self.assertNotEqual(vendor[src], r["auditor"]["vendor"])
            self.assertNotEqual(r["auditor"]["vendor"], "anthropic")

    def test_nombres_de_informe(self):
        self.assertEqual(audit.report_meta(Path("r3/verif__L2__astra__glm.md")),
                         {"lens": "L2", "author": "astra", "alias": "glm"})


class FlujoCompletoTest(unittest.TestCase):
    """manifest → R1 falso → verify → R3 falso → consolidate, en un árbol temporal."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "docs").mkdir()
        (root / "docs/tecnico.md").write_text(DOC)
        import yaml
        (root / "model-map.yaml").write_text(yaml.safe_dump({"audit_panel": PANEL}))
        self.saved = (audit.ROOT, audit.PROGRESS)
        audit.ROOT, audit.PROGRESS = root, root / "progress"
        self.root = root

    def tearDown(self):
        audit.ROOT, audit.PROGRESS = self.saved
        self.tmp.cleanup()

    def run_cmd(self, fn, **kw):
        out = io.StringIO()
        with redirect_stdout(out):
            fn(argparse.Namespace(**kw))
        return out.getvalue()

    def test_flujo(self):
        aid = "plan-x-20261027"
        self.run_cmd(audit.cmd_manifest, id=aid, mode="plan", doc=["T=docs/tecnico.md:arquitectura"],
                     base=None, force=False)
        d = self.root / "progress/audit" / aid
        self.assertNotIn("anthropic", (d / "manifest.md").read_text())  # R1 a ciegas: sin autor

        out = self.run_cmd(audit.cmd_assign, id=aid, round="r1", jobs=1)
        self.assertNotIn("MONOPROVEEDOR", out)
        runs = json.loads((d / "runs_r1.json").read_text())["runs"]
        oai, zp = sorted((r["auditor"]["alias"] for r in runs if r["lens"] == "L2"),
                         key=lambda a: a == "glm")          # [openai, zhipu]
        self.assertIn("No modifiques archivos", (d / f"prompts/L2__{oai}.txt").read_text())

        (d / f"r1/L2__{oai}.md").write_text(
            "## Veredicto propuesto\nREQUIERE REVISIÓN SUSTANCIAL\n"
            f"```yaml hallazgo\nid: L2-{oai}-1\nseveridad: P1\ntipo: contradiccion\ntitulo: Privilegios\n"
            "evidencia:\n  - {doc: T, lineas: '2', cita: 'no tiene privilegios de escritura'}\n"
            "bloquea_proxima_fase: true\n```\n"
            f"```yaml hallazgo\nid: L2-{oai}-2\nseveridad: P0\ntipo: riesgo\ntitulo: Inventado\n"
            "evidencia:\n  - {doc: T, lineas: '3', cita: 'usa un broker kafka'}\n```\n")
        (d / f"r1/L2__{zp}.md").write_text(
            f"```yaml hallazgo\nid: L2-{zp}-1\nseveridad: P2\ntipo: contradiccion\ntitulo: Cola sin permiso\n"
            "evidencia:\n  - {doc: T, lineas: '2', cita: 'sobre el esquema rafam'}\n```\n")
        self.run_cmd(audit.cmd_verify, id=aid)
        citas = json.loads((d / "r2/citas.json").read_text())
        self.assertEqual(citas[f"L2-{oai}-2"], ["no_encontrada"])

        self.run_cmd(audit.cmd_assign, id=aid, round="r3", jobs=1)
        r3 = json.loads((d / "runs_r3.json").read_text())["runs"]
        verif = next(r["out"] for r in r3 if r["source"] == f"r1/L2__{oai}.md")
        self.assertTrue(verif.endswith(f"__{zp}.md"))      # openai lo verifica zhipu, no sol ni opus
        (d / verif).write_text(f"```yaml verificacion\nid: L2-{oai}-1\nresultado: CONFIRMADO\nnota: directo\n```\n")
        out = self.run_cmd(audit.cmd_consolidate, id=aid)
        self.assertIn("REQUIERE REVISIÓN SUSTANCIAL", out)
        dictamen = (self.root / f"progress/audit_{aid}.md").read_text()
        self.assertIn(", ".join(sorted([f"L2-{oai}-1", f"L2-{zp}-1"])), dictamen)   # misma evidencia → un grupo
        self.assertIn("2/2", dictamen)
        descartados = dictamen.split("## Descartados")[1]
        self.assertIn("Inventado", descartados)
        self.assertNotIn("Inventado", dictamen.split("## Descartados")[0])   # no arrastra a su grupo

    def test_verify_aborta_si_el_documento_cambio(self):
        aid = "plan-y-20261027"
        self.run_cmd(audit.cmd_manifest, id=aid, mode="plan", doc=["T=docs/tecnico.md"], base=None, force=False)
        (self.root / "docs/tecnico.md").write_text(DOC + "nueva línea\n")
        with self.assertRaises(SystemExit):
            self.run_cmd(audit.cmd_verify, id=aid)
        self.assertIn("CAMBIÓ", self.run_cmd(audit.cmd_status, id=aid))

    def test_reactivate_busca_terminos_de_diferidos(self):
        (self.root / "progress").mkdir()
        (self.root / "progress/audit_ledger.md").write_text(
            "| ID | Auditoría | Título | Sev. | Estado | Dónde | reactivar_si | Momento |\n"
            "|---|---|---|---|---|---|---|---|\n"
            "| L1-glm-02 | plan-x | Corralón omitible | P1 | diferido | fuera del MVP | corralon, articulo controlado | S3 |\n"
            "| L2-astra-1 | plan-x | Privilegios | P1 | resuelto | spec G4 | privilegios | F-003 |\n")
        out = self.run_cmd(audit.cmd_reactivate, texto="Controles de Corralón al cargar remitos")
        self.assertIn("L1-glm-02", out)
        self.assertNotIn("L2-astra-1", out)
        self.assertEqual(self.run_cmd(audit.cmd_reactivate, texto="privilegios"), "")


if __name__ == "__main__":
    unittest.main()
