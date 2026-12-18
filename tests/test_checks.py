import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "harness" / "hooks"))
from lib import checks  # noqa: E402

CTX = {"ticket_id": "ISR-110722", "nroticket": "110722",
       "desarrollador": "OMAR RODRIGUEZ", "fecha": "28-07-2026",
       "perfil": "perfil-demo"}
CFG = {"requerido": True, "severidad": "error", "aplica_a": [".vb", ".js", ".sql", ".aspx"]}

VB_CORRECTO = """Public Class Reporte
    '--[B] ISR 110722 OMAR RODRIGUEZ 28-07-2026
    Private Sub Guardar()
        Dim x As Integer = 1
    End Sub
    '--[E] ISR 110722 OMAR RODRIGUEZ 28-07-2026
End Class
"""


class TestRegionesDeAuditoria(unittest.TestCase):
    def test_reconoce_una_region_con_sus_metadatos(self):
        regiones, sin_cerrar = checks.audit_regions(VB_CORRECTO.splitlines())
        self.assertEqual(len(regiones), 1)
        self.assertEqual(sin_cerrar, [])
        inicio, fin, meta = regiones[0]
        self.assertEqual((inicio, fin), (2, 6))
        self.assertEqual(meta["ticket"], "110722")
        self.assertEqual(meta["dev"], "OMAR RODRIGUEZ")
        self.assertEqual(meta["fecha"], "28-07-2026")

    def test_reconoce_el_formato_de_javascript(self):
        regiones, _ = checks.audit_regions([
            "//--[B] ISR 110722 OMAR RODRIGUEZ 28-07-2026",
            "var total = 1;",
            "//--[E] ISR 110722 OMAR RODRIGUEZ 28-07-2026"])
        self.assertEqual(len(regiones), 1)

    def test_reconoce_el_formato_de_aspx(self):
        regiones, _ = checks.audit_regions([
            "<%--[B] ISR 110722 OMAR RODRIGUEZ 28-07-2026--%>",
            "<asp:HiddenField ID=\"hdnX\" runat=\"server\" />",
            "<%--[E] ISR 110722 OMAR RODRIGUEZ 28-07-2026--%>"])
        self.assertEqual(len(regiones), 1)

    def test_detecta_un_bloque_abierto_sin_cerrar(self):
        regiones, sin_cerrar = checks.audit_regions([
            "'--[B] ISR 110722 OMAR RODRIGUEZ 28-07-2026", "Dim x = 1"])
        self.assertEqual(regiones, [])
        self.assertEqual(len(sin_cerrar), 1)


class TestCheckAuditComments(unittest.TestCase):
    def test_lineas_dentro_de_un_bloque_correcto_no_producen_hallazgos(self):
        agregadas = [(2, ""), (3, ""), (4, ""), (5, ""), (6, "")]
        self.assertEqual(
            checks.check_audit_comments("x.aspx.vb", VB_CORRECTO, agregadas, CTX, CFG), [])

    def test_una_linea_agregada_fuera_de_todo_bloque_es_error(self):
        texto = VB_CORRECTO + "    Dim suelta As Integer = 9\n"
        hallazgos = checks.check_audit_comments("x.aspx.vb", texto, [(8, "    Dim suelta")], CTX, CFG)
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(hallazgos[0]["severidad"], "error")
        self.assertIn("8", hallazgos[0]["detalle"])

    def test_ticket_que_no_coincide_con_el_contexto_es_error(self):
        texto = VB_CORRECTO.replace("110722", "999999")
        hallazgos = checks.check_audit_comments("x.aspx.vb", texto, [(3, "")], CTX, CFG)
        self.assertTrue(any("999999" in h["detalle"] for h in hallazgos))

    def test_no_juzga_bloques_de_tickets_viejos_que_no_toco(self):
        texto = ("'--[B] ISR 100001 JUAN PEREZ 01-01-2020\n"
                 "Dim viejo As Integer = 1\n"
                 "'--[E] ISR 100001 JUAN PEREZ 01-01-2020\n"
                 + VB_CORRECTO)
        agregadas = [(5, ""), (6, "")]
        self.assertEqual(
            checks.check_audit_comments("x.aspx.vb", texto, agregadas, CTX, CFG), [])

    def test_fecha_distinta_a_la_del_contexto_es_error(self):
        texto = VB_CORRECTO.replace("28-07-2026", "01-01-2026")
        hallazgos = checks.check_audit_comments("x.aspx.vb", texto, [(3, "")], CTX, CFG)
        self.assertTrue(any("01-01-2026" in h["detalle"] for h in hallazgos))

    def test_sin_lineas_agregadas_no_hay_nada_que_juzgar(self):
        self.assertEqual(checks.check_audit_comments("x.aspx.vb", VB_CORRECTO, [], CTX, CFG), [])


VIEJO_ENVUELVE = ("'--[B] ISR 100001 JUAN PEREZ 01-01-2020\n"
                  "Dim viejo As Integer = 1\n"
                  + VB_CORRECTO +
                  "'--[E] ISR 100001 JUAN PEREZ 01-01-2020\n")


class TestCheckAuditCommentsBloqueInterno(unittest.TestCase):
    """Un archivo que otro ticket envolvió completo: lo que se juzga es el bloque más
    interno de cada línea agregada, no todos los que la envuelven."""

    def test_bloque_del_ticket_dentro_del_par_de_otro_ticket_no_es_error(self):
        agregadas = [(n, "") for n in range(4, 9)]  # el par 110722 completo
        self.assertEqual(
            checks.check_audit_comments("x.aspx.vb", VIEJO_ENVUELVE, agregadas, CTX, CFG), [])

    def test_linea_agregada_cuyo_bloque_mas_interno_es_de_otro_ticket_es_error(self):
        hallazgos = checks.check_audit_comments(
            "x.aspx.vb", VIEJO_ENVUELVE, [(2, "Dim viejo")], CTX, CFG)
        self.assertTrue(any("100001" in h["detalle"] for h in hallazgos))
        self.assertTrue(all(h["severidad"] == "error" for h in hallazgos))

    def test_un_b_viejo_sin_cerrar_que_la_fase_no_agrego_es_aviso(self):
        texto = "'--[B] ISR 100001 JUAN PEREZ 01-01-2020\n" + VB_CORRECTO
        hallazgos = checks.check_audit_comments(
            "x.aspx.vb", texto, [(n, "") for n in range(3, 8)], CTX, CFG)
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(hallazgos[0]["severidad"], "warning")
        self.assertIn("sin su [E]", hallazgos[0]["detalle"])

    def test_un_b_agregado_sin_cerrar_es_error(self):
        texto = "Public Class X\n'--[B] ISR 110722 OMAR RODRIGUEZ 28-07-2026\nDim x = 1\n"
        hallazgos = checks.check_audit_comments(
            "x.aspx.vb", texto, [(2, ""), (3, "")], CTX, CFG)
        sin_cerrar = [h for h in hallazgos if "sin su [E]" in h["detalle"]]
        self.assertEqual(len(sin_cerrar), 1)
        self.assertEqual(sin_cerrar[0]["severidad"], "error")


class TestCheckProhibited(unittest.TestCase):
    def setUp(self):
        self.rules = {"prohibido": [
            {"id": "no_async", "archivos": [".vb"], "severidad": "error",
             "patron": r"\b(Async|Await)\s", "mensaje": "FW 3.5 no soporta async/await"},
            {"id": "no_fetch", "archivos": [".js"], "severidad": "error",
             "patron": r"\bfetch\s*\(", "mensaje": "IE11 no soporta fetch"}]}

    def test_detecta_la_violacion_solo_en_la_extension_declarada(self):
        hallazgos = checks.check_prohibited("frm.aspx.vb", [(10, "Dim x = Await Api()")], self.rules)
        self.assertEqual([h["id"] for h in hallazgos], ["no_async"])

    def test_no_aplica_reglas_de_vb_a_un_archivo_js(self):
        self.assertEqual(checks.check_prohibited("frm.js", [(10, "Await algo ")], self.rules), [])

    def test_el_detalle_incluye_archivo_linea_y_mensaje(self):
        hallazgos = checks.check_prohibited("frm.js", [(4, "fetch('/x')")], self.rules)
        self.assertIn("frm.js:4", hallazgos[0]["detalle"])
        self.assertIn("IE11", hallazgos[0]["detalle"])


class TestCheckProhibitedExcluir(unittest.TestCase):
    """`excluir`: prefijos de ruta (relativa a la raíz, con /) donde la regla no aplica."""

    def setUp(self):
        self.rules = {"prohibido": [
            {"id": "no_ddl", "archivos": [".cs"], "severidad": "error",
             "patron": r"(?i)\bCREATE\s+TABLE\b", "mensaje": "sin DDL",
             "excluir": ["tests/Proyecto.IntegracionSql/"]},
            {"id": "no_exec", "archivos": [".cs"], "severidad": "error",
             "patron": r"ExecuteNonQuery", "mensaje": "sin exec"}]}
        self.linea = [(3, 'sql = "CREATE TABLE T (Id INT)"; cmd.ExecuteNonQuery();')]

    def test_la_regla_no_aplica_dentro_del_prefijo_excluido(self):
        hallazgos = checks.check_prohibited("tests/Proyecto.IntegracionSql/Base.cs", self.linea, self.rules)
        self.assertEqual([h["id"] for h in hallazgos], ["no_exec"])

    def test_la_regla_sigue_aplicando_fuera_del_prefijo(self):
        for ruta in ("src/Api/Datos/Lector.cs", "tests/Proyecto.Tests/Base.cs",
                     "tests/Proyecto.IntegracionSqlOtro/Base.cs"):
            with self.subTest(ruta=ruta):
                hallazgos = checks.check_prohibited(ruta, self.linea, self.rules)
                self.assertEqual(sorted(h["id"] for h in hallazgos), ["no_ddl", "no_exec"])

    def test_acepta_barras_invertidas_y_prefijo_sin_barra_final(self):
        reglas = {"prohibido": [dict(self.rules["prohibido"][0], excluir=["tests\\Proyecto.IntegracionSql"])]}
        self.assertEqual(checks.check_prohibited("tests/Proyecto.IntegracionSql/Base.cs", self.linea, reglas), [])
        self.assertEqual(len(checks.check_prohibited("tests/Proyecto.IntegracionSqlOtro/Base.cs", self.linea, reglas)), 1)

    def test_no_permite_escapar_con_rutas_relativas(self):
        hallazgos = checks.check_prohibited("tests/Proyecto.IntegracionSql/../../src/Api/X.cs", self.linea, self.rules)
        self.assertIn("no_ddl", [h["id"] for h in hallazgos])

    def test_excluir_invalido_es_error_de_configuracion(self):
        reglas = {"prohibido": [dict(self.rules["prohibido"][0], excluir="tests/")]}
        hallazgos = checks.check_prohibited("src/X.cs", self.linea, reglas)
        self.assertEqual(hallazgos[0]["resultado"], "error_check")


class TestCheckNoNewDeps(unittest.TestCase):
    def setUp(self):
        self.rules = {"no_new_deps": {
            "severidad": "error", "vigilar": ["ReviewSystem.vbproj", "Web.config"],
            "patron": r"(<Reference\s+Include=|<package\s+id=|HintPath|\.dll)",
            "mensaje": "Ninguna dependencia nueva sin aprobación humana"}}

    def test_una_referencia_agregada_al_vbproj_es_error(self):
        hallazgos = checks.check_no_new_deps(
            "ReviewSystem.vbproj", [(40, '<Reference Include="Dapper" />')], self.rules)
        self.assertEqual(len(hallazgos), 1)
        self.assertEqual(hallazgos[0]["severidad"], "error")

    def test_ignora_archivos_que_no_estan_vigilados(self):
        self.assertEqual(checks.check_no_new_deps(
            "frm.aspx.vb", [(1, '<Reference Include="Dapper" />')], self.rules), [])

    def test_un_cambio_inocuo_en_un_archivo_vigilado_no_es_error(self):
        self.assertEqual(checks.check_no_new_deps(
            "Web.config", [(12, '<add key="Proyecto" value="Review System" />')], self.rules), [])


class TestReglasLimpias(unittest.TestCase):
    """Una regla que corrió y no encontró nada deja su línea: quien lee checks.json
    tiene que poder distinguir «corrió limpia» de «no corrió»."""

    REGLAS = {"grupos": {"sintaxis": ["no_fetch", "no_es6"]}}

    def test_cada_regla_sin_hallazgos_deja_una_linea_ok(self):
        lineas = checks.reglas_limpias(["no_fetch", "no_es6"], [], 3, self.REGLAS)
        self.assertEqual([(l["id"], l["resultado"]) for l in lineas],
                         [("no_fetch", "ok"), ("no_es6", "ok")])
        self.assertIn("3 archivo(s)", lineas[0]["detalle"])
        self.assertIn("grupo sintaxis", lineas[0]["detalle"])

    def test_la_regla_que_encontro_algo_no_lleva_linea_ok(self):
        hallazgos = [{"id": "no_fetch", "resultado": "fallo", "severidad": "error",
                      "detalle": "a.js:2 IE11 no soporta fetch"}]
        lineas = checks.reglas_limpias(["no_fetch", "no_es6"], hallazgos, 1, self.REGLAS)
        self.assertEqual([l["id"] for l in lineas], ["no_es6"])

    def test_una_regla_fuera_de_todo_grupo_no_nombra_ninguno(self):
        lineas = checks.reglas_limpias(["audit_comments"], [], 1, self.REGLAS)
        self.assertNotIn("grupo", lineas[0]["detalle"])

    def test_si_algo_no_pudo_correr_ninguna_regla_se_da_por_limpia(self):
        hallazgos = [{"id": "git_diff", "resultado": "error_check", "severidad": "error",
                      "detalle": "a.js: no se pudo obtener el diff"}]
        self.assertEqual(checks.reglas_limpias(["no_fetch"], hallazgos, 1, self.REGLAS), [])


if __name__ == "__main__":
    unittest.main()
