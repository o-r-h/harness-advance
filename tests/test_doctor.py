"""doctor: diagnóstico de solo lectura de la instalación y del proyecto."""
import json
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
from lib import anfitrion, doctor, harness  # noqa: E402


def correr(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args],
                          capture_output=True, text=True, encoding="utf-8")


def git(raiz: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                   cwd=str(raiz), check=True, capture_output=True)


def foto(raiz: Path) -> dict[str, bytes]:
    return {p.relative_to(raiz).as_posix(): p.read_bytes()
            for p in sorted(raiz.rglob("*")) if p.is_file() and ".git/" not in p.as_posix()}


class ConProyecto(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "proyecto"
        (self.root / ".claude").mkdir(parents=True)
        harness.write_json(self.root / ".claude" / "rules.json", {"perfil": "p"})
        (self.root / ".gitignore").write_text(".harness/\n", encoding="utf-8")
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")
        self.settings = Path(self._tmp.name) / "settings.json"
        hooks = RAIZ / "harness" / "hooks"
        self.settings.write_text(json.dumps({"hooks": {
            "PostToolUse": [{"matcher": "Edit|Write|MultiEdit", "hooks": [
                {"type": "command", "command": f'python "{hooks / "check_rules.py"}"'}]}],
            "Stop": [{"matcher": "", "hooks": [
                {"type": "command", "command": f'python "{hooks / "gate_phase.py"}"'}]}],
        }}), encoding="utf-8")

    def doctor(self, *extra: str) -> subprocess.CompletedProcess:
        return correr("doctor", "--project", str(self.root),
                      "--settings", str(self.settings), *extra)

    def niveles(self, texto: str) -> dict[str, str]:
        """{fragmento de cada línea: nivel}, para buscar por contenido."""
        return {linea[8:]: linea[1:6].strip() for linea in texto.splitlines()
                if linea.startswith("[")}

    def nivel_de(self, salida: str, fragmento: str) -> str:
        return next(nivel for linea, nivel in self.niveles(salida).items()
                    if fragmento in linea)


class TestInstalacionSana(ConProyecto):
    def test_todo_bien_sale_con_cero_y_sin_fallas(self):
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 0, resultado.stdout + resultado.stderr)
        self.assertIn("0 falla(s)", resultado.stdout)
        self.assertEqual(self.nivel_de(resultado.stdout, "hook Stop"), "ok")
        self.assertEqual(self.nivel_de(resultado.stdout, "repositorio git"), "ok")

    def test_no_escribe_nada_en_el_proyecto(self):
        antes = foto(self.root)
        self.doctor("--fuente", str(RAIZ))
        self.assertEqual(foto(self.root), antes)
        self.assertFalse((self.root / ".harness").exists())

    def test_contra_su_propia_fuente_no_hay_copia_que_comparar(self):
        resultado = self.doctor("--fuente", str(RAIZ))
        self.assertEqual(self.nivel_de(resultado.stdout, "desde la fuente"), "ok")


class TestGuardiaDelEstado(ConProyecto):
    def registrar_guardia(self) -> None:
        hooks = RAIZ / "harness" / "hooks"
        datos = json.loads(self.settings.read_text(encoding="utf-8"))
        datos["hooks"]["PreToolUse"] = [{"matcher": "Edit|Bash", "hooks": [
            {"type": "command", "command": f'python "{hooks / "guard_state.py"}"'}]}]
        datos["hooks"]["UserPromptSubmit"] = [{"hooks": [
            {"type": "command", "command": f'python "{hooks / "human_mark.py"}"'}]}]
        self.settings.write_text(json.dumps(datos), encoding="utf-8")

    def test_sin_la_guardia_avisa_que_esas_garantias_son_solo_de_prompt(self):
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 0, resultado.stdout)
        self.assertEqual(self.nivel_de(resultado.stdout, "hook PreToolUse"), "aviso")
        self.assertEqual(self.nivel_de(resultado.stdout, "hook UserPromptSubmit"), "aviso")
        self.assertIn("solo por el prompt", resultado.stdout)

    def test_con_la_guardia_registrada_esta_bien(self):
        self.registrar_guardia()
        resultado = self.doctor()
        self.assertEqual(self.nivel_de(resultado.stdout, "hook PreToolUse"), "ok")
        self.assertEqual(self.nivel_de(resultado.stdout, "hook UserPromptSubmit"), "ok")

    def test_la_guardia_sin_la_marca_es_falla(self):
        # Con la guardia sola, ninguna decisión del humano podría correr nunca.
        self.registrar_guardia()
        datos = json.loads(self.settings.read_text(encoding="utf-8"))
        del datos["hooks"]["UserPromptSubmit"]
        self.settings.write_text(json.dumps(datos), encoding="utf-8")
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 1)
        self.assertEqual(self.nivel_de(resultado.stdout, "hook UserPromptSubmit"), "falla")


class TestEstadoAlArrancar(ConProyecto):
    def test_sin_el_hook_de_arranque_avisa_y_dice_como_pedir_el_estado(self):
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 0, resultado.stdout)
        self.assertEqual(self.nivel_de(resultado.stdout, "hook SessionStart"), "aviso")
        self.assertIn("estado", resultado.stdout)

    def test_con_el_hook_de_arranque_registrado_esta_bien(self):
        hooks = RAIZ / "harness" / "hooks"
        datos = json.loads(self.settings.read_text(encoding="utf-8"))
        datos["hooks"]["SessionStart"] = [{"matcher": "", "hooks": [
            {"type": "command", "command": f'python "{hooks / "session_start.py"}"'}]}]
        self.settings.write_text(json.dumps(datos), encoding="utf-8")
        resultado = self.doctor()
        self.assertEqual(self.nivel_de(resultado.stdout, "hook SessionStart"), "ok")


class TestProblemas(ConProyecto):
    def test_un_hook_sin_registrar_es_falla_con_remedio(self):
        self.settings.write_text(json.dumps({"hooks": {}}), encoding="utf-8")
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 1)
        self.assertEqual(self.nivel_de(resultado.stdout, "hook PostToolUse"), "falla")
        self.assertIn("→ vuelve a correr el despliegue del harness", resultado.stdout)

    def test_un_hook_que_apunta_a_un_archivo_que_no_existe_es_falla(self):
        texto = self.settings.read_text(encoding="utf-8").replace("gate_phase.py", "x")
        self.settings.write_text(texto.replace('hooks\\\\x', 'hooks\\\\gate_phase.py')
                                 .replace("harness", "no-existe"), encoding="utf-8")
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("que no existe", resultado.stdout)

    def test_settings_roto_es_falla(self):
        self.settings.write_text("{ roto", encoding="utf-8")
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("no es JSON válido", resultado.stdout)

    def test_un_check_estructural_declarado_sin_archivo_es_falla(self):
        harness.write_json(self.root / ".claude" / "rules.json",
                           {"perfil": "p", "checks_estructurales": ["build"]})
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 1)
        self.assertEqual(self.nivel_de(resultado.stdout, "sin archivo: build"), "falla")

    def test_un_check_obligatorio_que_no_existe_es_falla(self):
        harness.write_json(self.root / ".claude" / "rules.json",
                           {"perfil": "p", "checks_obligatorios": ["no_existe"]})
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 1)
        self.assertEqual(self.nivel_de(resultado.stdout, "checks_obligatorios"), "falla")
        self.assertIn("no_existe", resultado.stdout)

    def test_un_perfil_sin_checks_obligatorios_es_aviso(self):
        # Sin ellos, qué se verifica en cada fase lo decide solo el plan.
        harness.write_json(self.root / ".claude" / "rules.json", {"perfil": "p"})
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 0, resultado.stdout)
        self.assertEqual(self.nivel_de(resultado.stdout, "checks_obligatorios"), "aviso")

    def test_un_perfil_que_no_dice_donde_estan_sus_pruebas_es_aviso(self):
        # Sin eso, una fase puede reescribir un test para pasar y nadie lo marca.
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 0, resultado.stdout)
        self.assertEqual(self.nivel_de(resultado.stdout, "rutas_de_verificacion"), "aviso")

    def test_las_rutas_de_verificacion_declaradas_se_listan(self):
        harness.write_json(self.root / ".claude" / "rules.json",
                           {"perfil": "p", "rutas_de_verificacion": ["tests/*"]})
        resultado = self.doctor()
        self.assertEqual(self.nivel_de(resultado.stdout, "tests/*"), "ok")

    def test_dice_con_que_prefijo_se_arman_los_ids_de_ticket(self):
        resultado = self.doctor()
        self.assertEqual(self.nivel_de(resultado.stdout, "ISR-<número>"), "ok")
        harness.write_json(self.root / ".claude" / "rules.json",
                           {"perfil": "p", "prefijo_ticket": "LON"})
        self.assertEqual(self.nivel_de(self.doctor().stdout, "LON-<número>"), "ok")

    def test_un_prefijo_de_ticket_que_no_sirve_es_falla(self):
        harness.write_json(self.root / ".claude" / "rules.json",
                           {"perfil": "p", "prefijo_ticket": "mi proyecto"})
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 1)
        self.assertEqual(self.nivel_de(resultado.stdout, "prefijo_ticket"), "falla")

    def test_los_checks_obligatorios_que_existen_se_listan(self):
        harness.write_json(self.root / ".claude" / "rules.json", {
            "perfil": "p", "checks_obligatorios": ["reglas"], "grupos": {"reglas": ["r1"]},
            "prohibido": [{"id": "r1", "archivos": [".js"], "patron": "x"}]})
        resultado = self.doctor()
        self.assertEqual(self.nivel_de(resultado.stdout, "checks obligatorios en toda fase"),
                         "ok")

    def test_rules_json_roto_es_falla(self):
        (self.root / ".claude" / "rules.json").write_text("{ roto", encoding="utf-8")
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 1)
        self.assertEqual(self.nivel_de(resultado.stdout, "rules.json no se puede leer"),
                         "falla")

    def test_harness_fuera_del_gitignore_es_aviso_y_no_falla(self):
        (self.root / ".gitignore").write_text("bin/\n", encoding="utf-8")
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 0, resultado.stdout)
        self.assertEqual(self.nivel_de(resultado.stdout, "no está en .gitignore"), "aviso")

    def test_fuera_de_un_proyecto_avisa(self):
        with tempfile.TemporaryDirectory() as vacio:
            resultado = correr("doctor", "--project", vacio, "--settings", str(self.settings))
        self.assertEqual(resultado.returncode, 0, resultado.stdout)
        self.assertEqual(self.nivel_de(resultado.stdout, "no está dentro de un proyecto"),
                         "aviso")

    def test_prohibidas_sin_probador_del_proyecto_es_falla(self):
        harness.write_json(self.root / ".claude" / "prueba_asistida.json", {
            "navegador": None, "base": {"servidor": "b", "prohibidas": ["srv__x"]}})
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("el bloqueo no es técnico", resultado.stdout)

    def test_tras_el_setup_el_probador_bloquea_las_prohibidas(self):
        correr("setup-prueba", "--project", str(self.root), "--sin-navegador",
               "--base", "b", "--prohibida", "srv__x")
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 0, resultado.stdout)
        self.assertEqual(self.nivel_de(resultado.stdout, "bloquea las prohibidas"), "ok")

    def test_muestra_la_fase_activa(self):
        plan = {"ticket_id": "T-1", "perfil": "p", "fases": [{
            "id": "fase_1", "titulo": "t", "pasos": ["p"], "anclajes": [],
            "criterio_exito": "c", "checks_deterministas": [],
            "prueba_manual": {"requerida": False}, "herramientas_permitidas": ["edit"],
            "max_reintentos": 3, "depende_de": []}]}
        harness.write_json(harness.ticket_dir(self.root, "T-1") / "plan.json", plan)
        correr("open-ticket", "--project", str(self.root), "--ticket-id", "T-1",
               "--nroticket", "1", "--desarrollador", "DEV", "--fecha", "01-01-2026",
               "--perfil", "p")
        correr("aprobar-plan", "--sin-auditar", "prueba", "--project", str(self.root))
        correr("open-fase", "--project", str(self.root), "--fase", "fase_1")
        self.assertIn("T-1/fase_1: en_ejecucion, intento 1/3", self.doctor().stdout)


class TestEnZCode(ConProyecto):
    """ZCode registra los hooks en otro archivo y exige que estén activados."""

    def setUp(self):
        super().setUp()
        hooks = RAIZ / "harness" / "hooks"
        self.config = Path(self._tmp.name) / "config.json"
        self.config.write_text(json.dumps({"hooks": {"enabled": True, "events": {
            "PostToolUse": [{"matcher": "Edit|Write|MultiEdit", "hooks": [
                {"type": "process", "command": sys.executable,
                 "args": [str(hooks / "check_rules.py")]}]}],
            "Stop": [{"hooks": [
                {"type": "process", "command": sys.executable,
                 "args": [str(hooks / "gate_phase.py")]}]}]}}}), encoding="utf-8")

    def doctor(self, *extra: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(CLI), "doctor", "--project", str(self.root),
             "--settings", str(self.config), *extra],
            capture_output=True, text=True, encoding="utf-8",
            env={**os.environ, anfitrion.VARIABLE: "zcode"})

    def _datos(self) -> dict:
        return json.loads(self.config.read_text(encoding="utf-8"))

    def _guardar(self, datos: dict) -> None:
        self.config.write_text(json.dumps(datos), encoding="utf-8")

    def _reemplazar(self, ruta: str, nueva: str) -> None:
        """Cambia una ruta en la configuración. Dentro del JSON va escapada: en Windows
        las barras invertidas están duplicadas, y buscar la ruta tal cual no la halla."""
        texto = self.config.read_text(encoding="utf-8")
        escapada = json.dumps(ruta)[1:-1]
        self.assertIn(escapada, texto)
        self.config.write_text(texto.replace(escapada, nueva), encoding="utf-8")

    def test_hooks_activados_y_registrados_estan_bien(self):
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 0, resultado.stdout + resultado.stderr)
        self.assertEqual(self.nivel_de(resultado.stdout, "hook PostToolUse"), "ok")
        self.assertEqual(self.nivel_de(resultado.stdout, "hook Stop"), "ok")

    def test_avisa_que_en_zcode_no_hay_guardia_del_estado(self):
        resultado = self.doctor()
        self.assertEqual(self.nivel_de(resultado.stdout, "guardia del estado"), "aviso")
        self.assertIn("solo por el prompt", resultado.stdout)

    def test_sin_los_hooks_activados_es_falla(self):
        # Con `enabled` en falso ZCode no ejecuta ningún hook, aunque estén registrados.
        datos = self._datos()
        del datos["hooks"]["enabled"]
        self._guardar(datos)
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 1)
        self.assertEqual(self.nivel_de(resultado.stdout, "hooks están desactivados"), "falla")

    def test_un_hook_sin_registrar_es_falla_con_remedio(self):
        datos = self._datos()
        del datos["hooks"]["events"]["Stop"]
        self._guardar(datos)
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 1)
        self.assertEqual(self.nivel_de(resultado.stdout, "hook Stop"), "falla")

    def test_un_script_que_no_existe_es_falla(self):
        # La carpeta de arriba es la que cambia: el hook sigue siendo nuestro.
        self._reemplazar(str(RAIZ), "/no/existe")
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 1)
        self.assertEqual(self.nivel_de(resultado.stdout, "hook PostToolUse"), "falla")
        self.assertIn("que no existe", resultado.stdout)

    def test_un_interprete_que_no_existe_es_falla(self):
        self._reemplazar(sys.executable, "/no/existe")
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("intérprete", resultado.stdout)

    def test_avisa_de_un_agente_del_perfil_que_zcode_no_carga(self):
        agentes = self.root / ".claude" / "agents"
        agentes.mkdir()
        (agentes / "agent-api.md").write_text("---\nname: agent-api\n---\n\ncuerpo\n",
                                              encoding="utf-8")
        resultado = self.doctor()
        self.assertEqual(resultado.returncode, 0, resultado.stdout)
        self.assertEqual(self.nivel_de(resultado.stdout, "agentes del perfil"), "aviso")


class TestEscepticoInstalado(unittest.TestCase):
    def nivel(self, instalado) -> tuple[str, str]:
        with mock.patch.object(anfitrion, "modelo_del_esceptico_instalado",
                               return_value=instalado):
            (nivel, texto, _), = doctor._esceptico()
        return nivel, texto

    def test_con_un_modelo_fijo_esta_bien(self):
        self.assertEqual(self.nivel("cuenta/GLM-5.4"),
                         (doctor.OK, "el escéptico juzga con cuenta/GLM-5.4 (fijo en su definición)"))

    def test_si_hereda_avisa(self):
        # `sonnet`, `opus` y `haiku` no fijan modelo en ZCode: heredan el de la sesión.
        for instalado in ("sonnet", "inherit", None):
            with self.subTest(instalado=instalado):
                nivel, texto = self.nivel(instalado)
                self.assertEqual(nivel, doctor.AVISO)
                self.assertIn("hereda el modelo de la sesión", texto)


class TestContraLaFuente(unittest.TestCase):
    def test_nombra_lo_que_falta_y_lo_que_difiere(self):
        with tempfile.TemporaryDirectory() as tmp:
            fuente, instalado = Path(tmp) / "fuente", Path(tmp) / "instalado"
            for base in (fuente / "harness", instalado):
                (base / "hooks").mkdir(parents=True)
                (base / "agents").mkdir()
                (base / "hooks" / "cli.py").write_text("igual\n", encoding="utf-8")
            (fuente / "harness" / "hooks" / "probe_hook.py").write_text("x", encoding="utf-8")
            (fuente / "harness" / "agents" / "a.md").write_text("nuevo\n", encoding="utf-8")
            (instalado / "agents" / "a.md").write_text("viejo\n", encoding="utf-8")
            (fuente / "harness" / "agents" / "b.md").write_text("b\n", encoding="utf-8")
            (nivel, texto, _), = doctor._contra_la_fuente(instalado, fuente)
        self.assertEqual(nivel, doctor.AVISO)
        self.assertIn("agents/a.md (distinto)", texto)
        self.assertIn("agents/b.md (falta)", texto)
        self.assertNotIn("probe_hook", texto)
        self.assertNotIn("cli.py", texto)

    def test_los_finales_de_linea_no_cuentan_como_diferencia(self):
        with tempfile.TemporaryDirectory() as tmp:
            fuente, instalado = Path(tmp) / "fuente", Path(tmp) / "instalado"
            (fuente / "harness" / "hooks").mkdir(parents=True)
            (instalado / "hooks").mkdir(parents=True)
            (fuente / "harness" / "hooks" / "cli.py").write_bytes(b"a\nb\n")
            (instalado / "hooks" / "cli.py").write_bytes(b"a\r\nb\r\n")
            (nivel, _, _), = doctor._contra_la_fuente(instalado, fuente)
        self.assertEqual(nivel, doctor.OK)

    def test_lo_que_el_despliegue_no_instala_no_cuenta_como_falta(self):
        # Finder deja .DS_Store en la fuente (visto el 09-12-2026, en macOS) y el
        # despliegue no los instala: avisar de que faltan sería un aviso que no se va.
        with tempfile.TemporaryDirectory() as tmp:
            fuente, instalado = Path(tmp) / "fuente", Path(tmp) / "instalado"
            for base in (fuente / "harness", instalado):
                (base / "hooks").mkdir(parents=True)
                (base / "hooks" / "cli.py").write_text("igual\n", encoding="utf-8")
            (fuente / "harness" / "hooks" / ".DS_Store").write_bytes(b"\x00\x00")
            (nivel, texto, _), = doctor._contra_la_fuente(instalado, fuente)
        self.assertEqual(nivel, doctor.OK, texto)

    def test_el_doctor_no_exige_nada_que_el_despliegue_deje_fuera(self):
        # Las dos listas nacen juntas: si el despliegue deja de instalar algo, el doctor
        # tiene que dejar de esperarlo.
        import deploy  # noqa: E402 — está en la raíz del repo
        for nombre in deploy.NO_SE_INSTALA:
            with self.subTest(archivo=nombre):
                self.assertIn(nombre, doctor.NO_SE_DESPLIEGA)


class TestContraLaFuenteEnZCode(unittest.TestCase):
    """Lo instalado en ZCode no es igual a la fuente: es la fuente ya adaptada."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.fuente, self.instalado = Path(self._tmp.name) / "f", Path(self._tmp.name) / "i"
        self.entorno = mock.patch.dict(os.environ, {anfitrion.VARIABLE: "zcode"})
        self.entorno.start()
        self.addCleanup(self.entorno.stop)

    def _pieza(self, carpeta: str, nombre: str, fuente: str, instalado: str) -> None:
        for base, texto in ((self.fuente / "harness", fuente), (self.instalado, instalado)):
            (base / carpeta).mkdir(parents=True, exist_ok=True)
            (base / carpeta / nombre).write_text(texto, encoding="utf-8")

    def comparar(self) -> list[doctor.Linea]:
        return doctor._contra_la_fuente(self.instalado, self.fuente)

    def test_un_agente_adaptado_no_cuenta_como_distinto(self):
        cuerpo = "\n\ndudas del código\n"
        self._pieza("agents", "reflector.md",
                    f"---\nname: reflector\ntools: Read, Grep, Glob\nmodel: sonnet\n---{cuerpo}",
                    f"---\nname: reflector\ntools: Read, Bash\nmodel: sonnet\n---{cuerpo}")
        (nivel, _, _), = self.comparar()
        self.assertEqual(nivel, doctor.OK)

    def test_un_prompt_con_la_ruta_del_cli_reescrita_no_cuenta_como_distinto(self):
        for base in (self.fuente / "harness", self.instalado):
            (base / "skills" / "ticket-loop").mkdir(parents=True)
        (self.fuente / "harness" / "skills" / "ticket-loop" / "SKILL.md").write_text(
            f"corre {anfitrion.LITERAL_CLI} doctor\n", encoding="utf-8")
        # Con el nombre de intérprete de este sistema, que es con el que se despliega.
        instalado = anfitrion.invocacion_del_cli("zcode", anfitrion.interprete_para_textos())
        (self.instalado / "skills" / "ticket-loop" / "SKILL.md").write_text(
            f"corre {instalado} doctor\n", encoding="utf-8")
        (nivel, _, _), = self.comparar()
        self.assertEqual(nivel, doctor.OK)

    def test_un_cuerpo_de_agente_cambiado_a_mano_si_cuenta(self):
        self._pieza("agents", "curador.md",
                    "---\nname: curador\ntools: Read, Grep, Glob\n---\n\ncuerpo\n",
                    "---\nname: curador\ntools: Read, Bash\n---\n\notro cuerpo\n")
        (nivel, texto, _), = self.comparar()
        self.assertEqual(nivel, doctor.AVISO)
        self.assertIn("agents/curador.md (distinto)", texto)


if __name__ == "__main__":
    unittest.main()
