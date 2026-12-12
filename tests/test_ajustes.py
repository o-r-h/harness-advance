"""Los ajustes del proyecto: con qué modelo corre cada subagente y los topes del ciclo.

Viven en `<proyecto>/.claude/ajustes.json` y los escribe `ajustes`, con los valores
que tecleó el humano. Sin archivo vale lo de siempre: cada agente con el modelo de su
definición y los topes que traía el código. No se piden al abrir la sesión: son
perillas de la verificación, y lo que se compara entre fases tiene que quedar escrito.
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
CLI = RAIZ / "harness" / "hooks" / "cli.py"
sys.path.insert(0, str(RAIZ / "harness" / "hooks"))
from lib import ajustes, auditoria_plan, contracts, doctor, harness  # noqa: E402


def correr(*args: str, anfitrion: str | None = None) -> subprocess.CompletedProcess:
    entorno = {k: v for k, v in os.environ.items() if k != "HARNESS_ANFITRION"}
    if anfitrion:
        entorno["HARNESS_ANFITRION"] = anfitrion
    return subprocess.run([sys.executable, str(CLI), *args], capture_output=True,
                          text=True, encoding="utf-8", env=entorno)


class ConProyecto(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / ".claude").mkdir()
        harness.write_json(self.root / ".claude" / "rules.json", {"perfil": "p"})
        self.archivo = self.root / ".claude" / "ajustes.json"

    def cli(self, *args: str, anfitrion: str | None = None) -> subprocess.CompletedProcess:
        return correr(*args, "--project", str(self.root), anfitrion=anfitrion)

    def guardar(self, config) -> None:
        harness.write_json(self.archivo, config)


class TestSinAjustes(ConProyecto):
    def test_los_topes_son_los_de_siempre(self):
        self.assertEqual(ajustes.limite(self.root, "ensayos"), contracts.MAX_ENSAYOS)
        self.assertEqual(ajustes.limite(self.root, "devoluciones_probador"),
                         contracts.MAX_DEVOLUCIONES_PROBADOR)
        self.assertEqual(ajustes.limite(self.root, "rondas_auditoria"),
                         auditoria_plan.MAX_RONDAS)

    def test_ningun_rol_tiene_modelo_fijado(self):
        for rol in ajustes.ROLES:
            with self.subTest(rol=rol):
                self.assertIsNone(ajustes.modelo(self.root, rol))

    def test_los_roles_son_los_subagentes_del_harness(self):
        agentes = {a.stem for a in (RAIZ / "harness" / "agents").glob("*.md")}
        self.assertEqual({ajustes.AGENTE[rol] for rol in ajustes.ROLES}, agentes)

    def test_un_tope_que_no_existe_es_un_error_de_quien_llama(self):
        with self.assertRaises(KeyError):
            ajustes.limite(self.root, "paciencia")


class TestAplicar(unittest.TestCase):
    def aplicar(self, *pares: str, sobre: dict | None = None):
        return ajustes.aplicar(sobre or {}, list(pares))

    def test_un_tope_y_un_modelo(self):
        config, errores = self.aplicar("ensayos=5", "esceptico=opus")
        self.assertEqual(errores, [])
        self.assertEqual(config, {"limites": {"ensayos": 5}, "modelos": {"esceptico": "opus"}})

    def test_conserva_lo_que_no_se_nombra(self):
        config, _ = self.aplicar("auditor=sonnet", sobre={"limites": {"ensayos": 5}})
        self.assertEqual(config, {"limites": {"ensayos": 5}, "modelos": {"auditor": "sonnet"}})

    def test_defecto_quita_el_ajuste(self):
        config, errores = self.aplicar("ensayos=defecto", "auditor=defecto", sobre={
            "limites": {"ensayos": 5}, "modelos": {"auditor": "sonnet"}})
        self.assertEqual((config, errores), ({}, []))

    def test_acepta_un_modelo_con_proveedor(self):
        config, errores = self.aplicar("reflector=cuenta/GLM-5.4$max")
        self.assertEqual(errores, [])
        self.assertEqual(config["modelos"]["reflector"], "cuenta/GLM-5.4$max")

    def test_rechaza_una_clave_que_no_existe_y_dice_cuales_hay(self):
        _, errores = self.aplicar("paciencia=9")
        self.assertEqual(len(errores), 1)
        for clave in (*ajustes.LIMITES, *ajustes.ROLES):
            with self.subTest(clave=clave):
                self.assertIn(clave, errores[0])

    def test_el_ejecutor_no_es_un_ajuste_y_dice_donde_se_cambia(self):
        _, errores = self.aplicar("ejecutor=sonnet")
        self.assertIn("model:", errores[0])

    def test_rechaza_un_tope_fuera_de_rango_o_que_no_es_un_numero(self):
        for par in ("ensayos=0", "ensayos=99", "ensayos=muchos", "rondas_auditoria=0",
                    "devoluciones_probador=-1", "ensayos=2.5"):
            with self.subTest(par=par):
                self.assertTrue(self.aplicar(par)[1])

    def test_cero_devoluciones_es_valido_el_probador_ya_no_devuelve(self):
        config, errores = self.aplicar("devoluciones_probador=0")
        self.assertEqual((config, errores), ({"limites": {"devoluciones_probador": 0}}, []))

    def test_rechaza_un_modelo_que_no_es_alias_ni_proveedor_modelo(self):
        self.assertTrue(self.aplicar("auditor=el mejor")[1])
        self.assertTrue(self.aplicar("auditor=gpt")[1])

    def test_rechaza_lo_que_no_es_clave_valor(self):
        self.assertTrue(self.aplicar("ensayos")[1])
        self.assertTrue(self.aplicar("=5")[1])

    def test_con_un_error_no_cambia_nada(self):
        antes = {"limites": {"ensayos": 5}}
        config, errores = self.aplicar("ensayos=4", "paciencia=9", sobre=antes)
        self.assertTrue(errores)
        self.assertEqual(config, antes)


class TestArchivoRoto(ConProyecto):
    def test_un_json_roto_se_dice_y_valen_los_topes_de_siempre(self):
        self.archivo.write_text("{no es json", encoding="utf-8")
        config, errores = ajustes.estado(self.root)
        self.assertIsNone(config)
        self.assertTrue(errores)
        self.assertEqual(ajustes.limite(self.root, "ensayos"), contracts.MAX_ENSAYOS)
        self.assertIsNone(ajustes.modelo(self.root, "auditor"))

    def test_un_ajuste_editado_a_mano_fuera_de_rango_no_vale(self):
        self.guardar({"limites": {"ensayos": 500}})
        self.assertTrue(ajustes.estado(self.root)[1])
        self.assertEqual(ajustes.limite(self.root, "ensayos"), contracts.MAX_ENSAYOS)

    def test_una_seccion_o_una_clave_desconocida_se_rechaza(self):
        for config in ({"limite": {"ensayos": 5}}, {"limites": {"paciencia": 5}},
                       {"modelos": {"ejecutor": "opus"}}, {"modelos": ["opus"]}, [1]):
            with self.subTest(config=config):
                self.assertTrue(ajustes.validar(config))


class TestComandoAjustes(ConProyecto):
    def test_sin_perfil_no_hay_donde_guardar(self):
        (self.root / ".claude" / "rules.json").unlink()
        r = self.cli("ajustes", "ensayos=5")
        self.assertEqual(r.returncode, 1)
        self.assertIn("perfil", r.stderr)

    def test_sin_argumentos_muestra_cada_ajuste_con_su_valor_por_defecto(self):
        r = self.cli("ajustes")
        self.assertEqual(r.returncode, 0, r.stderr)
        for clave in (*ajustes.LIMITES, *ajustes.ROLES):
            with self.subTest(clave=clave):
                self.assertIn(clave, r.stdout)
        self.assertIn("por defecto", r.stdout)
        self.assertFalse(self.archivo.exists())

    def test_guarda_lo_que_se_le_pasa_y_lo_muestra(self):
        r = self.cli("ajustes", "ensayos=5", "esceptico=opus")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(harness.read_json(self.archivo),
                         {"limites": {"ensayos": 5}, "modelos": {"esceptico": "opus"}})
        self.assertRegex(r.stdout, r"ensayos\W+5")
        self.assertRegex(r.stdout, r"esceptico\W+opus")
        self.assertEqual(ajustes.limite(self.root, "ensayos"), 5)
        self.assertEqual(ajustes.modelo(self.root, "esceptico"), "opus")

    def test_un_valor_invalido_no_guarda_nada(self):
        r = self.cli("ajustes", "ensayos=5", "paciencia=9")
        self.assertEqual(r.returncode, 1)
        self.assertIn("paciencia", r.stderr)
        self.assertFalse(self.archivo.exists())

    def test_quitar_el_ultimo_ajuste_quita_el_archivo(self):
        self.cli("ajustes", "ensayos=5")
        r = self.cli("ajustes", "ensayos=defecto")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(self.archivo.exists())

    def test_restablecer_vuelve_a_lo_de_siempre(self):
        self.cli("ajustes", "ensayos=5", "auditor=sonnet")
        r = self.cli("ajustes", "--restablecer")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(self.archivo.exists())
        self.assertIn("por defecto", r.stdout)

    def test_sobre_un_archivo_roto_no_escribe_y_dice_como_salir(self):
        self.archivo.write_text("{no es json", encoding="utf-8")
        r = self.cli("ajustes", "ensayos=5")
        self.assertEqual(r.returncode, 1)
        self.assertIn("--restablecer", r.stderr)
        self.assertEqual(self.archivo.read_text(encoding="utf-8"), "{no es json")

    def test_en_zcode_avisa_que_el_modelo_no_se_aplica_desde_aqui(self):
        r = self.cli("ajustes", "auditor=sonnet", anfitrion="zcode")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ZCode", r.stdout)
        self.assertIn("desplegar", r.stdout)


class TestModeloDeCadaAgente(ConProyecto):
    def test_sin_ajuste_no_imprime_modelo(self):
        r = self.cli("modelo-agente", "auditor")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "")
        self.assertIn("sin `model`", r.stderr)

    def test_con_ajuste_imprime_solo_el_modelo(self):
        self.guardar({"modelos": {"auditor": "sonnet", "curador": "haiku"}})
        for rol, modelo in (("auditor", "sonnet"), ("curador", "haiku")):
            with self.subTest(rol=rol):
                r = self.cli("modelo-agente", rol)
                self.assertEqual((r.returncode, r.stdout.strip()), (0, modelo))

    def test_el_del_esceptico_se_pregunta_con_su_propio_subcomando(self):
        r = self.cli("modelo-agente", "esceptico")
        self.assertEqual(r.returncode, 1)
        self.assertIn("modelo-esceptico", r.stderr)

    def test_un_rol_que_no_existe_se_rechaza(self):
        self.assertNotEqual(self.cli("modelo-agente", "ejecutor").returncode, 0)

    def test_en_zcode_no_imprime_modelo_y_dice_por_que(self):
        self.guardar({"modelos": {"auditor": "sonnet"}})
        r = self.cli("modelo-agente", "auditor", anfitrion="zcode")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, ""))
        self.assertIn("definición", r.stderr)
        self.assertIn("sonnet", r.stderr)

    def test_con_los_ajustes_rotos_no_imprime_modelo_y_lo_dice(self):
        self.archivo.write_text("{no es json", encoding="utf-8")
        r = self.cli("modelo-agente", "auditor")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, ""))
        self.assertIn("ajustes.json", r.stderr)


class TestModeloDelEsceptico(ConProyecto):
    def preguntar(self, ejecutor: str = "opus") -> subprocess.CompletedProcess:
        return self.cli("modelo-esceptico", "--ejecutor", ejecutor)

    def test_sin_ajuste_sigue_juzgando_otro_modelo_que_el_ejecutor(self):
        self.assertEqual(self.preguntar("opus").stdout.strip(), "sonnet")

    def test_el_ajuste_del_proyecto_fija_con_cual_juzga(self):
        self.guardar({"modelos": {"esceptico": "haiku"}})
        self.assertEqual(self.preguntar("opus").stdout.strip(), "haiku")

    def test_si_el_fijado_es_el_mismo_que_ejecuto_lo_avisa_sin_impedirlo(self):
        self.guardar({"modelos": {"esceptico": "opus"}})
        r = self.preguntar("claude-opus-5-5")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "opus"))
        self.assertIn("mismo modelo", r.stderr)
        self.assertNotIn("mismo modelo", self.preguntar("sonnet").stderr)

    def test_el_resumen_dice_que_el_esceptico_por_defecto_juzga_con_otro(self):
        self.assertRegex(self.cli("ajustes").stdout, r"esceptico: .*otro modelo")

    def test_el_ajuste_del_proyecto_manda_sobre_el_del_perfil(self):
        harness.write_json(self.root / ".claude" / "rules.json",
                           {"perfil": "p", "esceptico": {"modelo": "opus"}})
        self.assertEqual(self.preguntar("sonnet").stdout.strip(), "opus")
        self.guardar({"modelos": {"esceptico": "haiku"}})
        self.assertEqual(self.preguntar("sonnet").stdout.strip(), "haiku")


class TestDoctor(ConProyecto):
    def lineas(self) -> list:
        return doctor._ajustes(self.root)

    def test_sin_ajustes_no_dice_nada(self):
        self.assertEqual(self.lineas(), [])

    def test_con_ajustes_dice_cuales_son(self):
        self.guardar({"limites": {"ensayos": 5}, "modelos": {"esceptico": "opus"}})
        (nivel, texto, _), = self.lineas()
        self.assertEqual(nivel, doctor.OK)
        self.assertIn("ensayos=5", texto)
        self.assertIn("esceptico=opus", texto)

    def test_unos_ajustes_invalidos_son_falla_y_dice_el_remedio(self):
        self.guardar({"limites": {"ensayos": 500}})
        (nivel, texto, remedio), = self.lineas()
        self.assertEqual(nivel, doctor.FALLA)
        self.assertIn("ajustes.json", texto)
        self.assertIn("/harness-ajustes", remedio)

    def test_en_zcode_avisa_que_los_modelos_por_rol_no_se_aplican(self):
        self.guardar({"modelos": {"auditor": "sonnet"}})
        with mock.patch.dict(os.environ, {"HARNESS_ANFITRION": "zcode"}):
            niveles = [nivel for nivel, _, _ in self.lineas()]
        self.assertEqual(niveles, [doctor.OK, doctor.AVISO])

    def test_el_doctor_del_proyecto_los_revisa(self):
        self.guardar({"limites": {"ensayos": 500}})
        r = self.cli("doctor")
        self.assertIn("ajustes.json", r.stdout)


class TestDocumentos(unittest.TestCase):
    def leer(self, *partes: str) -> str:
        return RAIZ.joinpath(*partes).read_text(encoding="utf-8")

    def test_hay_un_comando_del_humano_que_los_cambia(self):
        texto = self.leer("harness", "commands", "harness-ajustes.md")
        self.assertIn("CLI ajustes", texto)
        self.assertIn("$ARGUMENTS", texto)
        self.assertIn("tal cual", texto)

    def test_el_comando_dice_que_no_se_cambian_sin_que_el_humano_los_teclee(self):
        texto = self.leer("harness", "commands", "harness-ajustes.md")
        self.assertIn("no los cambias tú", texto)

    def test_donde_se_invoca_a_un_subagente_se_pregunta_su_modelo(self):
        for ruta, rol in (
                (("harness", "skills", "ticket-loop", "references", "auditar-plan.md"), "auditor"),
                (("harness", "skills", "ticket-loop", "references", "guion-de-prueba.md"), "probador"),
                (("harness", "skills", "ticket-loop", "references", "cerrar-fase.md"), "reflector"),
                (("harness", "commands", "biblioteca-curar.md"), "curador")):
            with self.subTest(rol=rol):
                self.assertIn(f"CLI modelo-agente {rol}", self.leer(*ruta))

    def test_el_setup_del_proyecto_lleva_a_los_ajustes(self):
        self.assertIn("/harness-ajustes", self.leer("harness", "commands", "harness-setup.md"))

    def test_el_tecnico_y_el_readme_los_explican(self):
        tecnico = self.leer("docs", "tecnico.md")
        for dato in ("ajustes.json", "modelo-agente", "devoluciones_probador",
                     "rondas_auditoria", "ensayos"):
            with self.subTest(dato=dato):
                self.assertIn(dato, tecnico)
        for readme in ("README.md", "README-english.md"):
            with self.subTest(readme=readme):
                self.assertIn("/harness-ajustes", self.leer(readme))


if __name__ == "__main__":
    unittest.main()
