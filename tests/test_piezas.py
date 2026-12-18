"""Versión de las piezas del perfil: registro, huella, etiqueta y foto."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
CLI = RAIZ / "harness" / "hooks" / "cli.py"
sys.path.insert(0, str(RAIZ / "harness" / "hooks"))
from lib import biblioteca, harness, piezas  # noqa: E402

AGENTE = ".claude/agents/agent-x.md"
REF = "ISR-7/fase_1/h1"


def correr(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args],
                          capture_output=True, text=True, encoding="utf-8")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / ".claude" / "agents").mkdir(parents=True)
        (self.root / ".claude" / "checks").mkdir()
        harness.write_json(self.root / ".claude" / "rules.json", {"perfil": "p"})
        self.escribir(AGENTE, "# agente\nhaz el trabajo\n")
        self.escribir(".claude/checks/build.py", "def run(*a):\n    return []\n")
        self.escribir(".claude/checks/_util.py", "X = 1\n")
        self.p = ["--project", str(self.root)]

    def escribir(self, relativa: str, texto: str) -> None:
        (self.root / relativa).write_bytes(texto.encode("utf-8"))


class TestRegistro(Base):
    def test_sin_registro_no_hay_version(self):
        estado = piezas.estado(self.root, AGENTE)
        self.assertIsNone(estado["version"])
        self.assertFalse(estado["registrada"])
        self.assertEqual(len(estado["huella"]), piezas.LARGO_HUELLA)
        self.assertEqual(piezas.etiqueta(estado), "sin versión")

    def test_registrar_crea_la_version_1(self):
        cambio = piezas.registrar(self.root, AGENTE, "primera  versión", "01-12-2026")
        self.assertEqual((cambio["version"], cambio["nueva"], cambio["ruta"]),
                         (1, True, AGENTE))
        self.assertEqual(cambio["nota"], "primera versión")
        estado = piezas.estado(self.root, AGENTE)
        self.assertEqual(piezas.etiqueta(estado), "v1")
        self.assertTrue(piezas.ruta(self.root).is_file())

    def test_editar_sin_registrar_se_nota(self):
        piezas.registrar(self.root, AGENTE, "v1", "01-12-2026")
        self.escribir(AGENTE, "# agente\nhaz el trabajo y prueba\n")
        self.assertEqual(piezas.etiqueta(piezas.estado(self.root, AGENTE)),
                         "v1 + cambios sin registrar")

    def test_registrar_tras_editar_sube_la_version(self):
        piezas.registrar(self.root, AGENTE, "v1", "01-12-2026")
        self.escribir(AGENTE, "# agente\notra cosa\n")
        cambio = piezas.registrar(self.root, AGENTE, "regla de cabecera", "02-12-2026",
                                  leccion=REF)
        self.assertEqual((cambio["version"], cambio["nueva"]), (2, True))
        self.assertEqual(cambio["lecciones"], [REF])
        self.assertEqual(piezas.etiqueta(piezas.estado(self.root, AGENTE)), "v2")

    def test_registrar_sin_cambios_no_sube_la_version(self):
        piezas.registrar(self.root, AGENTE, "v1", "01-12-2026")
        cambio = piezas.registrar(self.root, AGENTE, "otra nota", "02-12-2026", leccion=REF)
        self.assertEqual((cambio["version"], cambio["nueva"]), (1, False))
        guardado = piezas.leer(self.root)["piezas"][AGENTE]["cambios"]
        self.assertEqual(len(guardado), 1)
        self.assertEqual(guardado[0]["lecciones"], [REF], "la lección se suma a esa versión")

    def test_la_huella_no_depende_del_fin_de_linea(self):
        self.escribir(AGENTE, "a\nb\n")
        con_lf = piezas.huella(self.root / AGENTE)
        self.escribir(AGENTE, "a\r\nb\r\n")
        self.assertEqual(piezas.huella(self.root / AGENTE), con_lf)

    def test_rechaza_lo_que_no_es_un_archivo_del_proyecto(self):
        for pieza in (".claude/agents/no-existe.md", "../fuera.md", ".claude/agents"):
            with self.subTest(pieza=pieza), self.assertRaises(ValueError):
                piezas.registrar(self.root, pieza, "n", "01-12-2026")
        self.assertFalse(piezas.ruta(self.root).exists(), "un rechazo no escribe nada")

    def test_acepta_la_ruta_absoluta_y_guarda_la_relativa(self):
        cambio = piezas.registrar(self.root, str(self.root / AGENTE), "n", "01-12-2026")
        self.assertEqual(cambio["ruta"], AGENTE)

    def test_registro_roto(self):
        piezas.ruta(self.root).write_text("{esto no es json", encoding="utf-8")
        with self.assertRaises(ValueError):
            piezas.leer(self.root)
        self.assertEqual(piezas.leer_tolerante(self.root), {"piezas": {}})
        self.assertEqual(piezas.etiqueta(piezas.estado(self.root, AGENTE)), "sin versión")

    def test_cambios_de_filtra_por_la_fase_de_la_leccion(self):
        piezas.registrar(self.root, AGENTE, "por la lección", "01-12-2026", leccion=REF)
        piezas.registrar(self.root, ".claude/rules.json", "a mano", "01-12-2026")
        propios = piezas.cambios_de(self.root, "ISR-7/fase_1/")
        self.assertEqual([(c["ruta"], c["version"]) for c in propios], [(AGENTE, 1)])
        self.assertEqual(piezas.cambios_de(self.root, "ISR-7/fase_2/"), [])


class TestDatosDeUnCheck(Base):
    """Un check puede leer sus datos de un archivo vecino con su mismo nombre
    (`normas.py` y `normas.dat`). Si los datos cambian, el check ya no es el mismo."""

    CHECK = ".claude/checks/build.py"

    def test_un_check_sin_datos_conserva_la_huella_de_su_archivo(self):
        self.assertEqual(piezas.estado(self.root, self.CHECK)["huella"],
                         piezas.huella(self.root / self.CHECK))

    def test_cambiar_los_datos_cambia_la_version_del_check(self):
        self.escribir(".claude/checks/build.dat", "umbral=3\n")
        piezas.registrar(self.root, self.CHECK, "v1", "01-12-2026")
        self.assertEqual(piezas.etiqueta(piezas.estado(self.root, self.CHECK)), "v1")
        self.escribir(".claude/checks/build.dat", "umbral=5\n")
        self.assertEqual(piezas.etiqueta(piezas.estado(self.root, self.CHECK)),
                         "v1 + cambios sin registrar")
        cambio = piezas.registrar(self.root, self.CHECK, "umbral nuevo", "02-12-2026")
        self.assertEqual((cambio["version"], cambio["nueva"]), (2, True))

    def test_los_datos_de_otro_check_no_cuentan(self):
        antes = piezas.estado(self.root, self.CHECK)["huella"]
        self.escribir(".claude/checks/otro.dat", "x\n")
        self.escribir(".claude/checks/build_extra.dat", "x\n")
        self.assertEqual(piezas.estado(self.root, self.CHECK)["huella"], antes)

    def test_la_foto_dice_que_datos_entraron_en_la_huella(self):
        self.escribir(".claude/checks/build.dat", "umbral=3\n")
        check = piezas.foto(self.root, None)["checks"][0]
        self.assertEqual(check["datos"], ["build.dat"])

    def test_solo_los_checks_llevan_datos(self):
        self.escribir(".claude/agents/agent-x.dat", "x\n")
        self.assertEqual(piezas.estado(self.root, AGENTE)["huella"],
                         piezas.huella(self.root / AGENTE))
        self.assertNotIn("datos", piezas.estado(self.root, AGENTE))


class TestFoto(Base):
    def test_foto_trae_agente_reglas_y_checks(self):
        piezas.registrar(self.root, AGENTE, "v1", "01-12-2026")
        foto = piezas.foto(self.root, "agent-x")
        self.assertEqual((foto["agente"]["nombre"], foto["agente"]["version"]), ("agent-x", 1))
        self.assertTrue(foto["agente"]["registrada"])
        self.assertEqual(foto["reglas"]["ruta"], ".claude/rules.json")
        self.assertIsNone(foto["reglas"]["version"])
        self.assertEqual([c["ruta"] for c in foto["checks"]], [".claude/checks/build.py"],
                         "los módulos privados (_x.py) no son checks")

    def test_foto_sin_agente_o_con_uno_que_no_existe(self):
        self.assertIsNone(piezas.foto(self.root, None)["agente"])
        self.assertIsNone(piezas.foto(self.root, "fantasma")["agente"])

    def test_foto_no_escribe_nada(self):
        piezas.foto(self.root, "agent-x")
        self.assertFalse(piezas.ruta(self.root).exists())


class TestCli(Base):
    def test_registrar_pieza(self):
        resultado = correr("registrar-pieza", *self.p, "--pieza", AGENTE, "--nota", "inicial")
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertIn(f"{AGENTE} v1", resultado.stdout)
        repetido = correr("registrar-pieza", *self.p, "--pieza", AGENTE, "--nota", "otra")
        self.assertIn("sin cambios desde esa versión", repetido.stdout)
        self.assertEqual(len(piezas.leer(self.root)["piezas"][AGENTE]["cambios"]), 1)

    def test_registrar_pieza_rechaza(self):
        casos = ((["--pieza", "no/existe.md", "--nota", "n"], "no existe"),
                 (["--pieza", AGENTE, "--nota", "  "], "--nota"),
                 (["--pieza", AGENTE, "--nota", "n", "--leccion", "h1"], "TICKET/fase_N/hN"))
        for args, esperado in casos:
            with self.subTest(args=args):
                resultado = correr("registrar-pieza", *self.p, *args)
                self.assertEqual(resultado.returncode, 1)
                self.assertIn(esperado, resultado.stderr)

    def _leccion_aprobada(self) -> None:
        biblioteca.escribir_entrada(self.root, "ISR-7", "fase_1", {
            "id": "h1", "estado": "aprobado", "senal": "s", "leccion": "l",
            "componente": "agente", "dimension": "dominio", "origen": "reflector"},
            fecha="01-12-2026")

    def test_hallazgo_hecho_con_pieza_registra_la_version(self):
        self._leccion_aprobada()
        piezas.registrar(self.root, AGENTE, "v1", "01-12-2026")
        self.escribir(AGENTE, "# agente\ntodo listado lleva X-Total-Count\n")
        resultado = correr("hallazgo-hecho", *self.p, "--id", REF, "--nota", "regla nueva",
                           "--pieza", AGENTE, "--pieza", ".claude/rules.json")
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertIn(f"{AGENTE} v2", resultado.stdout)
        self.assertIn(".claude/rules.json v1", resultado.stdout)
        implementada = biblioteca.leer_entrada(self.root, REF)["implementada"]
        self.assertIn("regla nueva", implementada)
        self.assertIn(f"{AGENTE} v2", implementada)
        ultimo = piezas.leer(self.root)["piezas"][AGENTE]["cambios"][-1]
        self.assertEqual(ultimo["lecciones"], [REF])
        indice = (biblioteca.biblioteca_dir(self.root) / "INDEX.md").read_text(encoding="utf-8")
        self.assertRegex(indice, r"\(implementada \d\d-\d\d-\d{4}\)")

    def test_hallazgo_hecho_con_pieza_mala_no_marca_la_leccion(self):
        self._leccion_aprobada()
        resultado = correr("hallazgo-hecho", *self.p, "--id", REF, "--nota", "n",
                           "--pieza", ".claude/agents/fantasma.md")
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("--pieza", resultado.stderr)
        self.assertEqual(biblioteca.leer_entrada(self.root, REF)["implementada"], "")
        self.assertFalse(piezas.ruta(self.root).exists())

    def test_hallazgo_hecho_sin_pieza_sigue_igual(self):
        self._leccion_aprobada()
        resultado = correr("hallazgo-hecho", *self.p, "--id", REF, "--nota", "commit abc")
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertTrue(biblioteca.leer_entrada(self.root, REF)["implementada"]
                        .endswith("commit abc"))
        self.assertFalse(piezas.ruta(self.root).exists())


if __name__ == "__main__":
    unittest.main()
