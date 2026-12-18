import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
CLI = RAIZ / "harness" / "hooks" / "cli.py"
sys.path.insert(0, str(RAIZ / "harness" / "hooks"))
from lib import harness  # noqa: E402

PLAN = {
    "ticket_id": "ISR-110722", "perfil": "perfil-demo",
    "generado_por": "task-planner-v3",
    "fases": [{
        "id": "fase_1", "titulo": "Agregar campo", "pasos": ["uno"],
        "anclajes": [{"ref": "frm.aspx.vb:412", "confianza": "por_confirmar"}],
        "criterio_exito": "se guarda y se relee",
        "checks_deterministas": ["audit_comments"],
        "prueba_manual": {"requerida": True, "url": "frm.aspx", "datos": "review 4471"},
        "herramientas_permitidas": ["read", "edit"], "max_reintentos": 3, "depende_de": []}]}


def correr(*args: str, sesion: str | None = None) -> subprocess.CompletedProcess:
    """`sesion` simula la sesión de Claude Code que lanza el comando; None, ninguna."""
    entorno = {k: v for k, v in os.environ.items() if k != harness.VARIABLE_SESION}
    if sesion is not None:
        entorno[harness.VARIABLE_SESION] = sesion
    return subprocess.run([sys.executable, str(CLI), *args], env=entorno,
                          capture_output=True, text=True, encoding="utf-8")


class TestAperturaDeTicketYFase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / ".claude").mkdir()
        (self.root / ".claude" / "rules.json").write_text(
            json.dumps({"perfil": "perfil-demo",
                        "audit_comments": {"requerido": True, "severidad": "error"}}),
            encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def abrir_ticket(self):
        return correr("open-ticket", "--project", str(self.root),
                      "--ticket-id", "ISR-110722", "--nroticket", "110722",
                      "--desarrollador", "OMAR RODRIGUEZ", "--fecha", "28-07-2026",
                      "--perfil", "perfil-demo")

    def abrir_sin_id(self, nro: str = "42"):
        return correr("open-ticket", "--project", str(self.root), "--nroticket", nro,
                      "--desarrollador", "OMAR RODRIGUEZ", "--fecha", "28-07-2026",
                      "--perfil", "perfil-demo")

    def con_prefijo(self, prefijo) -> None:
        harness.write_json(self.root / ".claude" / "rules.json",
                           {"perfil": "perfil-demo", "prefijo_ticket": prefijo})

    def test_sin_id_lo_arma_con_el_prefijo_del_perfil(self):
        self.con_prefijo("LON")
        resultado = self.abrir_sin_id()
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertIn("Ticket LON-42 abierto", resultado.stdout)
        ctx = harness.read_json(harness.ticket_dir(self.root, "LON-42") / "ticket_context.json")
        self.assertEqual((ctx["ticket_id"], ctx["nroticket"]), ("LON-42", "42"))
        self.assertEqual(harness.read_current(self.root)["ticket_id"], "LON-42")

    def test_un_perfil_sin_prefijo_conserva_el_de_siempre(self):
        # Los perfiles ya desplegados no lo declaran y sus tickets son ISR-<número>.
        resultado = self.abrir_sin_id()
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertEqual(harness.read_current(self.root)["ticket_id"], "ISR-42")

    def test_un_prefijo_vacio_deja_el_numero_solo(self):
        self.con_prefijo("")
        resultado = self.abrir_sin_id()
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertEqual(harness.read_current(self.root)["ticket_id"], "42")

    def test_el_id_dado_a_mano_manda_sobre_el_prefijo(self):
        self.con_prefijo("LON")
        self.assertEqual(self.abrir_ticket().returncode, 0)
        self.assertEqual(harness.read_current(self.root)["ticket_id"], "ISR-110722")

    def test_un_prefijo_que_no_sirve_de_id_se_rechaza_diciendo_de_donde_sale(self):
        for malo in ("mi proyecto", "a/b", "ñu", 7):
            with self.subTest(prefijo=malo):
                self.con_prefijo(malo)
                resultado = self.abrir_sin_id()
                self.assertEqual(resultado.returncode, 1)
                self.assertIn("prefijo_ticket", resultado.stderr)
                self.assertIsNone(harness.read_current(self.root))

    def test_open_ticket_crea_contexto_y_puntero(self):
        resultado = self.abrir_ticket()
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        ctx = harness.read_json(
            harness.ticket_dir(self.root, "ISR-110722") / "ticket_context.json")
        self.assertEqual(ctx["nroticket"], "110722")
        self.assertEqual(harness.read_current(self.root)["ticket_id"], "ISR-110722")

    def test_open_ticket_rechaza_un_id_que_no_sirve_para_referencias(self):
        # Backlog: un id con punto, espacio o acento se aceptaba y fallaba después al
        # referenciar sus hallazgos (TICKET/fase_N/hN) y en el reporte.
        for ticket in ("ISR.110722", "ISR 1", "ISR-ñ1", "_ISR", "../x"):
            with self.subTest(ticket=ticket):
                resultado = correr("open-ticket", "--project", str(self.root),
                                   "--ticket-id", ticket, "--nroticket", "1",
                                   "--desarrollador", "OMAR RODRIGUEZ", "--fecha",
                                   "28-07-2026", "--perfil", "perfil-demo")
                self.assertEqual(resultado.returncode, 1)
                self.assertIn("letras, dígitos, '-' o '_'", resultado.stderr)
                self.assertFalse(harness.ticket_dir(self.root, ticket).exists())

    def test_open_ticket_rechaza_una_fecha_en_formato_iso(self):
        resultado = correr("open-ticket", "--project", str(self.root),
                           "--ticket-id", "ISR-1", "--nroticket", "1",
                           "--desarrollador", "OMAR RODRIGUEZ", "--fecha", "2026-07-28",
                           "--perfil", "perfil-demo")
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("DD-MM-YYYY", resultado.stderr)

    def test_open_fase_exige_un_plan_valido(self):
        self.abrir_ticket()
        correr("aprobar-plan", "--sin-auditar", "prueba", "--project", str(self.root))
        resultado = correr("open-fase", "--project", str(self.root), "--fase", "fase_1")
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("plan.json", resultado.stderr)

    def test_open_fase_crea_el_estado_y_actualiza_el_puntero(self):
        self.abrir_ticket()
        harness.write_json(
            harness.ticket_dir(self.root, "ISR-110722") / "plan.json", PLAN)
        correr("aprobar-plan", "--sin-auditar", "prueba", "--project", str(self.root))
        resultado = correr("open-fase", "--project", str(self.root), "--fase", "fase_1")
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        estado = harness.read_json(
            harness.fase_dir(self.root, "ISR-110722", "fase_1") / "fase_state.json")
        self.assertEqual(estado["intento_actual"], 1)
        self.assertEqual(harness.read_current(self.root)["fase_id"], "fase_1")
        progreso = harness.read_json(
            harness.ticket_dir(self.root, "ISR-110722") / "ticket_state.json")
        self.assertEqual(progreso["fase_actual"], "fase_1")
        self.assertEqual(progreso["fases_aprobadas"], [])

    def abrir_fase(self, sesion: str | None) -> None:
        self.abrir_ticket()
        harness.write_json(
            harness.ticket_dir(self.root, "ISR-110722") / "plan.json", PLAN)
        correr("aprobar-plan", "--sin-auditar", "prueba", "--project", str(self.root))
        resultado = correr("open-fase", "--project", str(self.root), "--fase", "fase_1",
                           sesion=sesion)
        self.assertEqual(resultado.returncode, 0, resultado.stderr)

    def test_open_fase_anota_la_sesion_que_conduce_la_fase(self):
        self.abrir_fase("sesion-a")
        self.assertEqual(harness.read_current(self.root)["sesion"], "sesion-a")

    def test_fuera_de_claude_code_no_se_anota_ninguna_sesion(self):
        self.abrir_fase(None)
        self.assertNotIn("sesion", harness.read_current(self.root))

    def test_retomar_la_fase_en_otra_sesion_le_pasa_la_conduccion(self):
        self.abrir_fase("sesion-a")
        correr("aprobar-plan", "--sin-auditar", "prueba", "--project", str(self.root))
        correr("open-fase", "--project", str(self.root), "--fase", "fase_1",
               sesion="sesion-b")
        self.assertEqual(harness.read_current(self.root)["sesion"], "sesion-b")

    def test_run_checks_desde_otra_sesion_tambien_se_la_pasa(self):
        self.abrir_fase("sesion-a")
        correr("run-checks", "--project", str(self.root), sesion="sesion-b")
        actual = harness.read_current(self.root)
        self.assertEqual((actual["fase_id"], actual["sesion"]), ("fase_1", "sesion-b"))

    def test_open_fase_rechaza_una_fase_inexistente_en_el_plan(self):
        self.abrir_ticket()
        harness.write_json(
            harness.ticket_dir(self.root, "ISR-110722") / "plan.json", PLAN)
        correr("aprobar-plan", "--sin-auditar", "prueba", "--project", str(self.root))
        resultado = correr("open-fase", "--project", str(self.root), "--fase", "fase_7")
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("fase_7", resultado.stderr)

    def test_open_fase_bloquea_si_una_dependencia_no_esta_aprobada(self):
        self.abrir_ticket()
        plan = json.loads(json.dumps(PLAN))
        plan["fases"].append({
            "id": "fase_2", "titulo": "Depende de la 1", "pasos": ["uno"], "anclajes": [],
            "criterio_exito": "x", "checks_deterministas": ["audit_comments"],
            "prueba_manual": {"requerida": False},
            "herramientas_permitidas": ["read"], "max_reintentos": 3,
            "depende_de": ["fase_1"]})
        harness.write_json(harness.ticket_dir(self.root, "ISR-110722") / "plan.json", plan)
        correr("aprobar-plan", "--sin-auditar", "prueba", "--project", str(self.root))
        resultado = correr("open-fase", "--project", str(self.root), "--fase", "fase_2")
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("fase_1", resultado.stderr)

    def _plan_con_agente(self, agente: str) -> dict:
        plan = json.loads(json.dumps(PLAN))
        plan["fases"][0]["agente_ejecutor"] = agente
        return plan

    def test_open_fase_informa_el_agente_ejecutor_de_la_fase(self):
        self.abrir_ticket()
        (self.root / ".claude" / "agents").mkdir()
        (self.root / ".claude" / "agents" / "agent-crud.md").write_text(
            "---\nname: agent-crud\n---\n", encoding="utf-8")
        harness.write_json(harness.ticket_dir(self.root, "ISR-110722") / "plan.json",
                           self._plan_con_agente("agent-crud"))
        correr("aprobar-plan", "--sin-auditar", "prueba", "--project", str(self.root))
        resultado = correr("open-fase", "--project", str(self.root), "--fase", "fase_1")
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertIn("agent-crud", resultado.stdout)

    def test_open_fase_rechaza_un_agente_ejecutor_que_no_existe(self):
        self.abrir_ticket()
        harness.write_json(harness.ticket_dir(self.root, "ISR-110722") / "plan.json",
                           self._plan_con_agente("agent-fantasma"))
        correr("aprobar-plan", "--sin-auditar", "prueba", "--project", str(self.root))
        resultado = correr("open-fase", "--project", str(self.root), "--fase", "fase_1")
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("agent-fantasma", resultado.stderr)

    def test_validate_rechaza_un_agente_ejecutor_que_no_existe(self):
        ruta = self.root / "plan_agente.json"
        ruta.write_text(json.dumps(self._plan_con_agente("agent-fantasma")), encoding="utf-8")
        resultado = correr("validate", "--project", str(self.root),
                           "--contrato", "plan", "--archivo", str(ruta))
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("agent-fantasma", resultado.stderr)

    def test_validate_reporta_los_errores_del_contrato(self):
        malo = self.root / "plan_malo.json"
        malo.write_text(json.dumps({"ticket_id": "ISR-1", "perfil": "x", "fases": []}),
                        encoding="utf-8")
        resultado = correr("validate", "--project", str(self.root),
                           "--contrato", "plan", "--archivo", str(malo))
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("fases", resultado.stderr)


if __name__ == "__main__":
    unittest.main()
