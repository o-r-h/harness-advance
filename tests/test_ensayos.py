"""Historial de ensayos de un intento: lo que el ejecutor corrigió antes de entregar.

Un ensayo no gasta intento, pero el error que mostró ocurrió. Si solo quedara el
último, una entrega limpia borraría la evidencia y el reflector no tendría de qué
aprender.
"""
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "harness" / "hooks"))
from lib import ensayos, harness  # noqa: E402


def fallo(check_id: str, detalle: str = "algo salió mal", severidad: str = "error") -> dict:
    return {"id": check_id, "resultado": "fallo", "severidad": severidad, "detalle": detalle}


def resultado(*checks: dict) -> dict:
    return {"fase_id": "fase_1", "intento": 1,
            "resultado": "fallo" if checks else "ok", "huella_cambio": {"a.txt": "1"},
            "checks": list(checks) or [{"id": "sin_hallazgos", "resultado": "ok"}]}


class TestHistorial(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.carpeta = Path(tmp.name)

    def test_sin_archivo_no_hay_ensayos(self):
        self.assertEqual(ensayos.leer(self.carpeta), [])
        self.assertEqual(ensayos.encontrado(self.carpeta), [])

    def test_agregar_conserva_los_anteriores(self):
        ensayos.agregar(self.carpeta, resultado(fallo("r1")), 1)
        ensayos.agregar(self.carpeta, resultado(), 2)
        guardado = harness.read_json(self.carpeta / ensayos.ARCHIVO)
        self.assertEqual((guardado["fase_id"], guardado["intento"]), ("fase_1", 1))
        self.assertEqual([(e["numero"], e["resultado"]) for e in guardado["ensayos"]],
                         [(1, "fallo"), (2, "ok")])
        self.assertEqual(guardado["ensayos"][0]["checks"][0]["id"], "r1")
        self.assertEqual(guardado["ensayos"][0]["huella_cambio"], {"a.txt": "1"})

    def test_un_archivo_roto_no_detiene_el_ensayo(self):
        (self.carpeta / ensayos.ARCHIVO).write_text("{no es json", encoding="utf-8")
        self.assertEqual(ensayos.leer(self.carpeta), [])
        ensayos.agregar(self.carpeta, resultado(fallo("r1")), 3)
        self.assertEqual([e["numero"] for e in ensayos.leer(self.carpeta)], [3])

    def test_corregido_es_lo_que_fallo_ensayando_y_no_al_entregar(self):
        ensayos.agregar(self.carpeta, resultado(fallo("r1", "x.py:3: sobra\nun TODO")), 1)
        ensayos.agregar(self.carpeta, resultado(), 2)
        harness.write_json(self.carpeta / "checks.json", resultado())
        self.assertEqual(ensayos.encontrado(self.carpeta), [
            {"id": "r1", "ensayos": [1], "que": "un TODO", "entrega": "corregido"}])

    def test_el_mismo_check_en_dos_ensayos_es_una_sola_fila(self):
        ensayos.agregar(self.carpeta, resultado(fallo("r1"), fallo("r2")), 1)
        ensayos.agregar(self.carpeta, resultado(fallo("r1")), 2)
        harness.write_json(self.carpeta / "checks.json", resultado())
        self.assertEqual([(e["id"], e["ensayos"]) for e in ensayos.encontrado(self.carpeta)],
                         [("r1", [1, 2]), ("r2", [1])])

    def test_lo_que_se_entrego_igual_no_cuenta_como_corregido(self):
        ensayos.agregar(self.carpeta, resultado(fallo("r1")), 1)
        harness.write_json(self.carpeta / "checks.json", resultado(fallo("r1")))
        self.assertEqual(ensayos.encontrado(self.carpeta)[0]["entrega"], "volvio_a_fallar")

    def test_sin_entrega_todavia(self):
        ensayos.agregar(self.carpeta, resultado(fallo("r1")), 1)
        self.assertEqual(ensayos.encontrado(self.carpeta)[0]["entrega"], "sin_entregar")

    def test_solo_cuentan_los_errores_bloqueantes(self):
        ensayos.agregar(self.carpeta, resultado(
            fallo("aviso", severidad="warning"),
            {"id": "roto", "resultado": "error_check", "severidad": "error", "detalle": "x"}), 1)
        self.assertEqual(ensayos.encontrado(self.carpeta), [])


if __name__ == "__main__":
    unittest.main()
