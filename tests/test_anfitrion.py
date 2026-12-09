"""El anfitrión: todo lo que cambia entre Claude Code y ZCode vive en lib/anfitrion.py."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "harness" / "hooks"))
import cli  # noqa: E402
from lib import anfitrion, prueba_asistida  # noqa: E402


def con_anfitrion(valor: str | None):
    """Fija (o quita) HARNESS_ANFITRION durante un bloque, sin tocar el resto del entorno."""
    entorno = {k: v for k, v in os.environ.items() if k != anfitrion.VARIABLE}
    if valor is not None:
        entorno[anfitrion.VARIABLE] = valor
    return mock.patch.dict(os.environ, entorno, clear=True)


def instalado_en(carpeta: str) -> Path:
    """Dónde estaría este módulo si el harness estuviera instalado en `carpeta`."""
    return Path("/casa") / carpeta / "hooks" / "lib" / "anfitrion.py"


class TestCualEs(unittest.TestCase):
    def test_la_variable_manda(self):
        for valor, esperado in (("zcode", "zcode"), ("claude", "claude"), (" ZCODE ", "zcode")):
            with self.subTest(valor=valor), con_anfitrion(valor):
                self.assertEqual(anfitrion.actual(), esperado)

    def test_la_carpeta_de_instalacion_identifica_al_anfitrion(self):
        for carpeta, esperado in ((".zcode", "zcode"), (".claude", "claude"),
                                  ("harness", "claude")):
            with self.subTest(carpeta=carpeta), con_anfitrion(None):
                self.assertEqual(anfitrion.actual(instalado_en(carpeta)), esperado)

    def test_un_valor_desconocido_no_cuenta(self):
        # Un error de tipeo no cambia el comportamiento: se sigue mirando dónde está instalado.
        with con_anfitrion("zcod"):
            self.assertEqual(anfitrion.actual(instalado_en(".zcode")), "zcode")


class TestUbicaciones(unittest.TestCase):
    def test_donde_se_registran_los_hooks(self):
        con_casa = mock.patch.object(anfitrion.Path, "home", return_value=Path("/casa"))
        with con_casa, self.subTest(anfitrion="claude"):
            self.assertEqual(anfitrion.archivo_de_hooks("claude"),
                             Path("/casa/.claude/settings.json"))
        with con_casa, self.subTest(anfitrion="zcode"):
            self.assertEqual(anfitrion.archivo_de_hooks("zcode"),
                             Path("/casa/.zcode/cli/config.json"))

    def test_de_donde_carga_los_agentes_del_proyecto(self):
        self.assertEqual(anfitrion.agentes_del_proyecto("claude"), ".claude/agents")
        self.assertEqual(anfitrion.agentes_del_proyecto("zcode"), ".zcode/agents")

    def test_un_anfitrion_desconocido_es_error(self):
        with self.assertRaises(ValueError):
            anfitrion.archivo_de_hooks("cursor")


class TestComunicarUnaViolacion(unittest.TestCase):
    def test_en_claude_code_el_hook_habla_por_stderr_y_sale_con_dos(self):
        self.assertTrue(anfitrion.violaciones_por_stderr("claude"))

    def test_en_zcode_el_motivo_va_por_stdout_como_contexto(self):
        # ZCode descarta el stderr de un PostToolUse: solo llega al modelo lo que el hook
        # devuelve en additionalContext (docs/hook-payloads.md).
        self.assertFalse(anfitrion.violaciones_por_stderr("zcode"))


class TestSubagentesEnVuelo(unittest.TestCase):
    def test_claude_code_nombra_en_stop_los_subagentes_que_siguen_corriendo(self):
        self.assertFalse(anfitrion.stop_no_ve_subagentes("claude"))

    def test_zcode_no(self):
        # Capturado el 08-12-2026: Stop se dispara con un subagente en vuelo y sin
        # background_tasks. El gate no puede eximir, así que avisa al bloquear.
        self.assertTrue(anfitrion.stop_no_ve_subagentes("zcode"))

    def test_se_mira_el_anfitrion_que_corre(self):
        with con_anfitrion("zcode"):
            self.assertTrue(anfitrion.stop_no_ve_subagentes())
        with con_anfitrion("claude"):
            self.assertFalse(anfitrion.stop_no_ve_subagentes())


class TestRutaDelCli(unittest.TestCase):
    TEXTO = ('Corre esto:\n\n```bash\npython "$HOME/.claude/hooks/cli.py" doctor\n```\n\n'
             'Después sugiere versionar `.claude/biblioteca/`.\n')

    def test_el_literal_canonico_es_el_de_claude_code(self):
        self.assertEqual(anfitrion.LITERAL_CLI, 'python "$HOME/.claude/hooks/cli.py"')
        self.assertEqual(anfitrion.invocacion_del_cli("claude", "python3"), anfitrion.LITERAL_CLI)

    def test_en_zcode_apunta_a_su_carpeta_de_instalacion(self):
        self.assertEqual(anfitrion.invocacion_del_cli("zcode", "python3"),
                         'python3 "$HOME/.zcode/hooks/cli.py"')

    def test_en_claude_code_el_texto_se_instala_tal_cual(self):
        self.assertEqual(anfitrion.adaptar_texto(self.TEXTO, "claude", "python3"), self.TEXTO)

    def test_en_zcode_solo_cambia_la_ruta_del_cli(self):
        # El perfil del proyecto sigue en .claude/: la biblioteca no se mueve.
        self.assertEqual(
            anfitrion.adaptar_texto(self.TEXTO, "zcode", "python3"),
            'Corre esto:\n\n```bash\npython3 "$HOME/.zcode/hooks/cli.py" doctor\n```\n\n'
            'Después sugiere versionar `.claude/biblioteca/`.\n')

    def test_un_texto_sin_el_literal_no_cambia(self):
        for texto in ("", "No hay CLI aquí.\n", 'python "$HOME/.claude/hooks/otro.py"\n'):
            with self.subTest(texto=texto):
                self.assertEqual(anfitrion.adaptar_texto(texto, "zcode", "python3"), texto)

    def test_el_interprete_de_los_textos(self):
        # En Windows `python3` abre la tienda de Microsoft; en macOS y Linux no existe `python`.
        with mock.patch.object(anfitrion.os, "name", "nt"):
            self.assertEqual(anfitrion.interprete_para_textos(), "python")
        with mock.patch.object(anfitrion.os, "name", "posix"):
            self.assertEqual(anfitrion.interprete_para_textos(), "python3")


class TestLosPromptsUsanUnSoloLiteral(unittest.TestCase):
    """El despliegue reescribe la ruta del CLI con un reemplazo exacto: un comando que la
    escriba de otra forma se instalaría apuntando a un anfitrión que no es."""

    def _textos(self) -> list[tuple[str, str]]:
        return [(ruta.relative_to(RAIZ).as_posix(), ruta.read_text(encoding="utf-8"))
                for ruta in sorted((RAIZ / "harness").rglob("*.md"))]

    def test_toda_invocacion_del_cli_usa_el_literal_canonico(self):
        encontrados = 0
        for archivo, texto in self._textos():
            for numero, linea in enumerate(texto.splitlines(), start=1):
                if 'cli.py"' not in linea:
                    continue
                encontrados += 1
                with self.subTest(archivo=archivo, linea=numero):
                    self.assertIn(anfitrion.LITERAL_CLI, linea)
        # El test no sirve si los patrones ya no encuentran nada.
        self.assertGreaterEqual(encontrados, 18)


AGENTE = ("---\nname: x\ndescription: >-\n"
          "  Un agente\n"
          "model: opus\ncolor: purple\ntools: Read, Grep, Glob\n---\n\n"
          "Cuerpo del agente.\n")


class TestAdaptarAgente(unittest.TestCase):
    """El frontmatter fuente es el de Claude Code; ZCode recibe su traducción."""

    def test_la_busqueda_va_por_bash(self):
        # ZCode no expone Grep ni Glob: sin Bash el agente no podría listar ni buscar.
        self.assertIn("\ntools: Read, Bash\n", anfitrion.adaptar_agente(AGENTE))
        self.assertNotIn("Grep", anfitrion.adaptar_agente(AGENTE).split("---")[1])

    def test_el_cuerpo_no_cambia(self):
        self.assertTrue(anfitrion.adaptar_agente(AGENTE).endswith("---\n\nCuerpo del agente.\n"))

    def test_un_valor_multilinea_no_se_toca(self):
        self.assertIn("description: >-\n  Un agente\n", anfitrion.adaptar_agente(AGENTE))

    def test_el_modelo_se_reemplaza(self):
        self.assertIn("\nmodel: proveedor/modelo$max\n",
                      anfitrion.adaptar_agente(AGENTE, modelo="proveedor/modelo$max"))

    def test_el_modelo_se_agrega_si_faltaba(self):
        texto = anfitrion.adaptar_agente("---\nname: x\ndescription: d\n---\n\ncuerpo\n",
                                        modelo="m/p")
        self.assertEqual(texto.splitlines()[:4], ["---", "name: x", "description: d", "model: m/p"])

    def test_notebookedit_no_existe_en_zcode(self):
        texto = anfitrion.adaptar_agente(
            "---\nname: p\ndisallowedTools: Edit, NotebookEdit, Agent\n---\n\nc\n")
        self.assertIn("\ndisallowedTools: Edit, ApplyPatch, Agent\n", texto)

    def test_la_marca_va_justo_despues_del_frontmatter(self):
        texto = anfitrion.adaptar_agente(AGENTE, marca="<!-- generado -->")
        self.assertIn("---\n\n<!-- generado -->\n", texto)

    def test_un_agente_sin_frontmatter_es_error(self):
        with self.assertRaises(ValueError):
            anfitrion.adaptar_agente("sin frontmatter\n")


class TestModelos(unittest.TestCase):
    def test_un_modelo_es_un_alias_de_claude_o_proveedor_modelo(self):
        for modelo in ("sonnet", "opus", "haiku", "fable", "cuenta/GLM-5.4",
                       "account:zai-individual-coding-plan/GLM-5.3-Flash$max"):
            with self.subTest(modelo=modelo):
                self.assertTrue(anfitrion.modelo_valido(modelo), modelo)

    def test_lo_que_no_es_un_modelo(self):
        for modelo in ("gpt-5", "cuenta/", "/GLM-5.4", "cuenta/GLM-5.4$otro", "un modelo", ""):
            with self.subTest(modelo=modelo):
                self.assertFalse(anfitrion.modelo_valido(modelo), modelo)

    def test_lo_que_zCode_trata_como_heredar(self):
        # En ZCode estos valores no fijan modelo: el agente corre con el de la sesión.
        for modelo in ("sonnet", " Opus ", "haiku", "inherit", "main"):
            self.assertTrue(anfitrion.hereda_en_zcode(modelo), modelo)
        self.assertFalse(anfitrion.hereda_en_zcode("cuenta/GLM-5.4"))

    def test_la_familia_es_con_lo_que_se_compara_un_modelo(self):
        for modelo, familia in (("claude-sonnet-5-5[1m]", "sonnet"), ("opus", "opus"),
                                ("Cuenta/GLM-5.4$Max", "glm-5.4"),
                                ("cuenta/GLM-5.3-Flash", "glm-5.3-flash")):
            with self.subTest(modelo=modelo):
                self.assertEqual(anfitrion.familia(modelo), familia)


EJECUTOR = "account:zai-individual-coding-plan/GLM-5.3-Flash"
MARCA_PROBADOR = "<!-- Generado por setup-prueba desde el probador genérico. -->"


class TestAgentesDelProyecto(unittest.TestCase):
    """ZCode carga los agentes del proyecto desde .zcode/agents; la fuente sigue en .claude/."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        origen = self.root / ".claude" / "agents" / "agent-api.md"
        origen.parent.mkdir(parents=True)
        origen.write_text(AGENTE.replace("name: x", "name: agent-api"), encoding="utf-8")

    def sincronizar(self, modelo: str | None = None, anfitrion_: str = "zcode") -> list[str]:
        with con_anfitrion(anfitrion_):
            return anfitrion.sincronizar_agentes(self.root, modelo)

    def copia(self, nombre: str = "agent-api.md") -> str:
        return (self.root / ".zcode" / "agents" / nombre).read_text(encoding="utf-8")

    def poner_copia(self, nombre: str, texto: str) -> None:
        ruta = self.root / ".zcode" / "agents" / nombre
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(texto, encoding="utf-8")

    def test_en_claude_code_no_hay_nada_que_sincronizar(self):
        # Carga .claude/agents/ directamente.
        self.assertEqual(self.sincronizar(EJECUTOR, "claude"), [])
        self.assertFalse((self.root / ".zcode").exists())

    def test_genera_la_copia_que_zcode_carga(self):
        mensajes = self.sincronizar(EJECUTOR)
        self.assertEqual(len(mensajes), 1)
        self.assertIn("próxima sesión", mensajes[0])
        lineas = self.copia().splitlines()
        self.assertEqual(lineas[:2], ["---", "name: agent-api"])
        self.assertIn("model: " + EJECUTOR, lineas)
        self.assertIn("tools: Read, Bash", lineas)
        cierre = lineas.index("---", 1)
        self.assertTrue(lineas[cierre + 2].startswith("<!-- Generado por el harness desde "))
        self.assertTrue(self.copia().endswith("Cuerpo del agente.\n"))

    def test_la_fuente_no_cambia(self):
        self.sincronizar(EJECUTOR)
        self.assertEqual((self.root / ".claude" / "agents" / "agent-api.md").read_text(
            encoding="utf-8"), AGENTE.replace("name: x", "name: agent-api"))

    def test_la_segunda_vez_no_hace_nada(self):
        self.sincronizar(EJECUTOR)
        self.assertEqual(self.sincronizar(), [])

    def test_conserva_el_modelo_y_regenera_si_cambia_la_fuente(self):
        # Una lección cambia el agente en .claude/: la copia tiene que seguirlo.
        self.sincronizar(EJECUTOR)
        origen = self.root / ".claude" / "agents" / "agent-api.md"
        origen.write_text(origen.read_text(encoding="utf-8") + "Otra línea.\n", encoding="utf-8")
        self.assertEqual(len(self.sincronizar()), 1)
        self.assertIn("model: " + EJECUTOR, self.copia().splitlines())
        self.assertTrue(self.copia().endswith("Otra línea.\n"))

    def test_un_agente_propio_en_la_carpeta_de_zcode_no_se_toca(self):
        self.poner_copia("agent-api.md", "---\nname: agent-api\n---\n\nel mío\n")
        mensajes = self.sincronizar(EJECUTOR)
        self.assertTrue(any("no se toca" in m for m in mensajes))
        self.assertTrue(self.copia().endswith("el mío\n"))

    def test_quita_una_copia_generada_cuando_su_fuente_ya_no_existe(self):
        self.sincronizar(EJECUTOR)
        (self.root / ".claude" / "agents" / "agent-api.md").unlink()
        self.poner_copia("probador.md", MARCA_PROBADOR + "\n\nprobador\n")
        mensajes = self.sincronizar()
        self.assertTrue(any("quitó" in m for m in mensajes))
        self.assertFalse((self.root / ".zcode" / "agents" / "agent-api.md").exists())
        # El probador lo genera setup-prueba con su propia marca: no es de esta copia.
        self.assertTrue((self.root / ".zcode" / "agents" / "probador.md").is_file())


class TestProbadorPorAnfitrion(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = {"navegador": None, "base": {"servidor": "b", "prohibidas": ["srv__x"]}}

    def test_el_probador_generado_va_a_la_carpeta_que_el_anfitrion_carga(self):
        for anfitrion_, carpeta in (("claude", ".claude"), ("zcode", ".zcode")):
            with self.subTest(anfitrion=anfitrion_), con_anfitrion(anfitrion_):
                ruta = prueba_asistida.ruta_agente(self.root)
                self.assertEqual(ruta, self.root / carpeta / "agents" / "probador.md")
                mensaje = prueba_asistida.sincronizar_agente(self.root, self.config)
                self.assertTrue(ruta.is_file())
                self.assertNotIn("Claude Code", mensaje)
                self.assertIn("próxima sesión", mensaje)


class TestLoGeneradoNoEsCambioDeLaFase(unittest.TestCase):
    def test_las_carpetas_que_el_harness_genera_quedan_fuera_de_la_huella(self):
        for anfitrion_, dentro in (("claude", True), ("zcode", False)):
            with self.subTest(anfitrion=anfitrion_), con_anfitrion(anfitrion_):
                self.assertEqual(".zcode/agents/x.md" in _huella_de(self.root, anfitrion_),
                                 dentro)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / ".zcode" / "agents").mkdir(parents=True)
        (self.root / ".zcode" / "agents" / "x.md").write_text("agente\n", encoding="utf-8")
        (self.root / ".claude").mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        (self.root / ".gitignore").write_text(".harness/\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=self.root, check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t.t", "commit", "-q",
                        "-m", "base"], cwd=self.root, check=True)
        (self.root / ".zcode" / "agents" / "x.md").write_text("cambió\n", encoding="utf-8")


def _huella_de(raiz: Path, anfitrion: str) -> dict:
    with con_anfitrion(anfitrion):
        return cli._huella(raiz, None)


if __name__ == "__main__":
    unittest.main()
