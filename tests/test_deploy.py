import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
DEPLOY = (RAIZ / "deploy.ps1").read_text(encoding="utf-8")
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "harness" / "hooks"))
import deploy  # noqa: E402
from lib import anfitrion as anfitrion_  # noqa: E402

EJECUTOR = "cuenta:plan/GLM-5.3-Flash"
ESCEPTICO = "cuenta:plan/GLM-5.4"


def _campo(agente: str, clave: str) -> str:
    """La línea `clave:` del frontmatter, o '' si no la tiene."""
    return next((linea for linea in agente.split("---", 2)[1].splitlines()
                 if linea.startswith(clave + ":")), "")


def _cuerpo(agente: str) -> str:
    """Lo que sigue al frontmatter: el prompt, que no cambia de un anfitrión a otro."""
    return agente.split("---", 2)[2]


class TestDeploy(unittest.TestCase):
    def test_deploy_llama_a_registrar_hooks(self):
        for pieza in ("registrar_hooks.py", "--settings", "--hooks-dir", "$LASTEXITCODE"):
            self.assertIn(pieza, DEPLOY)

    def test_deploy_ya_no_pisa_un_respaldo_fijo(self):
        self.assertNotIn('"$Settings.bak"', DEPLOY)

    def test_deploy_tiene_el_switch_SinHooks(self):
        self.assertIn("[switch]$SinHooks", DEPLOY)

    def test_registrar_hooks_no_se_despliega(self):
        self.assertTrue((RAIZ / "registrar_hooks.py").is_file())
        self.assertEqual(list((RAIZ / "harness").rglob("registrar_hooks.py")), [])

    def test_deploy_py_existe_y_no_se_despliega(self):
        self.assertTrue((RAIZ / "deploy.py").is_file())
        self.assertEqual(list((RAIZ / "harness").rglob("deploy.py")), [])


class ConCasa(unittest.TestCase):
    """Un home y un proyecto de mentira: el despliegue no llega a los del usuario."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.casa = Path(tmp.name) / "casa"
        self.proyecto = Path(tmp.name) / "proyecto"
        self.proyecto.mkdir()

    def desplegar(self, **kwargs) -> list[str]:
        opciones = {"casa": self.casa, "proyecto": self.proyecto, "perfil": "crud-api"}
        return deploy.desplegar(RAIZ, **{**opciones, **kwargs})

    def _leer(self, ruta: Path) -> str:
        return ruta.read_text(encoding="utf-8")

    def _config(self, anfitrion: str) -> dict:
        return json.loads(self._leer(anfitrion_.archivo_de_hooks_en(
            self.casa / anfitrion_.CARPETA[anfitrion], anfitrion)))


class TestDeployPyEnZCode(ConCasa):
    def setUp(self):
        super().setUp()
        self.zcode = self.casa / ".zcode"

    def test_instala_en_su_carpeta_sin_la_sonda_ni_basura(self):
        self.desplegar(anfitrion="zcode", modelo_ejecutor=EJECUTOR, modelo_esceptico=ESCEPTICO)
        for pieza in ("hooks/cli.py", "agents/skeptic.md", "skills/ticket-loop/SKILL.md",
                      "commands/fase.md"):
            self.assertTrue((self.zcode / pieza).is_file(), pieza)
        self.assertEqual(list(self.zcode.rglob("probe_hook.py")), [])
        self.assertEqual(list(self.zcode.rglob("__pycache__")), [])
        self.assertEqual(list(self.zcode.rglob(".DS_Store")), [])
        self.assertFalse((self.casa / ".claude").exists())

    def test_los_agentes_llevan_el_modelo_y_las_herramientas_de_zcode(self):
        self.desplegar(anfitrion="zcode", modelo_ejecutor=EJECUTOR, modelo_esceptico=ESCEPTICO)
        agentes = self.zcode / "agents"
        esceptico = self._leer(agentes / "skeptic.md").split("---", 2)[1]
        self.assertTrue(f"model: {ESCEPTICO}\n" in esceptico, esceptico[:200])
        self.assertTrue("Grep" not in esceptico, esceptico[:200])
        # Los agentes que ayudan siguen el modelo de la sesión: solo el juez es otro.
        for nombre in ("reflector", "curador", "probador", "auditor"):
            fuente = self._leer(RAIZ / "harness" / "agents" / f"{nombre}.md")
            instalado = self._leer(agentes / f"{nombre}.md")
            self.assertEqual(_campo(instalado, "model"), _campo(fuente, "model"), nombre)
            self.assertEqual(_cuerpo(instalado), _cuerpo(fuente), nombre)
        reflector = self._leer(agentes / "reflector.md").split("---", 2)[1]
        self.assertTrue("tools: Read, Bash\n" in reflector, reflector[:200])
        probador = self._leer(agentes / "probador.md").split("---", 2)[1]
        self.assertTrue("ApplyPatch" in probador and "NotebookEdit" not in probador,
                        probador[:200])

    def test_los_prompts_nombran_la_ruta_del_cli_instalado(self):
        self.desplegar(anfitrion="zcode", modelo_ejecutor=EJECUTOR, modelo_esceptico=ESCEPTICO)
        instalado = anfitrion_.invocacion_del_cli("zcode", anfitrion_.interprete_para_textos())
        for prompt in self.zcode.rglob("*.md"):
            if "agents" in prompt.parts:
                continue
            texto = self._leer(prompt)
            self.assertNotIn(".claude/hooks/cli.py", texto, str(prompt))
            if texto.count("hooks/cli.py"):
                self.assertIn(instalado, texto, str(prompt))

    def test_registra_los_hooks_como_process_y_activados(self):
        python = sys.executable
        self.desplegar(anfitrion="zcode", modelo_ejecutor=EJECUTOR, modelo_esceptico=ESCEPTICO,
                       python=python)
        hooks = self._config("zcode")["hooks"]
        self.assertTrue(hooks["enabled"])
        # Con el separador del sistema: el despliegue escribe la ruta como la da Path.
        check, gate = (str(self.zcode / "hooks" / archivo)
                       for archivo in ("check_rules.py", "gate_phase.py"))
        self.assertEqual(hooks["events"], {
            "PostToolUse": [{"matcher": "Edit|Write|MultiEdit", "hooks": [
                {"type": "process", "command": python, "args": [check]}]}],
            "Stop": [{"matcher": "", "hooks": [
                {"type": "process", "command": python, "args": [gate]}]}]})

    def test_el_perfil_va_a_claude_y_su_agente_a_la_carpeta_de_zcode(self):
        lineas = self.desplegar(anfitrion="zcode", modelo_ejecutor=EJECUTOR,
                                modelo_esceptico=ESCEPTICO)
        self.assertTrue((self.proyecto / ".claude" / "rules.json").is_file())
        fuente = self._leer(RAIZ / "profiles" / "crud-api" / "agents" / "agent-api.md")
        self.assertEqual(self._leer(self.proyecto / ".claude" / "agents" / "agent-api.md"),
                         fuente)
        copia = self._leer(self.proyecto / ".zcode" / "agents" / "agent-api.md")
        self.assertTrue(anfitrion_.es_generado(copia))
        self.assertIn(f"model: {EJECUTOR}\n", copia)
        self.assertIn(".harness/\n", self._leer(self.proyecto / ".gitignore"))
        self.assertTrue(any("Vale desde la próxima sesión" in linea for linea in lineas))

    def test_sin_proyecto_solo_instala_el_harness(self):
        lineas = deploy.desplegar(RAIZ, anfitrion="zcode", casa=self.casa,
                                  modelo_esceptico=ESCEPTICO)
        self.assertTrue((self.zcode / "cli" / "config.json").is_file())
        self.assertFalse(any("profiles/" in linea for linea in lineas))

    def test_sin_hooks_no_toca_la_configuracion(self):
        lineas = self.desplegar(anfitrion="zcode", sin_hooks=True)
        self.assertFalse((self.zcode / "cli").exists())
        manual = "\n".join(lineas)
        self.assertIn("Registra los hooks a mano", manual)
        self.assertIn('"enabled": true', manual)
        self.assertIn('"type": "process"', manual)

    def test_no_borra_lo_que_ya_habia_en_la_configuracion(self):
        config = self.zcode / "cli" / "config.json"
        config.parent.mkdir(parents=True)
        ajeno = {"model": "m", "hooks": {"events": {"PreToolUse": [
            {"hooks": [{"type": "command", "command": "echo hola"}]}]}}}
        config.write_text(json.dumps(ajeno), encoding="utf-8")
        self.desplegar(anfitrion="zcode", modelo_esceptico=ESCEPTICO)
        datos = self._config("zcode")
        self.assertEqual(datos["model"], "m")
        self.assertEqual(datos["hooks"]["events"]["PreToolUse"],
                         ajeno["hooks"]["events"]["PreToolUse"])
        self.assertEqual(len(list(config.parent.glob("config.json.bak-*"))), 1)

    def test_un_perfil_que_no_existe_es_error(self):
        with self.assertRaisesRegex(ValueError, "No existe el perfil"):
            self.desplegar(anfitrion="zcode", perfil="nada")

    def test_un_proyecto_que_no_existe_es_error(self):
        with self.assertRaisesRegex(ValueError, "No existe el proyecto"):
            self.desplegar(anfitrion="zcode", proyecto=self.casa / "no-hay")

    def test_un_modelo_que_no_es_modelo_es_error(self):
        for opcion in ({"modelo_ejecutor": "el mejor"}, {"modelo_esceptico": "GLM"}):
            with self.subTest(opcion=opcion), self.assertRaisesRegex(ValueError, "modelo"):
                self.desplegar(anfitrion="zcode", **opcion)

    def test_un_interprete_que_no_existe_es_error(self):
        with self.assertRaisesRegex(ValueError, "intérprete"):
            self.desplegar(anfitrion="zcode", python="/no/existe/python3")


class TestDeployPyEnClaudeCode(ConCasa):
    def test_reproduce_lo_que_hace_deploy_ps1(self):
        # Claude Code no cambia: mismas piezas, sin adaptar, y `command` con `python`.
        self.desplegar()
        claude = self.casa / ".claude"
        self.assertEqual((claude / "hooks" / "cli.py").read_bytes(),
                         (RAIZ / "harness" / "hooks" / "cli.py").read_bytes())
        self.assertEqual((claude / "agents" / "skeptic.md").read_bytes(),
                         (RAIZ / "harness" / "agents" / "skeptic.md").read_bytes())
        hooks = self._config("claude")["hooks"]
        self.assertEqual(hooks["PostToolUse"], [{"matcher": "Edit|Write|MultiEdit", "hooks": [
            {"type": "command", "command": f'python "{claude / "hooks" / "check_rules.py"}"'}]}])
        self.assertEqual((self.proyecto / ".claude" / "agents" / "agent-api.md").read_bytes(),
                         (RAIZ / "profiles" / "crud-api" / "agents" / "agent-api.md").read_bytes())
        self.assertFalse((self.proyecto / ".zcode").exists())

    def test_los_modelos_no_se_fijan_al_desplegar_y_se_avisa(self):
        lineas = self.desplegar(modelo_ejecutor=EJECUTOR)
        self.assertTrue(any("se ignoran" in linea for linea in lineas))


class TestDeployPyMain(ConCasa):
    def _main(self, *argv: str) -> tuple[int, str, str]:
        salida, error = io.StringIO(), io.StringIO()
        with mock.patch.object(deploy.Path, "home", return_value=self.casa), \
                contextlib.redirect_stdout(salida), contextlib.redirect_stderr(error):
            codigo = deploy.main(["-Anfitrion", "zcode", "-ModeloEsceptico", ESCEPTICO, *argv])
        return codigo, salida.getvalue(), error.getvalue()

    def test_instala_e_imprime_lo_que_hizo(self):
        codigo, salida, error = self._main()
        self.assertEqual((codigo, error), (0, ""))
        self.assertIn("harness/hooks -> " + str(self.casa / ".zcode" / "hooks"), salida)
        self.assertIn("Abre una sesión nueva en ZCode", salida)
        self.assertIn('python3 "$HOME/.zcode/hooks/cli.py" doctor', salida.replace(
            anfitrion_.interprete_para_textos(), "python3"))
        self.assertTrue((self.casa / ".zcode" / "cli" / "config.json").is_file())

    def test_un_error_sale_con_uno_y_el_prefijo_del_harness(self):
        codigo, _, error = self._main("-Perfil", "nada", "-Proyecto", str(self.proyecto))
        self.assertEqual(codigo, 1)
        self.assertIn("HARNESS · ", error)
        self.assertIn("No existe el perfil", error)

    def test_con_proyecto_despliega_el_perfil(self):
        codigo, _, _ = self._main("-Proyecto", str(self.proyecto))
        self.assertEqual(codigo, 0)
        self.assertTrue((self.proyecto / ".claude" / "rules.json").is_file())


if __name__ == "__main__":
    unittest.main()
