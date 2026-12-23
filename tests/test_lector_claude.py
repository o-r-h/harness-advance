"""Lector de los registros de Claude Code: las llamadas al modelo de una sesión."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "harness" / "hooks"))
from lib import lector_claude  # noqa: E402

SESION = "sesion-1"


def respuesta(ident, salida=10, modelo="modelo-a", hora="2026-12-01T10:00:00.000Z",
              esfuerzo="high", **usage):
    linea = {"type": "assistant", "timestamp": hora,
             "message": {"id": ident, "model": modelo,
                         "usage": {"input_tokens": 1, "cache_creation_input_tokens": 2,
                                   "cache_read_input_tokens": 3, "output_tokens": salida,
                                   **usage}}}
    if esfuerzo:
        linea["effort"] = esfuerzo
    return linea


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.carpeta = Path(tmp.name)
        self.proyecto = self.carpeta / "projects" / "C--proyecto"
        self.proyecto.mkdir(parents=True)

    def escribir(self, ruta: Path, lineas: list) -> None:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text("".join((l if isinstance(l, str) else json.dumps(l)) + "\n"
                                for l in lineas), encoding="utf-8")

    def principal(self, *lineas):
        self.escribir(self.proyecto / f"{SESION}.jsonl", list(lineas))

    def subagente(self, nombre, tipo, *lineas):
        carpeta = self.proyecto / SESION / "subagents"
        self.escribir(carpeta / f"{nombre}.jsonl", list(lineas))
        if tipo:
            (carpeta / f"{nombre}.meta.json").write_text(
                json.dumps({"agentType": tipo}), encoding="utf-8")

    def leer(self):
        return lector_claude.llamadas(SESION, self.carpeta)


class TestLectorClaude(Base):
    def test_una_respuesta_en_varias_lineas_cuenta_una_vez(self):
        self.principal(respuesta("m1", salida=4), respuesta("m1", salida=9))
        llamadas = self.leer()
        self.assertEqual([(l["id"], l["salida"]) for l in llamadas], [("m1", 9)])
        self.assertEqual(
            {k: llamadas[0][k] for k in ("modelo", "esfuerzo", "entrada", "cache_escrita",
                                         "cache_leida", "hora")},
            {"modelo": "modelo-a", "esfuerzo": "high", "entrada": 1, "cache_escrita": 2,
             "cache_leida": 3, "hora": "2026-12-01T10:00:00.000Z"})

    def test_el_papel_sale_del_tipo_de_subagente(self):
        self.principal(respuesta("m1"))
        self.subagente("agent-a", "skeptic", respuesta("m2"))
        self.subagente("agent-b", None, respuesta("m3"))
        self.assertEqual({l["id"]: l["papel"] for l in self.leer()},
                         {"m1": "orquestador", "m2": "skeptic", "m3": "subagente"})

    def test_lo_que_no_viene_queda_en_null(self):
        linea = respuesta("m1", esfuerzo=None)
        del linea["message"]["usage"]["cache_read_input_tokens"]
        self.principal(linea)
        llamada = self.leer()[0]
        self.assertIsNone(llamada["esfuerzo"])
        self.assertIsNone(llamada["cache_leida"])

    def test_las_respuestas_sinteticas_y_sin_usage_no_cuentan(self):
        sin_usage = respuesta("m2")
        del sin_usage["message"]["usage"]
        self.principal(respuesta("m1", modelo="<synthetic>"), sin_usage,
                       {"type": "user", "message": {"content": "hola"}}, respuesta("m3"))
        self.assertEqual([l["id"] for l in self.leer()], ["m3"])

    def test_una_linea_a_medio_escribir_se_salta(self):
        self.principal(respuesta("m1"), '{"type": "assist', "[1]", respuesta("m2"))
        self.assertEqual([l["id"] for l in self.leer()], ["m1", "m2"])

    def test_sin_registro_de_la_sesion_dice_el_motivo(self):
        with self.assertRaises(lector_claude.SinDatos) as fallo:
            self.leer()
        self.assertIn(SESION, str(fallo.exception))

    def test_un_id_de_sesion_raro_no_busca_fuera(self):
        self.principal(respuesta("m1"))
        for malo in ("../x", "*", ""):
            with self.subTest(sesion=malo), self.assertRaises(lector_claude.SinDatos):
                lector_claude.llamadas(malo, self.carpeta)


class TestValoresRaros(Base):
    def test_una_cifra_que_no_es_entero_queda_en_null(self):
        linea = respuesta("m1", salida={"x": 1})
        linea["effort"] = ["high"]
        linea["message"]["model"] = 7
        linea["message"]["usage"]["input_tokens"] = True
        self.principal(linea)
        llamada = self.leer()[0]
        self.assertEqual((llamada["salida"], llamada["entrada"], llamada["esfuerzo"],
                          llamada["modelo"]), (None, None, None, None))

    def test_una_hora_que_no_se_entiende_se_salta(self):
        self.principal(respuesta("m1", hora=1766000000), respuesta("m2", hora="ayer"),
                       respuesta("m3", hora="2026-12-01T10:00:00"), respuesta("m4"))
        self.assertEqual([l["id"] for l in self.leer()], ["m4"])


if __name__ == "__main__":
    unittest.main()
