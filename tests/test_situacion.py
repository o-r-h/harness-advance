"""Dónde quedó el trabajo y qué sigue, leído solo del disco.

Una sesión nueva (o una que viene de compactar) no recuerda nada: lo que necesita
para retomar está en `.harness/`, y `estado` se lo dice sin que nadie se lo cuente.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
CLI = RAIZ / "harness" / "hooks" / "cli.py"
sys.path.insert(0, str(RAIZ / "harness" / "hooks"))
from lib import (auditoria_plan, hallazgos, harness, plan_aprobado,  # noqa: E402
                 situacion, state)

REGLAS = {"perfil": "p", "audit_comments": {"requerido": True, "severidad": "error"}}
TICKET = "ISR-110722"
HOY = "11-12-2026"


def _fase(id_: str, titulo: str, depende_de: list[str]) -> dict:
    return {"id": id_, "titulo": titulo, "pasos": ["p"], "anclajes": [],
            "criterio_exito": "c", "checks_deterministas": ["audit_comments"],
            "prueba_manual": {"requerida": True},
            "herramientas_permitidas": ["edit"], "max_reintentos": 3,
            "depende_de": depende_de}


PLAN = {"ticket_id": TICKET, "perfil": "p",
        "fases": [_fase("fase_1", "Endpoint de alta", []),
                  _fase("fase_2", "Pantalla de alta", ["fase_1"])]}


def foto(raiz: Path) -> dict[str, bytes]:
    return {p.relative_to(raiz).as_posix(): p.read_bytes()
            for p in sorted(raiz.rglob("*")) if p.is_file()}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / ".claude").mkdir()
        harness.write_json(self.root / ".claude" / "rules.json", REGLAS)
        self.carpeta = harness.ticket_dir(self.root, TICKET)

    def abrir_ticket(self) -> None:
        harness.write_json(self.carpeta / "ticket_context.json",
                           {"ticket_id": TICKET, "nroticket": "110722",
                            "desarrollador": "OMAR RODRIGUEZ", "fecha": "28-07-2026",
                            "perfil": "p"})
        harness.write_json(harness.current_pointer_path(self.root),
                           {"ticket_id": TICKET, "fase_id": None})

    def con_plan(self, aprobado: bool = True) -> None:
        self.abrir_ticket()
        harness.write_json(self.carpeta / "plan.json", PLAN)
        if aprobado:
            plan_aprobado.aprobar(self.carpeta, PLAN, HOY)

    def con_fase(self, estado: str | None = None, fase_id: str = "fase_1",
                 sesion: str | None = None) -> None:
        if not (self.carpeta / "plan.json").is_file():
            self.con_plan()
        fase = next(f for f in PLAN["fases"] if f["id"] == fase_id)
        state.abrir_fase(self.root, TICKET, fase)
        actual = {"ticket_id": TICKET, "fase_id": fase_id}
        if sesion:
            actual["sesion"] = sesion
        harness.write_json(harness.current_pointer_path(self.root), actual)
        if estado == "aprobada":
            state.aprobar_fase(self.root, TICKET, fase_id)
        elif estado:
            state.set_estado(self.root, TICKET, fase_id, estado)

    def con_hallazgos(self, fase_id: str = "fase_1") -> None:
        hallazgos.guardar(self.root, {"ticket_id": TICKET, "fase_id": fase_id,
                                      "hallazgos": []})

    def ver(self, sesion: str | None = None) -> dict:
        return situacion.datos(self.root, sesion)


class TestAntesDeLasFases(Base):
    def test_sin_ticket_activo_le_toca_al_humano_abrir_uno(self):
        d = self.ver()
        self.assertIsNone(d["ticket_id"])
        self.assertEqual(d["turno"], "humano")
        self.assertIn("/ticket-abrir", d["siguiente"])

    def test_ticket_sin_plan_sigue_el_planner(self):
        self.abrir_ticket()
        d = self.ver()
        self.assertEqual((d["ticket_id"], d["plan"], d["turno"]),
                         (TICKET, "sin_plan", "agente"))
        self.assertIn("task-planner", d["siguiente"])

    def test_un_plan_ilegible_no_tumba_el_estado(self):
        self.abrir_ticket()
        (self.carpeta / "plan.json").write_text("{ roto", encoding="utf-8")
        d = self.ver()
        self.assertEqual(d["plan"], "ilegible")
        self.assertIn("plan.json", d["siguiente"])

    def test_plan_sin_auditar_sigue_el_auditor(self):
        self.con_plan(aprobado=False)
        d = self.ver()
        self.assertEqual((d["plan"], d["turno"]), ("sin_auditar", "agente"))
        self.assertIn("auditor", d["siguiente"])

    def test_plan_objetado_con_rondas_de_sobra_se_corrige(self):
        self.con_plan(aprobado=False)
        auditoria_plan.registrar(self.carpeta, PLAN,
                                 {"aprobado": False, "objeciones": []}, HOY)
        d = self.ver()
        self.assertEqual((d["plan"], d["turno"]), ("con_objeciones", "agente"))
        self.assertIn("corrige el plan", d["siguiente"])

    def test_plan_objetado_en_la_ultima_ronda_va_al_humano(self):
        self.con_plan(aprobado=False)
        for _ in range(auditoria_plan.MAX_RONDAS):
            auditoria_plan.registrar(self.carpeta, PLAN,
                                     {"aprobado": False, "objeciones": []}, HOY)
        d = self.ver()
        self.assertEqual((d["plan"], d["turno"]), ("con_objeciones", "humano"))
        self.assertIn("/plan-ok", d["siguiente"])

    def test_con_una_sola_ronda_en_los_ajustes_el_plan_objetado_va_al_humano(self):
        harness.write_json(self.root / ".claude" / "ajustes.json",
                           {"limites": {"rondas_auditoria": 1}})
        self.con_plan(aprobado=False)
        auditoria_plan.registrar(self.carpeta, PLAN, {"aprobado": False, "objeciones": []}, HOY)
        d = self.ver()
        self.assertEqual((d["plan"], d["turno"]), ("con_objeciones", "humano"))

    def test_plan_auditado_espera_la_aprobacion_del_humano(self):
        self.con_plan(aprobado=False)
        auditoria_plan.registrar(self.carpeta, PLAN,
                                 {"aprobado": True, "objeciones": []}, HOY)
        d = self.ver()
        self.assertEqual((d["plan"], d["turno"]), ("auditado", "humano"))
        self.assertIn("/plan-ok", d["siguiente"])
        self.assertIn("resumen-plan", d["siguiente"])

    def test_plan_que_cambio_tras_aprobarse_vuelve_al_humano(self):
        self.con_plan()
        cambiado = json.loads(json.dumps(PLAN))
        cambiado["fases"][0]["criterio_exito"] = "más fácil"
        harness.write_json(self.carpeta / "plan.json", cambiado)
        d = self.ver()
        self.assertEqual((d["plan"], d["turno"]), ("cambiado", "humano"))
        self.assertIn("/plan-ok", d["siguiente"])

    def test_plan_aprobado_sin_fases_abiertas_propone_la_primera(self):
        self.con_plan()
        d = self.ver()
        self.assertEqual((d["plan"], d["fase_id"], d["turno"]),
                         ("aprobado", "fase_1", "humano"))
        self.assertIn("/fase fase_1", d["siguiente"])
        self.assertEqual([f["estado"] for f in d["fases"]], ["sin_abrir", "sin_abrir"])


class TestDentroDeUnaFase(Base):
    def test_en_ejecucion_le_toca_al_agente_entregar(self):
        self.con_fase()
        d = self.ver()
        self.assertEqual((d["fase_id"], d["turno"]), ("fase_1", "agente"))
        self.assertIn("run-checks", d["siguiente"])
        self.assertIn("paso 2", d["siguiente"])
        self.assertEqual(d["fases"][0], {"id": "fase_1", "titulo": "Endpoint de alta",
                                         "estado": "en_ejecucion", "intento": 1, "max": 3})

    def test_en_correccion_trae_el_ultimo_fallo(self):
        self.con_fase()
        state.registrar_fallo(self.root, TICKET, "fase_1", "check",
                              "audit_comments: falta el comentario en Alta.cs")
        d = self.ver()
        self.assertEqual(d["fases"][0]["estado"], "en_correccion")
        self.assertEqual(d["fases"][0]["intento"], 2)
        self.assertIn("historial_fallos", d["siguiente"])
        self.assertTrue(any("falta el comentario en Alta.cs" in n and "check" in n
                            for n in d["notas"]), d["notas"])

    def test_los_ensayos_gastados_del_intento_se_dicen(self):
        self.con_fase()
        harness.write_json(harness.intento_dir(self.root, TICKET, "fase_1", 1)
                           / "ensayo.json", {"numero": 2, "checks": []})
        self.assertTrue(any("2/3" in n for n in self.ver()["notas"]))

    def test_los_ensayos_se_cuentan_contra_el_tope_de_los_ajustes(self):
        harness.write_json(self.root / ".claude" / "ajustes.json", {"limites": {"ensayos": 5}})
        self.con_fase()
        harness.write_json(harness.intento_dir(self.root, TICKET, "fase_1", 1)
                           / "ensayo.json", {"numero": 2, "checks": []})
        self.assertTrue(any("2/5" in n for n in self.ver()["notas"]))

    def test_en_verificacion_sigue_el_esceptico(self):
        self.con_fase("en_verificacion")
        d = self.ver()
        self.assertEqual(d["turno"], "agente")
        self.assertIn("escéptico", d["siguiente"])
        self.assertIn("paso 5", d["siguiente"])

    def test_esperando_humano_no_le_toca_al_agente(self):
        self.con_fase("esperando_humano")
        d = self.ver()
        self.assertEqual(d["turno"], "humano")
        self.assertIn("/fase-ok", d["siguiente"])
        self.assertIn("/fase-fallo", d["siguiente"])

    def test_escalada_la_decide_el_humano(self):
        self.con_fase()
        for n in range(3):
            state.registrar_fallo(self.root, TICKET, "fase_1", "esceptico", f"rechazo {n}")
        d = self.ver()
        self.assertEqual((d["fases"][0]["estado"], d["turno"]), ("escalado", "humano"))
        self.assertIn("/fase-reabrir", d["siguiente"])
        self.assertTrue(any("reflector" in n for n in d["notas"]), d["notas"])

    def test_escalada_con_el_reflector_hecho_no_lo_pide_de_nuevo(self):
        self.con_fase()
        for n in range(3):
            state.registrar_fallo(self.root, TICKET, "fase_1", "esceptico", f"rechazo {n}")
        self.con_hallazgos()
        self.assertFalse(any("reflector" in n for n in self.ver()["notas"]))

    def test_pausada_dice_por_que_y_como_se_retoma(self):
        self.con_fase()
        state.pausar_fase(self.root, TICKET, "fase_1", "cierre del día", HOY)
        d = self.ver()
        self.assertEqual(d["turno"], "humano")
        self.assertIn("/fase fase_1", d["siguiente"])
        self.assertTrue(any("cierre del día" in n for n in d["notas"]))

    def test_la_fase_de_otra_sesion_se_avisa(self):
        self.con_fase(sesion="sesion-A")
        self.assertTrue(any("otra sesión" in n for n in self.ver("sesion-B")["notas"]))
        self.assertFalse(any("otra sesión" in n for n in self.ver("sesion-A")["notas"]))
        self.assertFalse(any("otra sesión" in n for n in self.ver(None)["notas"]))

    def test_un_estado_de_fase_ilegible_no_tumba_el_estado(self):
        self.con_fase()
        (harness.fase_dir(self.root, TICKET, "fase_1") / "fase_state.json").write_text(
            "{ roto", encoding="utf-8")
        d = self.ver()
        self.assertEqual(d["fases"][0]["estado"], "ilegible")
        self.assertEqual(d["turno"], "humano")


class TestEntreFases(Base):
    def test_aprobada_sin_reflector_le_toca_al_agente_cerrarla(self):
        self.con_fase("aprobada")
        d = self.ver()
        self.assertEqual((d["fase_id"], d["turno"]), ("fase_1", "agente"))
        self.assertIn("reflector", d["siguiente"])
        self.assertIn("record-hallazgos", d["siguiente"])

    def test_cerrada_del_todo_propone_la_siguiente_en_una_sesion_nueva(self):
        self.con_fase("aprobada")
        self.con_hallazgos()
        d = self.ver()
        self.assertEqual((d["fase_id"], d["turno"]), ("fase_2", "humano"))
        self.assertIn("/fase fase_2", d["siguiente"])
        self.assertIn("sesión nueva", d["siguiente"])

    def test_con_todas_aprobadas_el_ticket_esta_completo(self):
        self.con_fase("aprobada")
        self.con_hallazgos()
        self.con_fase("aprobada", fase_id="fase_2")
        self.con_hallazgos("fase_2")
        d = self.ver()
        self.assertIsNone(d["fase_id"])
        self.assertEqual(d["turno"], "humano")
        self.assertIn("completo", d["siguiente"])

    def test_los_hallazgos_sin_resolver_se_cuentan(self):
        self.con_fase("aprobada")
        hallazgos.guardar(self.root, {"ticket_id": TICKET, "fase_id": "fase_1", "hallazgos": [
            {"id": "h1", "origen": "reflector", "estado": "propuesto", "senal": "s",
             "leccion": "l", "evidencia": "e", "confianza": "alta",
             "dimension": "proceso", "componente": "skill"}]})
        self.assertEqual(self.ver()["hallazgos_pendientes"], 1)


class TestRender(Base):
    def test_dice_ticket_fases_turno_y_siguiente_paso(self):
        self.con_fase()
        state.registrar_fallo(self.root, TICKET, "fase_1", "check", "audit_comments: x")
        texto = situacion.render(self.ver())
        for esperado in (TICKET, "Plan: aprobado", "fase_1", "Endpoint de alta",
                         "en_correccion, intento 2/3", "fase_2", "sin abrir",
                         "Le toca a: el agente", "Siguiente paso:"):
            with self.subTest(esperado=esperado):
                self.assertIn(esperado, texto)

    def test_marca_la_fase_en_la_que_esta(self):
        self.con_fase()
        lineas = situacion.render(self.ver()).splitlines()
        marcadas = [linea for linea in lineas if linea.startswith("> ")]
        self.assertEqual(len(marcadas), 1)
        self.assertIn("fase_1", marcadas[0])

    def test_sin_ticket_es_una_sola_idea(self):
        texto = situacion.render(self.ver())
        self.assertIn("No hay ticket activo", texto)
        self.assertIn("/ticket-abrir", texto)

    def test_cabe_en_lo_que_un_hook_puede_meter_al_contexto(self):
        self.con_fase()
        largo = "x" * 5000
        state.registrar_fallo(self.root, TICKET, "fase_1", "check", largo)
        self.assertLess(len(situacion.render(self.ver())), 3000)

    def test_mirar_no_escribe_nada(self):
        self.con_fase("esperando_humano")
        antes = foto(self.root)
        situacion.render(self.ver("otra"))
        self.assertEqual(foto(self.root), antes)


def correr(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args],
                          capture_output=True, text=True, encoding="utf-8")


class TestSubcomandoEstado(Base):
    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return correr(*args, "--project", str(self.root))

    def test_imprime_donde_esta_y_que_sigue(self):
        self.con_fase("en_verificacion")
        resultado = self.cli("estado")
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertIn("en_verificacion, intento 1/3", resultado.stdout)
        self.assertIn("Siguiente paso:", resultado.stdout)

    def test_sin_ticket_no_es_un_error(self):
        resultado = self.cli("estado")
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertIn("No hay ticket activo", resultado.stdout)

    def test_en_json_trae_los_mismos_datos(self):
        self.con_fase()
        datos = json.loads(self.cli("estado", "--json").stdout)
        self.assertEqual((datos["ticket_id"], datos["fase_id"], datos["turno"]),
                         (TICKET, "fase_1", "agente"))

    def test_no_escribe_nada(self):
        self.con_fase()
        antes = foto(self.root)
        self.cli("estado")
        self.assertEqual(foto(self.root), antes)


class TestAlCerrarLaFaseElCliDiceQueSigue(Base):
    """Cerrada la fase, el contexto de la sesión ya no hace falta: lo dice el CLI."""

    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return correr(*args, "--project", str(self.root))

    def proponer(self, fase_id: str = "fase_1") -> subprocess.CompletedProcess:
        ruta = self.root / "propuesta.json"
        ruta.write_text(json.dumps({"fase_id": fase_id, "hallazgos": []}), encoding="utf-8")
        return self.cli("record-hallazgos", "--archivo", str(ruta))

    def test_tras_el_reflector_propone_la_fase_siguiente_en_una_sesion_nueva(self):
        self.con_fase("aprobada")
        resultado = self.proponer()
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertIn("/fase fase_2", resultado.stdout)
        self.assertIn("sesión nueva", resultado.stdout)

    def test_en_la_ultima_fase_dice_que_el_ticket_esta_completo(self):
        self.con_fase("aprobada")
        self.con_hallazgos()
        self.con_fase("aprobada", fase_id="fase_2")
        resultado = self.proponer("fase_2")
        self.assertIn("completo", resultado.stdout)
        self.assertNotIn("sesión nueva", resultado.stdout)

    def test_una_fase_escalada_no_propone_seguir(self):
        self.con_fase()
        for n in range(3):
            state.registrar_fallo(self.root, TICKET, "fase_1", "esceptico", f"rechazo {n}")
        resultado = self.proponer()
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertNotIn("sesión nueva", resultado.stdout)
        self.assertIn("/fase-reabrir", resultado.stdout)


if __name__ == "__main__":
    unittest.main()
