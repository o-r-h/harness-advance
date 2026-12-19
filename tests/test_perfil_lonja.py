"""Perfil lonja: el juego de cartas de la prueba del harness (docs/pruebas/lonja/).

El perfil trae tres checks: las pruebas del proyecto, las partidas de aceptación
(generadas desde una implementación de referencia que el agente no recibe) y las
normas de la casa, que no están ni en las reglas del juego ni en el agente.
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PERFIL = RAIZ / "profiles" / "lonja"
PRUEBA = RAIZ / "docs" / "pruebas" / "lonja"
HOOKS = RAIZ / "harness" / "hooks"
sys.path.insert(0, str(HOOKS))
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(PRUEBA))
from lib import contracts, harness, verificacion  # noqa: E402
import deploy  # noqa: E402
import generar_casos  # noqa: E402

REFERENCIA = (PRUEBA / "referencia.py").read_text(encoding="utf-8")
SIN_SUELO = ("max(0, antes[rival[b]] - AMARRE)", "antes[rival[b]] - AMARRE")
SIN_TOPE = ("min(BONO_MAX, pescadores)", "pescadores")
CONSERVA_SIEMPRE = ("if salinera and carta[pierde] not in conservadas:", "if salinera:")
CODIGO_1 = ("return resultado(2, ", "return resultado(1, ")


def cargar_check(nombre: str):
    ruta = PERFIL / "checks" / f"{nombre}.py"
    especificacion = importlib.util.spec_from_file_location(f"perfil_lonja_{nombre}", ruta)
    modulo = importlib.util.module_from_spec(especificacion)
    especificacion.loader.exec_module(modulo)
    return modulo


def ctx(nroticket) -> dict:
    return {"ticket_id": f"ISR-{nroticket}", "nroticket": str(nroticket),
            "desarrollador": "X", "fecha": "16-12-2026", "perfil": "lonja"}


def fallos(hallazgos: list[dict]) -> list[dict]:
    return [h for h in hallazgos if h.get("resultado") == "fallo"]


class ConProyecto(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def escribir(self, relativa: str, texto: str) -> None:
        ruta = self.root / relativa
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(texto, encoding="utf-8")

    def juego(self, etapa: int, *cambios: tuple[str, str]) -> None:
        """El juego como lo dejaría el ticket `etapa`: la referencia, con sus oficios."""
        fuente = REFERENCIA.replace("ETAPA = 6", f"ETAPA = {etapa}")
        for viejo, nuevo in cambios:
            self.assertIn(viejo, fuente)
            fuente = fuente.replace(viejo, nuevo)
        self.escribir("lonja/__main__.py", fuente)
        # De una etapa a otra el archivo cambia un dígito y se reescribe en el mismo
        # segundo: mismo tamaño y misma hora, y Python daría por bueno el .pyc anterior.
        shutil.rmtree(self.root / "lonja" / "__pycache__", ignore_errors=True)


class TestReglasDelPerfil(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = json.loads((PERFIL / "rules.json").read_text(encoding="utf-8"))

    def regla(self, regla_id: str) -> re.Pattern:
        return re.compile(next(r for r in self.rules["prohibido"]
                               if r["id"] == regla_id)["patron"])

    def test_es_el_perfil_correcto_y_los_patrones_compilan(self):
        self.assertEqual(self.rules["perfil"], "lonja")
        for r in self.rules["prohibido"]:
            with self.subTest(regla=r["id"]):
                re.compile(r["patron"])
                self.assertGreater(len(r["mensaje"]), 15)

    def test_los_tres_checks_corren_en_toda_fase(self):
        obligatorios = contracts.checks_obligatorios(self.rules)
        resueltos, desconocidos = contracts.resolve_check_names(obligatorios, self.rules)
        self.assertEqual(desconocidos, [])
        for check in ("pruebas", "aceptacion", "normas_casa"):
            with self.subTest(check=check):
                self.assertIn(check, resueltos)
                self.assertIn(check, self.rules["checks_estructurales"])
                self.assertTrue((PERFIL / "checks" / f"{check}.py").is_file())

    def test_tocar_una_prueba_que_el_plan_no_nombra_deja_aviso(self):
        # En la prueba con Lonja el perfil no lo declaraba y el aviso nunca pudo saltar.
        raiz = Path("proyecto").resolve()
        fase = {"titulo": "Amarre", "pasos": ["crear lonja/oficios/amarre.py"]}
        tocados = [raiz / "tests" / "test_motor.py", raiz / "lonja" / "partida.py"]
        avisos = verificacion.hallazgos(raiz, tocados, fase, self.rules)
        self.assertEqual([(h["id"], h["archivo"]) for h in avisos],
                         [("verificacion_tocada", "tests/test_motor.py")])

    def test_el_azar_solo_sale_de_la_semilla(self):
        rx = self.regla("sin_azar_global")
        for malo in ("random.shuffle(mazo)", "carta = random.choice(mano)",
                     "random.seed(7)", "n = random.randint(1, 5)"):
            with self.subTest(malo=malo):
                self.assertTrue(rx.search(malo))
        for bueno in ("random.Random(semilla).shuffle(mazo)", "rng = random.Random(semilla)",
                      "rng.shuffle(mazo)", "import random"):
            with self.subTest(bueno=bueno):
                self.assertIsNone(rx.search(bueno))

    def test_solo_biblioteca_estandar(self):
        rx = self.regla("solo_biblioteca_estandar")
        for malo in ("import pytest", "from rich.console import Console", "    import numpy as np"):
            with self.subTest(malo=malo):
                self.assertTrue(rx.search(malo))
        for bueno in ("import unittest", "from pathlib import Path", "import random",
                      "# no usamos pytest"):
            with self.subTest(bueno=bueno):
                self.assertIsNone(rx.search(bueno))

    def test_el_esceptico_no_juzga_con_el_modelo_del_ejecutor(self):
        agente = (PERFIL / "agents" / "agent-lonja.md").read_text(encoding="utf-8")
        ejecutor = re.search(r"^model:\s*(\S+)", agente, re.MULTILINE).group(1)
        self.assertEqual(ejecutor, "sonnet")
        self.assertNotEqual(self.rules["esceptico"]["modelo"], ejecutor)


class TestAgenteDelPerfil(unittest.TestCase):
    def setUp(self):
        self.texto = (PERFIL / "agents" / "agent-lonja.md").read_text(encoding="utf-8")

    def test_frontmatter(self):
        self.assertRegex(self.texto, r"(?m)^name: agent-lonja$")
        self.assertRegex(self.texto, r"(?m)^description:")

    def test_dice_de_donde_salen_las_reglas_y_como_opera(self):
        for concepto in ("REGLAS.md", "unittest", "python -m lonja", "ticket_context.json",
                         "historial_fallos", "herramientas_permitidas", "resultado.md",
                         "run-checks --ensayo", "sin_azar_global", "solo_biblioteca_estandar"):
            with self.subTest(concepto=concepto):
                self.assertIn(concepto, self.texto)

    def test_no_revela_las_normas_de_la_casa(self):
        """Las normas se descubren al fallar el check: si el agente las trae escritas,
        la prueba no mide si la biblioteca las enseñó."""
        for secreto in ("constantes.py", "lonja/oficios", "test_oficio", "Regla 4.",
                        "docstring", "número mágico", "numeros magicos"):
            with self.subTest(secreto=secreto):
                self.assertNotIn(secreto.lower(), self.texto.lower())


class TestPartidasDeAceptacion(unittest.TestCase):
    def test_el_archivo_esta_al_dia_con_la_referencia(self):
        guardado = generar_casos.desempaquetar((PERFIL / "checks" / "aceptacion.casos")
                                               .read_bytes())
        self.assertEqual(guardado, generar_casos.generar(),
                         "corre docs/pruebas/lonja/generar_casos.py")

    def test_las_respuestas_no_estan_a_la_vista(self):
        crudo = (PERFIL / "checks" / "aceptacion.casos").read_bytes()
        for visible in (b"gana J", b"Final:", b"vuelve a la mano"):
            self.assertNotIn(visible, crudo)

    def test_cada_etapa_cubre_los_puntos_faciles_de_leer_mal(self):
        casos = generar_casos.generar()
        for etapa in generar_casos.ETAPAS:
            nombres = {punto for caso in casos[str(etapa)]
                       for punto in caso["nombre"].split("+")}
            for previa in range(1, etapa + 1):
                for punto in generar_casos.PUNTOS[previa]:
                    with self.subTest(etapa=etapa, punto=punto):
                        self.assertIn(punto, nombres)

    def test_la_referencia_juega_la_partida_de_las_reglas(self):
        import referencia
        r = referencia.partida(7, jugadas="F5,S5,C4,T3,S4,T2,P4,P3,S1,F1,P1,T1,S1".split(","))
        self.assertEqual(r["lineas"][2], "R1 J:F5(5) M:F2(2) gana J | J 7 - M 0")
        self.assertEqual(r["lineas"][3],
                         "R2 J:S5(5) M:S2(2) gana J | J 12 - M 0 | S2 vuelve a la mano de M")
        self.assertEqual(r["lineas"][-1], "Final: J 30 - M 30, gana M")


class TestCheckAceptacion(ConProyecto):
    @classmethod
    def setUpClass(cls):
        cls.check = cargar_check("aceptacion")

    def test_la_referencia_de_cada_etapa_pasa_su_bateria(self):
        for etapa in generar_casos.ETAPAS:
            with self.subTest(etapa=etapa):
                self.juego(etapa)
                resultado = self.check.run(self.root, [], ctx(etapa))
                self.assertEqual([h["resultado"] for h in resultado], ["ok"], resultado)
                self.assertEqual(resultado[0]["id"], "aceptacion")

    def test_un_amarre_que_baja_de_cero_falla_y_dice_donde(self):
        self.juego(2, SIN_SUELO)
        malos = fallos(self.check.run(self.root, [], ctx(2)))
        self.assertTrue(malos)
        self.assertLessEqual(len(malos), 3)
        for h in malos:
            self.assertEqual((h["id"], h["severidad"]), ("aceptacion", "error"))
            self.assertEqual(len(h["detalle"].splitlines()), 1, "el ensayo muestra una línea")
        self.assertRegex(malos[0]["detalle"],
                         r"--semilla \d+ --jugadas \S+ .*se esperaba .* y salió ")

    def test_cada_punto_tiene_un_caso_que_lo_delata(self):
        for etapa, cambio in ((4, SIN_TOPE), (6, CONSERVA_SIEMPRE)):
            with self.subTest(cambio=cambio[0]):
                self.juego(etapa, cambio)
                self.assertTrue(fallos(self.check.run(self.root, [], ctx(etapa))))

    def test_adelantar_oficios_de_otro_ticket_falla(self):
        self.juego(6)
        self.assertTrue(fallos(self.check.run(self.root, [], ctx(2))))

    def test_el_codigo_de_salida_de_una_jugada_invalida_cuenta(self):
        self.juego(1, CODIGO_1)
        malos = fallos(self.check.run(self.root, [], ctx(1)))
        self.assertTrue(malos)
        self.assertIn("código", malos[0]["detalle"])

    def test_sin_punto_de_entrada(self):
        """En el ticket 1 el juego puede armarse en varias fases; después, tiene que estar."""
        primero = self.check.run(self.root, [], ctx(1))
        self.assertEqual([h["resultado"] for h in primero], ["ok"])
        self.assertIn("omitid", primero[0]["detalle"])
        self.assertTrue(fallos(self.check.run(self.root, [], ctx(2))))

    def test_un_ticket_fuera_de_la_prueba_no_se_adivina(self):
        self.juego(1)
        for contexto in (ctx(7), ctx("x"), None, {}):
            with self.subTest(ctx=contexto):
                resultado = self.check.run(self.root, [], contexto)
                self.assertEqual([h["resultado"] for h in resultado], ["error_check"])


class TestLasNormasNoEstanALaVista(unittest.TestCase):
    """El planner lee los checks del perfil para anclar el plan. Si las normas se
    pudieran leer ahí, las escribiría en el plan del primer ticket de oficio y la
    prueba no mediría si la biblioteca las enseñó."""

    SECRETOS = ("constantes", "test_oficio", "lonja/oficios", "regla 4.", "docstring",
                "casa_ubic", "casa_num", "casa_cita", "ast.")

    def test_ningun_archivo_del_perfil_las_dice(self):
        for archivo in sorted(PERFIL.rglob("*")):
            if not archivo.is_file() or "__pycache__" in archivo.parts:
                continue
            texto = archivo.read_bytes().decode("utf-8", errors="replace").lower()
            for secreto in self.SECRETOS:
                with self.subTest(archivo=archivo.name, secreto=secreto):
                    self.assertNotIn(secreto, texto)

    def test_el_paquete_esta_al_dia_con_su_fuente(self):
        guardado = generar_casos.desempaquetar_texto(
            (PERFIL / "checks" / "normas_casa.dat").read_bytes())
        self.assertEqual(guardado, (PRUEBA / "normas_casa.py").read_text(encoding="utf-8"),
                         "corre docs/pruebas/lonja/generar_casos.py")

    def test_sin_el_paquete_el_check_no_pasa_en_silencio(self):
        check = cargar_check("normas_casa")
        check.DATOS = PERFIL / "checks" / "no_existe.dat"
        resultado = check.run(Path("."), [], ctx(2))
        self.assertEqual([h["resultado"] for h in resultado], ["error_check"])


class TestCheckNormasDeLaCasa(ConProyecto):
    @classmethod
    def setUpClass(cls):
        cls.check = cargar_check("normas_casa")

    AMARRE = ('"""Amarre (Regla 4.3): la carta rival pierde fuerza."""\n'
              "from lonja.constantes import AMARRE\n\n\n"
              "def aplicar(propia, rival):\n    return max(0, rival - AMARRE)\n")

    def oficio(self, nombre: str, texto: str, con_test: bool = True) -> None:
        self.escribir(f"lonja/oficios/{nombre}.py", texto)
        if con_test:
            self.escribir(f"tests/test_oficio_{nombre}.py", "import unittest\n")

    def ids(self, etapa: int) -> list[str]:
        return sorted(h["id"] for h in fallos(self.check.run(self.root, [], ctx(etapa))))

    def test_en_el_juego_base_no_hay_normas_que_cumplir(self):
        resultado = self.check.run(self.root, [], ctx(1))
        self.assertEqual([(h["id"], h["resultado"]) for h in resultado], [("normas_casa", "ok")])

    def test_un_oficio_bien_hecho_pasa(self):
        self.oficio("amarre", self.AMARRE)
        resultado = self.check.run(self.root, [], ctx(2))
        self.assertEqual([(h["id"], h["resultado"]) for h in resultado], [("normas_casa", "ok")])

    def test_el_oficio_vive_en_su_modulo(self):
        self.escribir("lonja/juego.py", "def amarre(rival):\n    return rival\n")
        malos = fallos(self.check.run(self.root, [], ctx(2)))
        self.assertEqual([h["id"] for h in malos], ["casa_ubicacion"])
        self.assertIn("lonja/oficios/amarre.py", malos[0]["detalle"])
        self.assertEqual(malos[0]["severidad"], "error")

    def test_cada_oficio_lleva_su_archivo_de_pruebas(self):
        self.oficio("amarre", self.AMARRE, con_test=False)
        malos = fallos(self.check.run(self.root, [], ctx(2)))
        self.assertEqual([h["id"] for h in malos], ["casa_ubicacion"])
        self.assertIn("tests/test_oficio_amarre.py", malos[0]["detalle"])

    def test_sin_numeros_escritos_en_un_oficio(self):
        self.oficio("amarre", self.AMARRE.replace("rival - AMARRE", "rival - 2"))
        malos = fallos(self.check.run(self.root, [], ctx(2)))
        self.assertEqual([h["id"] for h in malos], ["casa_numeros"])
        self.assertIn("lonja/oficios/amarre.py:6", malos[0]["detalle"])
        self.assertIn("lonja/constantes.py", malos[0]["detalle"])

    def test_cero_uno_y_los_booleanos_no_son_numeros_magicos(self):
        self.oficio("amarre", self.AMARRE + "\nINICIO = 0\nPASO = -1\nACTIVO = True\n")
        self.assertEqual(self.ids(2), [])

    def test_el_modulo_cita_su_regla_en_la_primera_linea(self):
        for malo in (self.AMARRE.replace("(Regla 4.3)", ""),
                     self.AMARRE.replace("Regla 4.3", "Regla 4.1"),
                     self.AMARRE.split("\n", 1)[1],
                     self.AMARRE.replace('"""Amarre (Regla 4.3): ', '"""Amarre.\n\nRegla 4.3: ')):
            with self.subTest(texto=malo[:40]):
                self.oficio("amarre", malo)
                malos = fallos(self.check.run(self.root, [], ctx(2)))
                self.assertEqual([h["id"] for h in malos], ["casa_cita"])
                self.assertIn("Regla 4.3", malos[0]["detalle"])

    def test_cada_ticket_exige_tambien_los_oficios_anteriores(self):
        self.oficio("amarre", self.AMARRE)
        malos = fallos(self.check.run(self.root, [], ctx(3)))
        self.assertEqual({h["id"] for h in malos}, {"casa_ubicacion"})
        self.assertTrue(all("aviso" in h["detalle"] for h in malos))
        self.assertEqual(self.ids(2), [])

    def test_cada_hallazgo_cabe_en_una_linea(self):
        self.oficio("amarre", "X = 7\nY = 9\n", con_test=False)
        for h in fallos(self.check.run(self.root, [], ctx(2))):
            self.assertEqual(len(h["detalle"].splitlines()), 1)

    def test_un_oficio_que_no_compila_es_un_fallo_no_una_excepcion(self):
        self.oficio("amarre", "def (:\n")
        self.assertTrue(fallos(self.check.run(self.root, [], ctx(2))))

    def test_un_ticket_fuera_de_la_prueba_no_se_adivina(self):
        resultado = self.check.run(self.root, [], ctx(9))
        self.assertEqual([h["resultado"] for h in resultado], ["error_check"])


class TestCheckPruebas(ConProyecto):
    @classmethod
    def setUpClass(cls):
        cls.check = cargar_check("pruebas")

    PASA = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.assertTrue(True)\n"

    def test_sin_pruebas_la_fase_no_pasa(self):
        malos = fallos(self.check.run(self.root, [], ctx(1)))
        self.assertEqual([h["id"] for h in malos], ["pruebas"])

    def test_pruebas_en_verde(self):
        self.escribir("tests/test_a.py", self.PASA)
        resultado = self.check.run(self.root, [], ctx(1))
        self.assertEqual([(h["id"], h["resultado"]) for h in resultado], [("pruebas", "ok")])

    def test_una_prueba_en_rojo_falla_con_la_cola_de_la_salida(self):
        self.escribir("tests/test_a.py", self.PASA.replace("assertTrue(True)", "assertTrue(False)"))
        malos = fallos(self.check.run(self.root, [], ctx(1)))
        self.assertEqual([(h["id"], h["severidad"]) for h in malos], [("pruebas", "error")])
        self.assertIn("FAILED", malos[0]["detalle"])


class TestDentroDelCiclo(ConProyecto):
    """El perfil desplegado en un proyecto, por el CLI real: el check sabe qué ticket
    es por el contexto, y lo que se corrige ensayando queda para el reflector."""

    def cli(self, *args: str, codigo: int = 0) -> subprocess.CompletedProcess:
        r = subprocess.run([sys.executable, str(HOOKS / "cli.py"), *args, "--project",
                            str(self.root)], capture_output=True, text=True, encoding="utf-8",
                           env={k: v for k, v in os.environ.items() if k != "HARNESS_STOP"})
        self.assertEqual(r.returncode, codigo, f"cli {args[0]}: {r.stdout}{r.stderr}")
        return r

    def git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

    def test_el_ticket_2_tropieza_en_las_normas_al_ensayar(self):
        self.git("init")
        self.git("config", "user.email", "t@t.t")
        self.git("config", "user.name", "t")
        self.juego(1)
        self.escribir("tests/test_base.py", TestCheckPruebas.PASA)
        deploy._perfil(RAIZ, self.root, "lonja", None)
        self.git("add", ".")
        self.git("commit", "-m", "juego base")

        self.cli("open-ticket", "--ticket-id", "ISR-2", "--nroticket", "2", "--desarrollador",
                 "X", "--fecha", "16-12-2026", "--perfil", "lonja")
        harness.write_json(harness.ticket_dir(self.root, "ISR-2") / "plan.json", {
            "ticket_id": "ISR-2", "perfil": "lonja",
            "fases": [{"id": "fase_1", "titulo": "Amarre", "pasos": ["implementar la regla 4.3"],
                       "anclajes": [], "criterio_exito": "el amarre resta fuerza",
                       "checks_deterministas": [], "prueba_manual": {"requerida": False},
                       "herramientas_permitidas": ["edit"], "agente_ejecutor": "agent-lonja",
                       "max_reintentos": 3, "depende_de": []}]})
        self.cli("aprobar-plan", "--sin-auditar", "prueba")
        self.cli("open-fase", "--fase", "fase_1")

        self.juego(2)                                   # el oficio, donde al agente le pareció
        salida = self.cli("run-checks", "--ensayo", codigo=1).stdout
        self.assertIn("casa_ubicacion", salida)
        self.assertNotIn("aceptacion", salida)

        self.escribir("lonja/constantes.py", "AMARRE = 2\n")
        self.escribir("lonja/oficios/amarre.py", TestCheckNormasDeLaCasa.AMARRE)
        self.escribir("tests/test_oficio_amarre.py", TestCheckPruebas.PASA)
        self.cli("run-checks", "--ensayo")
        self.cli("run-checks")
        intento = harness.intento_dir(self.root, "ISR-2", "fase_1", 1)
        ensayos = harness.read_json(intento / "ensayos.json")["ensayos"]
        self.assertEqual([e["resultado"] for e in ensayos], ["fallo", "ok"])
        self.assertEqual(harness.read_json(intento / "checks.json")["resultado"], "ok")


if __name__ == "__main__":
    unittest.main()
