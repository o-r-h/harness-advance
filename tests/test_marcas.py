"""Marcas del ciclo e intervalos por tramo."""
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "harness" / "hooks"))
from lib import harness, marcas  # noqa: E402

CERO = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)


def min_(n: int) -> datetime:
    return CERO + timedelta(minutes=n)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def marca(self, minuto, ticket, tramo, sesion="s1", paso="p"):
        return marcas.anotar(self.root, ticket, paso, tramo, sesion, "claude", min_(minuto))

    def intervalos(self, ahora=60):
        return [(i["ticket"], i["tramo"], i["sesion"],
                 int((i["fin"] - i["inicio"]).total_seconds()), i["abierto"])
                for i in marcas.intervalos(marcas.leer(self.root), min_(ahora))]


class TestIntervalos(Base):
    def test_un_intervalo_termina_en_la_siguiente_marca_de_la_sesion(self):
        self.marca(0, "T-1", "plan")
        self.marca(5, "T-1", None)
        self.assertEqual(self.intervalos(), [("T-1", "plan", "s1", 300, False)])

    def test_otra_sesion_no_cierra_el_intervalo(self):
        self.marca(0, "T-1", "fase_1", "s1")
        self.marca(1, "T-2", "fase_1", "s2")
        self.marca(5, "T-1", None, "s1")
        self.marca(9, "T-2", None, "s2")
        self.assertEqual(self.intervalos(), [("T-1", "fase_1", "s1", 300, False),
                                             ("T-2", "fase_1", "s2", 480, False)])

    def test_retomar_en_otra_sesion_cierra_el_anterior(self):
        self.marca(0, "T-1", "fase_1", "s1")
        self.marca(60, "T-1", "fase_1", "s2")
        self.assertEqual(self.intervalos(ahora=70), [("T-1", "fase_1", "s1", 3600, False),
                                                     ("T-1", "fase_1", "s2", 600, True)])

    def test_nunca_hay_dos_tramos_abiertos_en_una_sesion(self):
        self.marca(0, "T-1", "fase_1")
        self.marca(3, "T-2", "plan")
        self.assertEqual(self.intervalos(ahora=5), [("T-1", "fase_1", "s1", 180, False),
                                                    ("T-2", "plan", "s1", 120, True)])

    def test_sin_marca_posterior_queda_abierto_hasta_ahora(self):
        self.marca(0, "T-1", "plan")
        self.assertEqual(self.intervalos(ahora=2), [("T-1", "plan", "s1", 120, True)])

    def test_una_linea_ilegible_se_salta(self):
        self.marca(0, "T-1", "plan")
        with (harness.ticket_dir(self.root, "T-1") / marcas.ARCHIVO).open(
                "a", encoding="utf-8") as archivo:
            archivo.write("{roto\n\n[1]\n")
        self.marca(5, "T-1", None)
        self.assertEqual(len(marcas.leer(self.root)), 2)


class TestOtraSesionDelMismoTicket(Base):
    def test_un_paso_del_ticket_en_otra_sesion_cierra_el_tramo(self):
        self.marca(0, "T-1", "fase_1", "s1")
        self.marca(5, "T-1", "reflexion fase_1", "s2")
        self.marca(8, "T-1", None, None)
        self.assertEqual(self.intervalos(), [("T-1", "fase_1", "s1", 300, False),
                                             ("T-1", "reflexion fase_1", "s2", 180, False)])


if __name__ == "__main__":
    unittest.main()
