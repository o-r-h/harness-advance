import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
CLI = RAIZ / "harness" / "hooks" / "cli.py"
sys.path.insert(0, str(RAIZ / "harness" / "hooks"))
from lib import harness, state  # noqa: E402

REGLAS = {
    "perfil": "perfil-demo",
    "audit_comments": {"requerido": True, "severidad": "error",
                       "aplica_a": [".vb", ".js"]},
    "prohibido": [{"id": "no_fetch", "archivos": [".js"], "severidad": "error",
                   "patron": r"\bfetch\s*\(", "mensaje": "IE11 no soporta fetch"},
                  {"id": "no_es6", "archivos": [".js"], "severidad": "warning",
                   "patron": r"=>", "mensaje": "preferir function"}],
    "checks_estructurales": [],
    "grupos": {"ie11_syntax": ["no_fetch", "no_es6"]},
}

PLAN = {
    "ticket_id": "ISR-110722", "perfil": "perfil-demo",
    "fases": [{"id": "fase_1", "titulo": "t", "pasos": ["p"], "anclajes": [],
               "criterio_exito": "c", "checks_deterministas": ["audit_comments", "ie11_syntax"],
               "prueba_manual": {"requerida": True}, "herramientas_permitidas": ["edit"],
               "max_reintentos": 3, "depende_de": []}]}


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True)


def correr(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args],
                          capture_output=True, text=True, encoding="utf-8")


class TestRunChecks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / ".claude").mkdir()
        harness.write_json(self.root / ".claude" / "rules.json", REGLAS)
        _git(self.root, "init")
        _git(self.root, "config", "user.email", "t@t.t")
        _git(self.root, "config", "user.name", "t")
        (self.root / "frm.js").write_text("var a = 1;\n", encoding="utf-8")
        _git(self.root, "add", ".")
        _git(self.root, "commit", "-m", "base")
        harness.write_json(harness.ticket_dir(self.root, "ISR-110722") / "plan.json", PLAN)
        correr("open-ticket", "--project", str(self.root), "--ticket-id", "ISR-110722",
               "--nroticket", "110722", "--desarrollador", "OMAR RODRIGUEZ",
               "--fecha", "28-07-2026", "--perfil", "perfil-demo")
        correr("aprobar-plan", "--sin-auditar", "prueba", "--project", str(self.root))
        correr("open-fase", "--project", str(self.root), "--fase", "fase_1")

    def tearDown(self):
        self.tmp.cleanup()

    def reescribir_plan(self, plan: dict) -> None:
        """El plan cambia con la fase abierta y el humano lo vuelve a aprobar: sin
        eso, el plan dejaría de valer."""
        harness.write_json(harness.ticket_dir(self.root, "ISR-110722") / "plan.json", plan)
        aprobado = correr("aprobar-plan", "--sin-auditar", "prueba", "--project", str(self.root))
        assert aprobado.returncode == 0, aprobado.stderr

    def leer_checks(self) -> dict:
        return harness.read_json(
            harness.intento_dir(self.root, "ISR-110722", "fase_1", 1) / "checks.json")

    def test_un_error_deja_el_agregado_en_fallo_y_exit_1(self):
        (self.root / "frm.js").write_text("var a = 1;\nvar b = 2;\n", encoding="utf-8")
        resultado = correr("run-checks", "--project", str(self.root))
        self.assertEqual(resultado.returncode, 1)
        datos = self.leer_checks()
        self.assertEqual(datos["resultado"], "fallo")
        self.assertTrue(any(c["id"] == "audit_comments" for c in datos["checks"]))

    def test_solo_warnings_deja_el_agregado_en_ok_y_exit_0(self):
        (self.root / "frm.js").write_text(
            "var a = 1;\n"
            "//--[B] ISR 110722 OMAR RODRIGUEZ 28-07-2026\n"
            "var g = (x) => x;\n"
            "//--[E] ISR 110722 OMAR RODRIGUEZ 28-07-2026\n", encoding="utf-8")
        resultado = correr("run-checks", "--project", str(self.root))
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        datos = self.leer_checks()
        self.assertEqual(datos["resultado"], "ok")
        self.assertTrue(any(c["id"] == "no_es6" and c["severidad"] == "warning"
                            for c in datos["checks"]))

    def test_las_reglas_que_corren_limpias_quedan_en_checks_json(self):
        (self.root / "frm.js").write_text(
            "var a = 1;\n"
            "//--[B] ISR 110722 OMAR RODRIGUEZ 28-07-2026\n"
            "var g = (x) => x;\n"
            "//--[E] ISR 110722 OMAR RODRIGUEZ 28-07-2026\n", encoding="utf-8")
        resultado = correr("run-checks", "--project", str(self.root))
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        por_id = {}
        for c in self.leer_checks()["checks"]:
            por_id.setdefault(c["id"], []).append(c)
        self.assertEqual([c["resultado"] for c in por_id["no_fetch"]], ["ok"])
        self.assertIn("grupo ie11_syntax", por_id["no_fetch"][0]["detalle"])
        self.assertEqual([c["resultado"] for c in por_id["audit_comments"]], ["ok"])
        # La que sí encontró algo queda solo con su hallazgo.
        self.assertEqual([c["resultado"] for c in por_id["no_es6"]], ["fallo"])
        self.assertNotIn("sin_hallazgos", por_id)
        self.assertIn("1 no bloqueante(s)", resultado.stdout)

    def test_sin_cambios_el_agregado_es_ok(self):
        resultado = correr("run-checks", "--project", str(self.root))
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertEqual(self.leer_checks()["resultado"], "ok")

    def test_el_checks_json_cumple_su_contrato(self):
        (self.root / "frm.js").write_text("var a = 1;\nvar b = 2;\n", encoding="utf-8")
        correr("run-checks", "--project", str(self.root))
        ruta = harness.intento_dir(self.root, "ISR-110722", "fase_1", 1) / "checks.json"
        resultado = correr("validate", "--project", str(self.root),
                           "--contrato", "checks", "--archivo", str(ruta))
        self.assertEqual(resultado.returncode, 0, resultado.stderr)

    def con_check_roto(self, checks=("roto",)) -> None:
        """Un check estructural que revienta al correr, y una fase que lo pide."""
        destino = self.root / ".claude" / "checks"
        destino.mkdir()
        (destino / "roto.py").write_text(
            "def run(project_root, archivos, ctx):\n"
            "    raise RuntimeError('bug del harness')\n", encoding="utf-8")
        reglas = dict(REGLAS, checks_estructurales=["roto"])
        harness.write_json(self.root / ".claude" / "rules.json", reglas)
        plan = json.loads(json.dumps(PLAN))
        plan["fases"][0]["checks_deterministas"] = list(checks)
        self.reescribir_plan(plan)
        (self.root / "frm.js").write_text("var a = 1;\nvar b = 2;\n", encoding="utf-8")

    def test_un_check_que_no_corrio_deja_el_agregado_en_no_verificado_y_exit_3(self):
        # Un bug del harness no es un bug del código, pero tampoco es "ok": lo que
        # ese check debía comprobar quedó sin comprobar.
        self.con_check_roto()
        resultado = correr("run-checks", "--project", str(self.root))
        self.assertEqual(resultado.returncode, 3, resultado.stderr)
        datos = self.leer_checks()
        self.assertTrue(any(c["resultado"] == "error_check" for c in datos["checks"]))
        self.assertEqual(datos["resultado"], "no_verificado")
        self.assertNotIn("sin_verificar_aceptado", datos)
        self.assertIn("roto", resultado.stderr)

    def test_un_check_que_no_corrio_no_avanza_la_fase_ni_gasta_intento(self):
        self.con_check_roto()
        correr("run-checks", "--project", str(self.root))
        estado = self.estado()
        self.assertEqual((estado["estado"], estado["intento_actual"],
                          estado["historial_fallos"]), ("en_ejecucion", 1, []))

    def test_el_humano_acepta_seguir_sin_verificar_y_queda_su_motivo(self):
        self.con_check_roto()
        resultado = correr("run-checks", "--project", str(self.root),
                           "--aceptar-sin-verificar", "esta máquina no tiene el compilador")
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        datos = self.leer_checks()
        self.assertEqual(datos["resultado"], "no_verificado")
        self.assertEqual(datos["sin_verificar_aceptado"],
                         {"motivo": "esta máquina no tiene el compilador", "checks": ["roto"]})
        estado = self.estado()
        self.assertEqual((estado["estado"], estado["historial_fallos"]), ("en_verificacion", []))

    def test_aceptar_sin_verificar_con_el_motivo_en_blanco_no_acepta(self):
        self.con_check_roto()
        resultado = correr("run-checks", "--project", str(self.root),
                           "--aceptar-sin-verificar", "   ")
        self.assertEqual(resultado.returncode, 3, resultado.stderr)
        self.assertEqual(self.estado()["estado"], "en_ejecucion")

    def test_aceptar_sin_verificar_no_tapa_un_fallo_bloqueante(self):
        self.con_check_roto(checks=("audit_comments", "roto"))
        resultado = correr("run-checks", "--project", str(self.root),
                           "--aceptar-sin-verificar", "no importa")
        self.assertEqual(resultado.returncode, 1)
        self.assertEqual(self.leer_checks()["resultado"], "fallo")
        estado = self.estado()
        self.assertEqual((estado["estado"], estado["intento_actual"]), ("en_correccion", 2))

    def test_aceptar_sin_verificar_sin_nada_que_aceptar_no_deja_marca(self):
        resultado = correr("run-checks", "--project", str(self.root),
                           "--aceptar-sin-verificar", "por si acaso")
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        datos = self.leer_checks()
        self.assertEqual(datos["resultado"], "ok")
        self.assertNotIn("sin_verificar_aceptado", datos)

    def test_el_checks_json_no_verificado_cumple_su_contrato(self):
        self.con_check_roto()
        correr("run-checks", "--project", str(self.root),
               "--aceptar-sin-verificar", "esta máquina no tiene el compilador")
        ruta = harness.intento_dir(self.root, "ISR-110722", "fase_1", 1) / "checks.json"
        resultado = correr("validate", "--project", str(self.root),
                           "--contrato", "checks", "--archivo", str(ruta))
        self.assertEqual(resultado.returncode, 0, resultado.stderr)

    def ids_de_checks(self) -> list[str]:
        """Los checks que corrieron, sin el aviso de que el test reescribió rules.json."""
        return [c["id"] for c in self.leer_checks()["checks"]
                if c["id"] != "verificacion_tocada"]

    def con_obligatorios(self, obligatorios, checks_del_plan=()) -> None:
        """El perfil exige `obligatorios` en toda fase; el plan pide `checks_del_plan`."""
        harness.write_json(self.root / ".claude" / "rules.json",
                           dict(REGLAS, audit_comments={"requerido": False},
                                checks_obligatorios=list(obligatorios)))
        plan = json.loads(json.dumps(PLAN))
        plan["fases"][0]["checks_deterministas"] = list(checks_del_plan)
        self.reescribir_plan(plan)
        (self.root / "frm.js").write_text("var a = 1;\nfetch('/x');\n", encoding="utf-8")

    def test_un_check_obligatorio_del_perfil_corre_aunque_el_plan_no_lo_pida(self):
        # Qué se verifica no lo elige quien hace el plan: el plan solo agrega.
        self.con_obligatorios(["no_fetch"])
        resultado = correr("run-checks", "--project", str(self.root))
        self.assertEqual(resultado.returncode, 1, resultado.stderr)
        self.assertEqual(self.ids_de_checks(), ["no_fetch"])

    def test_un_obligatorio_puede_ser_un_grupo(self):
        self.con_obligatorios(["ie11_syntax"])
        resultado = correr("run-checks", "--project", str(self.root))
        self.assertEqual(resultado.returncode, 1, resultado.stderr)
        self.assertIn("no_fetch", self.ids_de_checks())

    def test_un_check_obligatorio_que_el_plan_tambien_pide_corre_una_sola_vez(self):
        self.con_obligatorios(["no_fetch"], checks_del_plan=["ie11_syntax", "no_fetch"])
        correr("run-checks", "--project", str(self.root))
        self.assertEqual(self.ids_de_checks().count("no_fetch"), 1)

    def test_un_obligatorio_que_no_existe_no_pasa_en_silencio(self):
        self.con_obligatorios(["no_existe"])
        resultado = correr("run-checks", "--project", str(self.root))
        self.assertEqual(resultado.returncode, 3, resultado.stderr)
        hallazgo = next(c for c in self.leer_checks()["checks"] if c["id"] == "no_existe")
        self.assertEqual(hallazgo["resultado"], "error_check")
        self.assertIn("checks_obligatorios", hallazgo["detalle"])

    def test_un_check_estructural_obligatorio_corre_una_sola_vez(self):
        destino = self.root / ".claude" / "checks"
        destino.mkdir()
        (destino / "siempre_falla.py").write_text(
            "def run(project_root, archivos, ctx):\n"
            "    return [{'id': 'siempre_falla', 'resultado': 'fallo',\n"
            "             'severidad': 'error', 'detalle': 'falla a propósito'}]\n",
            encoding="utf-8")
        harness.write_json(self.root / ".claude" / "rules.json",
                           dict(REGLAS, checks_estructurales=["siempre_falla"],
                                checks_obligatorios=["siempre_falla"]))
        plan = json.loads(json.dumps(PLAN))
        plan["fases"][0]["checks_deterministas"] = ["siempre_falla"]
        self.reescribir_plan(plan)
        correr("run-checks", "--project", str(self.root))
        self.assertEqual(self.ids_de_checks(), ["siempre_falla"])

    def test_un_check_estructural_declarado_sin_archivo_es_error_check_y_no_silencio(self):
        # El perfil lo declara y la fase lo pide, pero nadie desplegó el .py:
        # pasar en silencio haría creer que se verificó.
        reglas = dict(REGLAS, checks_estructurales=["designer_sync"])
        harness.write_json(self.root / ".claude" / "rules.json", reglas)
        plan = json.loads(json.dumps(PLAN))
        plan["fases"][0]["checks_deterministas"] = ["designer_sync"]
        self.reescribir_plan(plan)
        (self.root / "frm.js").write_text("var a = 1;\nvar b = 2;\n", encoding="utf-8")
        correr("run-checks", "--project", str(self.root))
        hallazgo = next(c for c in self.leer_checks()["checks"] if c["id"] == "designer_sync")
        self.assertEqual(hallazgo["resultado"], "error_check")
        self.assertIn("designer_sync.py", hallazgo["detalle"])

    def test_un_check_estructural_valido_se_ejecuta(self):
        destino = self.root / ".claude" / "checks"
        destino.mkdir()
        (destino / "siempre_falla.py").write_text(
            "def run(project_root, archivos, ctx):\n"
            "    return [{'id': 'siempre_falla', 'resultado': 'fallo',\n"
            "             'severidad': 'error', 'detalle': 'falla a propósito'}]\n",
            encoding="utf-8")
        reglas = dict(REGLAS, checks_estructurales=["siempre_falla"])
        harness.write_json(self.root / ".claude" / "rules.json", reglas)
        plan = json.loads(json.dumps(PLAN))
        plan["fases"][0]["checks_deterministas"] = ["siempre_falla"]
        self.reescribir_plan(plan)
        (self.root / "frm.js").write_text("var a = 1;\nvar b = 2;\n", encoding="utf-8")
        resultado = correr("run-checks", "--project", str(self.root))
        self.assertEqual(resultado.returncode, 1)
        self.assertTrue(any(c["id"] == "siempre_falla" for c in self.leer_checks()["checks"]))


    def estado(self) -> dict:
        return state.leer_fase(self.root, "ISR-110722", "fase_1")

    def test_un_fallo_bloqueante_queda_en_el_historial_con_origen_check(self):
        (self.root / "frm.js").write_text("var a = 1;\nvar b = 2;\n", encoding="utf-8")
        resultado = correr("run-checks", "--project", str(self.root))
        self.assertEqual(resultado.returncode, 1)
        estado = self.estado()
        self.assertEqual(estado["estado"], "en_correccion")
        self.assertEqual(estado["intento_actual"], 2)
        fallo = estado["historial_fallos"][0]
        self.assertEqual((fallo["intento"], fallo["origen"]), (1, "check"))
        self.assertIn("audit_comments", fallo["razon"])
        self.assertEqual(self.leer_checks()["intento"], 1)

    def test_un_fallo_en_el_ultimo_intento_escala(self):
        plan = json.loads(json.dumps(PLAN))
        plan["fases"][0]["max_reintentos"] = 1
        self.reescribir_plan(plan)
        harness.write_json(harness.fase_dir(self.root, "ISR-110722", "fase_1")
                           / "fase_state.json",
                           dict(self.estado(), max_reintentos=1))
        (self.root / "frm.js").write_text("var a = 1;\nvar b = 2;\n", encoding="utf-8")
        resultado = correr("run-checks", "--project", str(self.root))
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("escalado", resultado.stdout)
        estado = self.estado()
        self.assertEqual((estado["estado"], estado["intento_actual"]), ("escalado", 1))

    def test_checks_ok_dejan_la_fase_en_verificacion(self):
        resultado = correr("run-checks", "--project", str(self.root))
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        estado = self.estado()
        self.assertEqual((estado["estado"], estado["historial_fallos"]), ("en_verificacion", []))

    def test_se_rechaza_fuera_del_ciclo_de_ejecucion(self):
        for nuevo in ("esperando_humano", "aprobada", "escalado"):
            with self.subTest(estado=nuevo):
                state.set_estado(self.root, "ISR-110722", "fase_1", nuevo)
                resultado = correr("run-checks", "--project", str(self.root))
                self.assertEqual(resultado.returncode, 1)
                self.assertIn(nuevo, resultado.stderr)
                self.assertFalse((harness.intento_dir(self.root, "ISR-110722", "fase_1", 1)
                                  / "checks.json").exists())
                self.assertEqual(self.estado()["historial_fallos"], [])


SIN_AUDITAR = "var a = 1;\nvar b = 2;\n"
CON_FETCH = ("var a = 1;\n"
             "//--[B] ISR 110722 OMAR RODRIGUEZ 28-07-2026\n"
             "fetch('/x');\n"
             "//--[E] ISR 110722 OMAR RODRIGUEZ 28-07-2026\n")


class ConFaseAbierta(unittest.TestCase):
    """La misma fase abierta de TestRunChecks, sin heredar sus tests."""
    setUp = TestRunChecks.setUp
    tearDown = TestRunChecks.tearDown
    estado = TestRunChecks.estado

    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return correr(*args, "--project", str(self.root))

    def escribir(self, texto: str) -> None:
        (self.root / "frm.js").write_text(texto, encoding="utf-8")

    def intento(self, numero: int) -> Path:
        return harness.intento_dir(self.root, "ISR-110722", "fase_1", numero)


class TestEnsayo(ConFaseAbierta):
    def test_no_gasta_intento_ni_mueve_la_fase(self):
        self.escribir(SIN_AUDITAR)
        r = self.cli("run-checks", "--ensayo")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("audit_comments", r.stdout)
        self.assertIn("no se gastó", r.stdout)
        estado = self.estado()
        self.assertEqual((estado["estado"], estado["intento_actual"],
                          estado["historial_fallos"]), ("en_ejecucion", 1, []))
        self.assertFalse((self.intento(1) / "checks.json").exists())
        ensayo = harness.read_json(self.intento(1) / "ensayo.json")
        self.assertEqual((ensayo["numero"], ensayo["resultado"]), (1, "fallo"))

    def test_un_ensayo_limpio_sale_con_0_y_no_entrega(self):
        r = self.cli("run-checks", "--ensayo")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("run-checks", r.stdout)
        self.assertEqual(self.estado()["estado"], "en_ejecucion")
        self.assertFalse((self.intento(1) / "checks.json").exists())

    def test_tiene_tope_por_intento(self):
        self.escribir(SIN_AUDITAR)
        for _ in range(3):
            self.assertEqual(self.cli("run-checks", "--ensayo").returncode, 1)
        r = self.cli("run-checks", "--ensayo")
        self.assertEqual(r.returncode, 1)
        self.assertIn("3 ensayos", r.stderr)
        self.assertEqual(harness.read_json(self.intento(1) / "ensayo.json")["numero"], 3)
        self.assertEqual(self.estado()["intento_actual"], 1)

    def test_el_tope_es_el_que_fijan_los_ajustes_del_proyecto(self):
        harness.write_json(self.root / ".claude" / "ajustes.json", {"limites": {"ensayos": 1}})
        self.escribir(SIN_AUDITAR)
        primero = self.cli("run-checks", "--ensayo")
        self.assertIn("ENSAYO 1/1", primero.stdout)
        self.assertIn("0 ensayo(s) más", primero.stdout)
        segundo = self.cli("run-checks", "--ensayo")
        self.assertEqual(segundo.returncode, 1)
        self.assertIn("1 ensayos", segundo.stderr)
        self.assertEqual(harness.read_json(self.intento(1) / "ensayo.json")["numero"], 1)

    def test_el_tope_se_cuenta_de_nuevo_en_el_intento_siguiente(self):
        self.escribir(SIN_AUDITAR)
        for _ in range(3):
            self.cli("run-checks", "--ensayo")
        self.assertEqual(self.cli("run-checks").returncode, 1)
        self.assertEqual(self.estado()["intento_actual"], 2)
        self.escribir(CON_FETCH)
        r = self.cli("run-checks", "--ensayo")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertEqual(harness.read_json(self.intento(2) / "ensayo.json")["numero"], 1)

    def test_avisa_si_ese_check_ya_fallo_en_la_entrega_anterior(self):
        self.escribir(SIN_AUDITAR)
        self.cli("run-checks")
        r = self.cli("run-checks", "--ensayo")
        self.assertIn("ya falló en el intento anterior", r.stdout)
        self.assertIn("escala", r.stdout)
        self.assertEqual(self.estado()["estado"], "en_correccion")

    def test_solo_se_ensaya_mientras_se_ejecuta_o_se_corrige(self):
        state.set_estado(self.root, "ISR-110722", "fase_1", "en_verificacion")
        r = self.cli("run-checks", "--ensayo")
        self.assertEqual(r.returncode, 1)
        self.assertIn("en_verificacion", r.stderr)
        self.assertFalse((self.intento(1) / "ensayo.json").exists())

    def test_no_se_combina_con_aceptar_sin_verificar(self):
        r = self.cli("run-checks", "--ensayo", "--aceptar-sin-verificar", "x")
        self.assertEqual(r.returncode, 1)
        self.assertFalse((self.intento(1) / "ensayo.json").exists())


class TestReglaDeParada(ConFaseAbierta):
    def test_el_mismo_check_en_dos_entregas_seguidas_escala_con_intentos_de_sobra(self):
        self.escribir(SIN_AUDITAR)
        self.assertEqual(self.cli("run-checks").returncode, 1)
        self.assertEqual(self.estado()["estado"], "en_correccion")
        self.escribir(SIN_AUDITAR + "var c = 3;\n")
        r = self.cli("run-checks")
        self.assertEqual(r.returncode, 1)
        self.assertIn("audit_comments", r.stdout)
        self.assertIn("regla de parada", r.stdout.lower())
        estado = self.estado()
        self.assertEqual((estado["estado"], estado["intento_actual"],
                          estado["max_reintentos"]), ("escalado", 2, 3))
        self.assertIn("repite", estado["historial_fallos"][1]["razon"])

    def test_un_check_distinto_gasta_el_intento_pero_no_escala(self):
        self.escribir(SIN_AUDITAR)
        self.cli("run-checks")
        self.escribir(CON_FETCH)
        r = self.cli("run-checks")
        self.assertEqual(r.returncode, 1)
        estado = self.estado()
        self.assertEqual((estado["estado"], estado["intento_actual"]), ("en_correccion", 3))
        self.assertNotIn("repite", estado["historial_fallos"][1]["razon"])

    def test_el_primer_intento_tras_reabrir_no_cuenta_como_repeticion(self):
        self.escribir(SIN_AUDITAR)
        self.cli("run-checks")
        self.cli("run-checks")
        self.assertEqual(self.estado()["estado"], "escalado")
        state.reabrir_fase(self.root, "ISR-110722", "fase_1", "falta el bloque de auditoría",
                           "11-12-2026", intentos=3)
        self.assertEqual(self.cli("run-checks").returncode, 1)
        estado = self.estado()
        self.assertEqual((estado["estado"], estado["intento_actual"]), ("en_correccion", 4))
        self.cli("run-checks")
        self.assertEqual(self.estado()["estado"], "escalado")


if __name__ == "__main__":
    unittest.main()
