"""La suite corre sola en cada cambio, en los sistemas donde se usa el harness.

El workflow no se puede ejecutar desde aquí: lo que se vigila es que exista, que
corra la misma orden que documenta `docs/tecnico.md` y que no deje fuera un sistema.
Va sin PyYAML —el harness es solo stdlib—, así que se lee como texto.
"""
import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
WORKFLOW = RAIZ / ".github" / "workflows" / "tests.yml"
TECNICO = RAIZ / "docs" / "tecnico.md"
ORDEN = "python -m unittest discover -s tests"


class TestWorkflowDeTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(WORKFLOW.is_file(), f"falta {WORKFLOW.relative_to(RAIZ)}")
        self.texto = WORKFLOW.read_text(encoding="utf-8")

    def test_corre_la_misma_orden_que_documenta_el_tecnico(self):
        self.assertIn(ORDEN, self.texto)
        self.assertIn(ORDEN, TECNICO.read_text(encoding="utf-8"))

    def test_corre_en_windows_linux_y_macos(self):
        # Claude Code se usa en Windows y ZCode en macOS: un fallo de rutas o de
        # intérprete solo aparece en el sistema que no es el de quien hizo el cambio.
        for sistema in ("windows-latest", "ubuntu-latest", "macos-latest"):
            with self.subTest(sistema=sistema):
                self.assertIn(sistema, self.texto)

    def test_un_sistema_en_rojo_no_esconde_a_los_demas(self):
        self.assertRegex(self.texto, r"fail-fast:\s*false")

    def test_usa_la_version_minima_de_python_que_pide_el_harness(self):
        doctor = (RAIZ / "harness" / "hooks" / "lib" / "doctor.py").read_text(encoding="utf-8")
        minima = re.search(r"sys\.version_info >= \((\d+), (\d+)\)", doctor)
        self.assertIsNotNone(minima)
        self.assertIn(f'python-version: "{minima.group(1)}.{minima.group(2)}"', self.texto)

    def test_corre_en_cada_pull_request_y_en_main(self):
        self.assertIn("pull_request:", self.texto)
        self.assertRegex(self.texto, r"push:\s*\n\s*branches:\s*\[main\]")

    def test_solo_lee_el_repositorio(self):
        self.assertRegex(self.texto, r"permissions:\s*\n\s*contents:\s*read")

    def test_tiene_tope_de_tiempo(self):
        self.assertRegex(self.texto, r"timeout-minutes:\s*\d+")

    def test_el_tecnico_dice_que_la_suite_corre_en_ci(self):
        self.assertIn(".github/workflows/tests.yml", TECNICO.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
