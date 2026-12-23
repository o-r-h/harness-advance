"""Reparto de las llamadas por tramo y consumo.json."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "harness" / "hooks"))
from lib import consumo, harness, marcas  # noqa: E402

CERO = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)


def seg(n: int) -> datetime:
    return CERO + timedelta(seconds=n)


class ConRegistros(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "proyecto"
        self.root.mkdir()
        self.claude = Path(tmp.name) / "claude"
        self.registro = self.claude / "projects" / "p" / "s1.jsonl"
        self.registro.parent.mkdir(parents=True)
        self.registro.write_text("", encoding="utf-8")
        parche = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.claude)})
        parche.start()
        self.addCleanup(parche.stop)

    def llamada(self, segundo: int, ident: str, salida: int = 10, texto: str = "") -> None:
        linea = {"type": "assistant", "timestamp": seg(segundo).isoformat(),
                 "effort": "high",
                 "message": {"id": ident, "model": "modelo-a",
                             "content": [{"type": "text", "text": texto}],
                             "usage": {"input_tokens": 1, "output_tokens": salida}}}
        with self.registro.open("a", encoding="utf-8") as archivo:
            archivo.write(json.dumps(linea) + "\n")

    def marca(self, segundo, ticket, tramo, sesion="s1", herramienta="claude"):
        marcas.anotar(self.root, ticket, "p", tramo, sesion, herramienta, seg(segundo))


class TestCalcular(ConRegistros):
    def test_cada_llamada_cae_en_un_solo_tramo(self):
        self.marca(0, "T-1", "fase_1")
        self.marca(100, "T-2", "plan")
        self.llamada(10, "a")
        self.llamada(150, "b")
        uno = consumo.calcular(self.root, "T-1", seg(200))
        dos = consumo.calcular(self.root, "T-2", seg(200))
        self.assertEqual({k: v["tramo"] for k, v in uno["llamadas"].items()},
                         {"a": "fase_1"})
        self.assertEqual({k: v["tramo"] for k, v in dos["llamadas"].items()}, {"b": "plan"})

    def test_reloj_suma_los_intervalos_sin_las_pausas(self):
        self.marca(0, "T-1", "fase_1")
        self.marca(60, "T-1", None)
        self.marca(600, "T-1", "fase_1")
        self.marca(630, "T-1", None)
        tramo = consumo.calcular(self.root, "T-1", seg(1000))["tramos"]["fase_1"]
        self.assertEqual((tramo["reloj_s"], tramo["en_curso"]), (90, False))

    def test_activo_ignora_los_huecos_largos(self):
        self.marca(0, "T-1", "fase_1")
        for segundo, ident in ((0, "a"), (60, "b"), (1000, "c")):
            self.llamada(segundo, ident)
        tramo = consumo.calcular(self.root, "T-1", seg(1100))["tramos"]["fase_1"]
        self.assertEqual((tramo["activo_s"], tramo["en_curso"]), (60, True))

    def test_sin_sesion_hay_reloj_y_no_hay_tokens(self):
        self.marca(0, "T-1", "fase_1", sesion=None)
        tramo = consumo.calcular(self.root, "T-1", seg(30))["tramos"]["fase_1"]
        self.assertEqual(tramo["reloj_s"], 30)
        self.assertIsNone(tramo["activo_s"])
        self.assertTrue(tramo["sin_datos"])

    def test_zcode_dice_que_no_tiene_lector(self):
        self.marca(0, "T-1", "fase_1", herramienta="zcode")
        self.llamada(10, "a")
        datos = consumo.calcular(self.root, "T-1", seg(30))
        self.assertEqual(datos["llamadas"], {})
        self.assertIn("sin lector para zcode", datos["tramos"]["fase_1"]["sin_datos"])


class TestGuardar(ConRegistros):
    def test_una_llamada_guardada_no_se_pierde_si_el_registro_desaparece(self):
        self.marca(0, "T-1", "fase_1")
        self.llamada(0, "a")
        self.llamada(20, "b")
        consumo.guardar(self.root, "T-1", seg(30))
        self.registro.unlink()
        datos = consumo.guardar(self.root, "T-1", seg(40))
        self.assertEqual(sorted(datos["llamadas"]), ["a", "b"])
        self.assertEqual(datos["tramos"]["fase_1"]["activo_s"], 20)
        en_disco = harness.read_json(
            harness.ticket_dir(self.root, "T-1") / consumo.ARCHIVO)
        self.assertEqual(sorted(en_disco["llamadas"]), ["a", "b"])

    def test_no_guarda_texto_de_la_conversacion(self):
        self.marca(0, "T-1", "fase_1")
        self.llamada(5, "a", texto="MARCADOR-SECRETO")
        consumo.guardar(self.root, "T-1", seg(30))
        texto = (harness.ticket_dir(self.root, "T-1") / consumo.ARCHIVO).read_text("utf-8")
        self.assertNotIn("MARCADOR-SECRETO", texto)


class TestLoGuardadoConOtraForma(ConRegistros):
    def test_una_llamada_guardada_rara_se_descarta(self):
        self.marca(0, "T-1", "fase_1")
        archivo = harness.ticket_dir(self.root, "T-1") / consumo.ARCHIVO
        buena = {"hora": seg(5).isoformat(), "tramo": "fase_1", "sesion": "s1",
                 "salida": 1}
        harness.write_json(archivo, {"llamadas": {
            "a": buena, "b": {**buena, "salida": {"x": 1}}, "c": {**buena, "hora": 3},
            "d": "nada", "e": {"salida": 1}}})
        datos = consumo.guardar(self.root, "T-1", seg(30))
        self.assertEqual(sorted(datos["llamadas"]), ["a"])


if __name__ == "__main__":
    unittest.main()
