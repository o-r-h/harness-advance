"""El plan lo aprueba el humano y desde ahí queda congelado.

Quien escribe el plan decide qué checks corre cada fase, si lleva prueba manual y
cuántos reintentos tiene. Por eso ninguna fase se abre sin que el humano lo apruebe,
y un plan que cambia después deja de valer hasta que lo apruebe de nuevo.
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
from lib import harness, state  # noqa: E402

REGLAS = {"perfil": "p", "audit_comments": {"requerido": False, "severidad": "warning"},
          "prohibido": [{"id": "sin_dos", "archivos": [".txt"], "severidad": "error",
                         "patron": "^prohibido$", "mensaje": "no se escribe eso"}],
          "checks_obligatorios": ["sin_dos"]}


def _fase(fase_id: str, **cambios) -> dict:
    fase = {"id": fase_id, "titulo": f"título de {fase_id}", "pasos": ["p"], "anclajes": [],
            "criterio_exito": "c", "checks_deterministas": [],
            "prueba_manual": {"requerida": True}, "herramientas_permitidas": ["edit"],
            "max_reintentos": 3, "depende_de": []}
    fase.update(cambios)
    return fase


def _plan(*fases: dict) -> dict:
    return {"ticket_id": "ISR-110722", "perfil": "p", "fases": list(fases) or [_fase("fase_1")]}


def correr(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args],
                          capture_output=True, text=True, encoding="utf-8")


def git(raiz: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.email=t@t.t", "-c", "user.name=t", *args],
                   cwd=raiz, check=True, capture_output=True, text=True)


VEREDICTO = {"fase_id": "fase_1", "intento": 1, "aprobado": False,
             "juicio_esceptico": {"aprobado": True, "razones_rechazo": [],
                                  "claims_sin_evidencia": [], "anclajes_sin_resolver": []},
             "prueba_manual": {"requerida": True, "ejecutada": False,
                               "resultado": "pendiente"}}


class ConTicket(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / ".claude").mkdir()
        harness.write_json(self.root / ".claude" / "rules.json", REGLAS)
        (self.root / ".gitignore").write_text(".harness/\n", encoding="utf-8")
        (self.root / "codigo.txt").write_text("uno\n", encoding="utf-8")
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")
        self.carpeta = harness.ticket_dir(self.root, "ISR-110722")
        self.escribir_plan(_plan())
        self.cli("open-ticket", "--ticket-id", "ISR-110722", "--nroticket", "110722",
                 "--desarrollador", "OMAR RODRIGUEZ", "--fecha", "28-07-2026", "--perfil", "p")

    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return correr(args[0], "--project", str(self.root), *args[1:])

    def aprobar(self) -> subprocess.CompletedProcess:
        """El humano aprueba sin esperar al auditor: aquí se prueba otra cosa."""
        return self.cli("aprobar-plan", "--sin-auditar", "prueba")

    def escribir_plan(self, plan: dict) -> None:
        harness.write_json(self.carpeta / "plan.json", plan)

    def aprobaciones(self) -> list:
        archivo = self.carpeta / "plan_aprobado.json"
        return harness.read_json(archivo)["aprobaciones"] if archivo.is_file() else []

    def estado(self) -> dict | None:
        return state.leer_fase(self.root, "ISR-110722", "fase_1")


class TestAprobarPlan(ConTicket):
    def test_ninguna_fase_se_abre_con_el_plan_sin_aprobar(self):
        resultado = self.cli("open-fase", "--fase", "fase_1")
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("no está aprobado", resultado.stderr)
        self.assertIn("/plan-ok", resultado.stderr)
        self.assertIsNone(self.estado())

    def test_con_el_plan_aprobado_la_fase_se_abre(self):
        aprobado = self.aprobar()
        self.assertEqual(aprobado.returncode, 0, aprobado.stderr)
        resultado = self.cli("open-fase", "--fase", "fase_1")
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertEqual(self.estado()["estado"], "en_ejecucion")

    def test_la_aprobacion_guarda_la_huella_del_plan_y_la_fecha(self):
        self.aprobar()
        aprobaciones = self.aprobaciones()
        self.assertEqual(len(aprobaciones), 1)
        self.assertRegex(aprobaciones[0]["sha256"], r"^[0-9a-f]{64}$")
        self.assertRegex(aprobaciones[0]["fecha"], r"^\d{2}-\d{2}-\d{4}$")

    def test_un_plan_invalido_no_se_aprueba(self):
        self.escribir_plan({"ticket_id": "ISR-110722", "perfil": "p", "fases": []})
        resultado = self.aprobar()
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("plan.json inválido", resultado.stderr)
        self.assertEqual(self.aprobaciones(), [])

    def test_un_plan_invalido_se_rechaza_como_invalido_y_no_como_sin_aprobar(self):
        self.escribir_plan({"ticket_id": "ISR-110722", "perfil": "p", "fases": []})
        resultado = self.cli("open-fase", "--fase", "fase_1")
        self.assertIn("plan.json inválido", resultado.stderr)

    def test_sin_ticket_activo_no_hay_plan_que_aprobar(self):
        with tempfile.TemporaryDirectory() as vacio:
            (Path(vacio) / ".claude").mkdir()
            harness.write_json(Path(vacio) / ".claude" / "rules.json", REGLAS)
            resultado = correr("aprobar-plan", "--project", vacio)
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("no hay ticket activo", resultado.stderr)

    def test_aprobar_dos_veces_el_mismo_plan_no_repite_la_aprobacion(self):
        self.aprobar()
        segunda = self.aprobar()
        self.assertEqual(segunda.returncode, 0, segunda.stderr)
        self.assertIn("ya estaba aprobado", segunda.stdout)
        self.assertEqual(len(self.aprobaciones()), 1)


class TestPlanCongelado(ConTicket):
    def cambiar_plan(self, **cambios) -> None:
        self.escribir_plan(_plan(_fase("fase_1", **cambios)))

    def test_un_plan_que_cambio_tras_aprobarse_no_abre_fases(self):
        self.aprobar()
        self.cambiar_plan(criterio_exito="uno más fácil")
        resultado = self.cli("open-fase", "--fase", "fase_1")
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("cambió después de que el humano lo aprobó", resultado.stderr)
        self.assertIsNone(self.estado())

    def test_reescribir_el_json_sin_cambiar_su_contenido_no_es_un_cambio(self):
        self.aprobar()
        plan = harness.read_json(self.carpeta / "plan.json")
        desordenado = {clave: plan[clave] for clave in reversed(list(plan))}
        (self.carpeta / "plan.json").write_text(
            json.dumps(desordenado, ensure_ascii=False, indent=8) + "\n\n", encoding="utf-8")
        resultado = self.cli("open-fase", "--fase", "fase_1")
        self.assertEqual(resultado.returncode, 0, resultado.stderr)

    def test_aprobarlo_de_nuevo_deja_seguir_y_conserva_la_historia(self):
        self.aprobar()
        self.cambiar_plan(criterio_exito="otro criterio")
        self.assertEqual(self.aprobar().returncode, 0)
        self.assertEqual(self.cli("open-fase", "--fase", "fase_1").returncode, 0)
        sellos = [a["sha256"] for a in self.aprobaciones()]
        self.assertEqual(len(sellos), 2)
        self.assertNotEqual(sellos[0], sellos[1])

    def test_devolver_el_plan_a_como_estaba_tambien_deja_seguir(self):
        self.aprobar()
        self.cambiar_plan(criterio_exito="otro criterio")
        self.escribir_plan(_plan())
        self.assertEqual(self.cli("open-fase", "--fase", "fase_1").returncode, 0)

    def abrir_y_cambiar_codigo(self) -> None:
        self.aprobar()
        self.cli("open-fase", "--fase", "fase_1")
        (self.root / "codigo.txt").write_text("uno\ndos\n", encoding="utf-8")

    def test_run_checks_rechaza_un_plan_cambiado_sin_gastar_intento(self):
        self.abrir_y_cambiar_codigo()
        self.cambiar_plan(max_reintentos=9)
        resultado = self.cli("run-checks")
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("cambió después de que el humano lo aprobó", resultado.stderr)
        estado = self.estado()
        self.assertEqual((estado["estado"], estado["intento_actual"],
                          estado["historial_fallos"]), ("en_ejecucion", 1, []))
        self.assertFalse((harness.intento_dir(self.root, "ISR-110722", "fase_1", 1)
                          / "checks.json").exists())

    def veredicto(self) -> subprocess.CompletedProcess:
        ruta = self.root / ".harness" / "veredicto_entrada.json"
        ruta.write_text(json.dumps(VEREDICTO), encoding="utf-8")
        return self.cli("record-veredicto", "--archivo", str(ruta))

    def test_quitar_la_prueba_manual_tras_aprobar_no_cierra_la_fase_sin_humano(self):
        # El caso que importa: el plan aprobado pedía prueba manual.
        self.abrir_y_cambiar_codigo()
        self.assertEqual(self.cli("run-checks").returncode, 0)
        self.cambiar_plan(prueba_manual={"requerida": False})
        resultado = self.veredicto()
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("cambió después de que el humano lo aprobó", resultado.stderr)
        self.assertEqual(self.estado()["estado"], "en_verificacion")

    def test_la_prueba_manual_ok_se_rechaza_con_el_plan_cambiado_y_el_fallo_entra(self):
        self.abrir_y_cambiar_codigo()
        self.cli("run-checks")
        self.assertEqual(self.veredicto().returncode, 0)
        self.cambiar_plan(criterio_exito="uno más fácil")
        ok = self.cli("record-manual", "--resultado", "ok")
        self.assertEqual(ok.returncode, 1)
        self.assertIn("cambió después de que el humano lo aprobó", ok.stderr)
        self.assertEqual(self.estado()["estado"], "esperando_humano")
        fallo = self.cli("record-manual", "--resultado", "fallo", "--paso", "1",
                         "--observacion", "no guardó")
        self.assertEqual(fallo.returncode, 0, fallo.stderr)
        self.assertEqual(self.estado()["estado"], "en_correccion")


class TestResumenDelPlan(ConTicket):
    """Lo que el humano aprueba: qué decidió el plan en cada fase, sin abrir el JSON."""

    def setUp(self):
        super().setUp()
        self.escribir_plan(_plan(
            _fase("fase_1", checks_deterministas=["sin_dos"]),
            _fase("fase_2", prueba_manual={"requerida": False}, max_reintentos=7,
                  depende_de=["fase_1"])))

    def test_dice_por_fase_los_checks_la_prueba_manual_y_los_reintentos(self):
        salida = self.cli("resumen-plan").stdout
        linea_1 = next(l for l in salida.splitlines() if l.strip().startswith("fase_1"))
        linea_2 = next(l for l in salida.splitlines() if l.strip().startswith("fase_2"))
        self.assertIn("título de fase_1", linea_1)
        self.assertIn("sin_dos", linea_1)
        self.assertIn("prueba manual: sí", linea_1)
        self.assertIn("reintentos: 3", linea_1)
        self.assertIn("prueba manual: NO", linea_2)
        self.assertIn("reintentos: 7", linea_2)

    def test_avisa_de_las_fases_que_se_cierran_sin_humano(self):
        salida = self.cli("resumen-plan").stdout
        self.assertIn("fase_2 se cierra sin prueba manual", salida)
        self.assertNotIn("fase_1 se cierra sin prueba manual", salida)

    def test_avisa_de_una_fase_que_no_corre_ningun_check(self):
        harness.write_json(self.root / ".claude" / "rules.json",
                           dict(REGLAS, checks_obligatorios=[]))
        self.escribir_plan(_plan(_fase("fase_1")))
        self.assertIn("fase_1 no corre ningún check", self.cli("resumen-plan").stdout)

    def test_los_checks_obligatorios_cuentan_aunque_el_plan_no_los_pida(self):
        self.escribir_plan(_plan(_fase("fase_1")))
        salida = self.cli("resumen-plan").stdout
        self.assertIn("sin_dos", salida)
        self.assertNotIn("no corre ningún check", salida)

    def test_dice_si_el_plan_esta_sin_aprobar_aprobado_o_cambiado(self):
        self.assertIn("sin aprobar", self.cli("resumen-plan").stdout)
        self.aprobar()
        self.assertIn("Plan aprobado", self.cli("resumen-plan").stdout)
        self.escribir_plan(_plan())
        self.assertIn("cambió después", self.cli("resumen-plan").stdout)

    def test_no_escribe_nada(self):
        antes = sorted(p.name for p in self.carpeta.iterdir())
        resultado = self.cli("resumen-plan")
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertEqual(sorted(p.name for p in self.carpeta.iterdir()), antes)

    def test_aprobar_muestra_el_mismo_resumen(self):
        salida = self.aprobar().stdout
        self.assertIn("fase_2 se cierra sin prueba manual", salida)
        self.assertIn("aprobado", salida)


def _con_anclaje(ref: str, confianza: str = "verificado", fase_id: str = "fase_1") -> dict:
    return _fase(fase_id, anclajes=[{"ref": ref, "confianza": confianza}])


class TestAnclajesVerificados(ConTicket):
    """`verificado` quiere decir "lo leí en el código": que al menos exista se comprueba
    con un script, antes de que nadie apruebe el plan."""

    def test_un_anclaje_verificado_a_un_archivo_que_no_existe_no_se_aprueba(self):
        self.escribir_plan(_plan(_con_anclaje("src/no_existe.cs:10")))
        resultado = self.aprobar()
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("src/no_existe.cs:10", resultado.stderr)
        self.assertIn("no existe", resultado.stderr)
        self.assertEqual(self.aprobaciones(), [])

    def test_un_anclaje_verificado_a_una_linea_que_el_archivo_no_tiene_tampoco(self):
        self.escribir_plan(_plan(_con_anclaje("codigo.txt:99")))
        resultado = self.aprobar()
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("codigo.txt:99", resultado.stderr)
        self.assertIn("tiene 1 línea", resultado.stderr)

    def test_un_anclaje_que_existe_deja_aprobar(self):
        for ref in ("codigo.txt:1", "codigo.txt:1-1", "codigo.txt"):
            with self.subTest(ref=ref):
                self.escribir_plan(_plan(_con_anclaje(ref)))
                self.assertEqual(self.aprobar().returncode, 0)

    def test_un_rango_que_se_sale_del_archivo_no_existe(self):
        self.escribir_plan(_plan(_con_anclaje("codigo.txt:1-40")))
        self.assertEqual(self.aprobar().returncode, 1)

    def test_un_anclaje_por_confirmar_no_se_comprueba(self):
        self.escribir_plan(_plan(_con_anclaje("src/no_existe.cs:10", "por_confirmar")))
        self.assertEqual(self.aprobar().returncode, 0)

    def test_validate_lo_rechaza_antes_de_llegar_al_humano(self):
        self.escribir_plan(_plan(_con_anclaje("src/no_existe.cs:10")))
        resultado = self.cli("validate", "--contrato", "plan",
                             "--archivo", str(self.carpeta / "plan.json"))
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("src/no_existe.cs:10", resultado.stderr)
        self.assertIn("por_confirmar", resultado.stderr)

    def test_el_resumen_lo_avisa(self):
        self.escribir_plan(_plan(_con_anclaje("src/no_existe.cs:10")))
        self.assertIn("src/no_existe.cs:10", self.cli("resumen-plan").stdout)

    def test_los_anclajes_de_una_fase_ya_abierta_no_se_revisan(self):
        # La fase cambió el archivo: su anclaje ya no tiene por qué seguir en su sitio.
        fases = [_con_anclaje("codigo.txt:1"), _fase("fase_2", depende_de=["fase_1"])]
        self.escribir_plan(_plan(*fases))
        self.aprobar()
        self.assertEqual(self.cli("open-fase", "--fase", "fase_1").returncode, 0)
        (self.root / "codigo.txt").write_text("", encoding="utf-8")
        fases[1]["criterio_exito"] = "otro criterio"
        self.escribir_plan(_plan(*fases))
        resultado = self.aprobar()
        self.assertEqual(resultado.returncode, 0, resultado.stderr)


OBJECION = {"fase_id": "fase_1", "tipo": "criterio_no_verificable",
            "detalle": "El criterio no dice qué se tiene que observar",
            "evidencia": 'plan.json fase_1.criterio_exito: "c"'}


class TestAuditoriaDelPlan(ConTicket):
    """Antes del humano, un auditor sin el historial del planner revisa el plan. El
    ir y venir entre los dos tiene tope."""

    def auditar(self, aprobado: bool = True, objeciones: list | None = None,
                ticket_id: str = "ISR-110722") -> subprocess.CompletedProcess:
        ruta = self.carpeta / "auditoria_entrada.json"
        harness.write_json(ruta, {"ticket_id": ticket_id, "aprobado": aprobado,
                                  "objeciones": objeciones or []})
        return self.cli("record-auditoria", "--archivo", str(ruta))

    def objetar(self) -> subprocess.CompletedProcess:
        return self.auditar(False, [OBJECION])

    def rondas(self) -> list:
        archivo = self.carpeta / "auditoria_plan.json"
        return harness.read_json(archivo)["rondas"] if archivo.is_file() else []

    def cambiar_plan(self, criterio: str) -> None:
        self.escribir_plan(_plan(_fase("fase_1", criterio_exito=criterio)))

    def test_un_plan_que_nadie_audito_no_se_aprueba(self):
        resultado = self.cli("aprobar-plan")
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("no pasó por el auditor", resultado.stderr)
        self.assertIn("sin-auditar", resultado.stderr)
        self.assertEqual(self.aprobaciones(), [])

    def test_un_plan_auditado_sin_objeciones_se_aprueba(self):
        auditado = self.auditar()
        self.assertEqual(auditado.returncode, 0, auditado.stderr)
        self.assertIn("sin objeciones", auditado.stdout)
        aprobado = self.cli("aprobar-plan")
        self.assertEqual(aprobado.returncode, 0, aprobado.stderr)
        self.assertEqual(self.aprobaciones()[0]["auditoria"], "aprobada")

    def test_la_ronda_guarda_la_huella_del_plan_que_juzgo(self):
        self.objetar()
        self.cli("aprobar-plan")
        ronda = self.rondas()[0]
        self.assertEqual(ronda["plan_sha256"], self.aprobaciones()[0]["sha256"])
        self.assertEqual((ronda["ronda"], ronda["aprobado"], ronda["objeciones"]),
                         (1, False, [OBJECION]))

    def test_el_humano_puede_aprobar_sin_auditoria_y_queda_su_motivo(self):
        resultado = self.cli("aprobar-plan", "--sin-auditar", "el auditor no responde")
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        aprobacion = self.aprobaciones()[0]
        self.assertEqual(aprobacion["auditoria"], "sin_auditar")
        self.assertEqual(aprobacion["sin_auditar_motivo"], "el auditor no responde")

    def test_sin_auditar_con_el_motivo_en_blanco_no_aprueba(self):
        resultado = self.cli("aprobar-plan", "--sin-auditar", "   ")
        self.assertEqual(resultado.returncode, 1)
        self.assertEqual(self.aprobaciones(), [])

    def test_con_objeciones_decide_el_humano_y_queda_anotado(self):
        self.assertEqual(self.objetar().returncode, 0)
        aprobado = self.cli("aprobar-plan")
        self.assertEqual(aprobado.returncode, 0, aprobado.stderr)
        self.assertIn(OBJECION["detalle"], aprobado.stdout)
        self.assertEqual(self.aprobaciones()[0]["auditoria"], "con_objeciones")

    def test_si_el_plan_cambia_la_auditoria_ya_no_lo_cubre(self):
        self.auditar()
        self.cambiar_plan("otro criterio")
        resultado = self.cli("aprobar-plan")
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("no pasó por el auditor", resultado.stderr)

    def test_el_mismo_plan_no_se_audita_dos_veces(self):
        # Repetir la auditoría hasta que apruebe no es auditar.
        self.objetar()
        segunda = self.auditar()
        self.assertEqual(segunda.returncode, 1)
        self.assertIn("ya se auditó", segunda.stderr)
        self.assertEqual(len(self.rondas()), 1)

    def test_una_ronda_con_objeciones_pide_corregir_y_dice_cuantas_quedan(self):
        salida = self.objetar().stdout
        self.assertIn(OBJECION["detalle"], salida)
        self.assertIn("ronda 1 de 3", salida)
        self.assertIn("quedan 2", salida)

    def tres_rondas_con_objeciones(self) -> subprocess.CompletedProcess:
        ultima = self.objetar()
        for numero in (2, 3):
            self.cambiar_plan(f"criterio de la ronda {numero}")
            ultima = self.objetar()
        return ultima

    def test_al_tope_de_rondas_las_objeciones_van_al_humano(self):
        ultima = self.tres_rondas_con_objeciones()
        self.assertEqual(ultima.returncode, 0, ultima.stderr)
        self.assertIn("Tope de rondas", ultima.stdout)
        self.assertNotIn("quedan", ultima.stdout)
        self.cambiar_plan("criterio de la ronda 4")
        cuarta = self.auditar()
        self.assertEqual(cuarta.returncode, 1)
        self.assertIn("tope de 3 rondas", cuarta.stderr)
        self.assertEqual(len(self.rondas()), 3)

    def test_el_tope_de_rondas_es_el_que_fijan_los_ajustes_del_proyecto(self):
        harness.write_json(self.root / ".claude" / "ajustes.json",
                           {"limites": {"rondas_auditoria": 1}})
        unica = self.objetar()
        self.assertEqual(unica.returncode, 0, unica.stderr)
        self.assertIn("ronda 1 de 1", unica.stdout)
        self.assertIn("Tope de rondas", unica.stdout)
        self.assertIn("ronda 1 de 1", self.cli("resumen-plan").stdout)
        self.cambiar_plan("criterio de la ronda 2")
        segunda = self.auditar()
        self.assertEqual(segunda.returncode, 1)
        self.assertIn("tope de 1 rondas", segunda.stderr)

    def test_la_aprobacion_del_humano_reinicia_las_rondas(self):
        self.tres_rondas_con_objeciones()
        self.assertEqual(self.cli("aprobar-plan").returncode, 0)
        self.cambiar_plan("un cambio a mitad del ticket")
        nueva = self.objetar()
        self.assertEqual(nueva.returncode, 0, nueva.stderr)
        self.assertIn("ronda 1 de 3", nueva.stdout)

    def test_una_auditoria_que_aprueba_con_objeciones_se_rechaza(self):
        resultado = self.auditar(True, [OBJECION])
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("auditoria_plan inválido", resultado.stderr)
        self.assertEqual(self.rondas(), [])

    def test_una_objecion_sobre_una_fase_que_no_esta_en_el_plan_se_rechaza(self):
        resultado = self.auditar(False, [dict(OBJECION, fase_id="fase_9")])
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("fase_9", resultado.stderr)

    def test_la_auditoria_de_otro_ticket_se_rechaza(self):
        resultado = self.auditar(ticket_id="ISR-1")
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("ISR-110722", resultado.stderr)
        self.assertEqual(self.rondas(), [])

    def test_el_resumen_dice_que_nadie_audito_el_plan(self):
        self.assertIn("SIN AUDITAR", self.cli("resumen-plan").stdout)

    def test_el_resumen_muestra_las_objeciones_sin_resolver(self):
        self.objetar()
        salida = self.cli("resumen-plan").stdout
        self.assertIn("1 objeción", salida)
        self.assertIn("fase_1", salida)
        self.assertIn(OBJECION["detalle"], salida)
        self.assertIn(OBJECION["evidencia"], salida)

    def test_el_resumen_dice_que_la_auditoria_no_objeto_nada(self):
        self.auditar()
        salida = self.cli("resumen-plan").stdout
        self.assertIn("sin objeciones", salida)
        self.assertNotIn("SIN AUDITAR", salida)

    def test_el_resumen_dice_si_el_plan_cambio_despues_de_la_auditoria(self):
        self.auditar()
        self.cambiar_plan("otro criterio")
        salida = self.cli("resumen-plan").stdout
        self.assertIn("SIN AUDITAR", salida)
        self.assertIn("cambió después de la ronda 1", salida)

if __name__ == "__main__":
    unittest.main()
