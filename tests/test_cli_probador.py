"""Lo que el probador vio fallar no espera al humano para volver a corrección.

Una falla que una máquina ya observó, con su captura, es un hecho como el de un check:
`record-probador` la registra con origen `probador` y la fase vuelve al ejecutor. Para
que un probador inestable no queme los intentos del plan, sus devoluciones no los
gastan y tienen tope propio: pasado el tope, decide el humano como siempre.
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
from lib import contracts, harness, plan_aprobado, state  # noqa: E402

TICKET = "ISR-110722"
FASE = {"id": "fase_1", "titulo": "Alta de clientes", "pasos": ["p"], "anclajes": [],
        "criterio_exito": "c", "checks_deterministas": [],
        "prueba_manual": {"requerida": True}, "herramientas_permitidas": ["edit"],
        "max_reintentos": 3, "depende_de": []}
PLAN = {"ticket_id": TICKET, "perfil": "p", "fases": [FASE]}
GUION = [
    {"paso": "Abrir /clientes", "esperado": "La lista con 3 clientes", "quien": "agente"},
    {"paso": "Iniciar sesión", "esperado": "Entra", "quien": "humano", "motivo": "login"},
    {"paso": "Guardar un cliente nuevo", "esperado": "Aviso 'Cliente guardado'",
     "quien": "agente"},
]


def correr(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args],
                          capture_output=True, text=True, encoding="utf-8")


def _paso(numero: int, resultado: str = "pasa", visto: str = "lo esperado") -> dict:
    return {"numero": numero, "resultado": resultado, "visto": visto}


class TestContratoDelProbador(unittest.TestCase):
    def validar(self, pasos: list) -> list[str]:
        return contracts.validate_resultado_probador({"pasos": pasos}, GUION)

    def test_un_resultado_por_cada_paso_del_agente_es_valido(self):
        self.assertEqual(self.validar([_paso(1), _paso(3, "falla", "No salió el aviso")]), [])

    def test_acepta_cada_resultado_que_el_probador_puede_dar(self):
        for resultado in sorted(contracts.RESULTADOS_PROBADOR):
            with self.subTest(resultado=resultado):
                self.assertEqual(self.validar([_paso(1, resultado), _paso(3)]), [])

    def test_rechaza_un_resultado_que_no_existe(self):
        self.assertTrue(any("resultado" in e for e in self.validar(
            [_paso(1, "aprobado"), _paso(3)])))

    def test_rechaza_que_falte_un_paso_del_agente(self):
        self.assertTrue(any("paso 3" in e for e in self.validar([_paso(1)])))

    def test_rechaza_un_paso_que_es_del_humano_o_no_existe(self):
        for numero in (2, 9):
            with self.subTest(numero=numero):
                self.assertTrue(self.validar([_paso(1), _paso(3), _paso(numero)]))

    def test_rechaza_un_paso_repetido(self):
        self.assertTrue(any("repetido" in e for e in self.validar(
            [_paso(1), _paso(1), _paso(3)])))

    def test_una_falla_sin_lo_que_se_vio_no_sirve_para_corregir(self):
        self.assertTrue(any("visto" in e for e in self.validar(
            [_paso(1), _paso(3, "falla", "  ")])))

    def test_lo_que_no_es_un_objeto_con_pasos_se_rechaza(self):
        for dato in ([], {}, {"pasos": "x"}, {"pasos": [3]}):
            with self.subTest(dato=dato):
                self.assertTrue(contracts.validate_resultado_probador(dato, GUION))


class TestUnFalloQueNoGastaIntento(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        state.abrir_fase(self.root, TICKET, FASE)

    def test_el_origen_probador_es_valido_y_suma_un_intento_y_un_cupo(self):
        nuevo = state.registrar_fallo(self.root, TICKET, "fase_1", "probador", "paso 3",
                                      sin_gastar=True)
        self.assertEqual((nuevo["estado"], nuevo["intento_actual"], nuevo["max_reintentos"]),
                         ("en_correccion", 2, 4))
        self.assertEqual(nuevo["historial_fallos"][-1]["origen"], "probador")

    def test_en_el_ultimo_intento_no_escala(self):
        for n in range(2):
            state.registrar_fallo(self.root, TICKET, "fase_1", "esceptico", f"r{n}")
        nuevo = state.registrar_fallo(self.root, TICKET, "fase_1", "probador", "paso 3",
                                      sin_gastar=True)
        self.assertEqual((nuevo["estado"], nuevo["intento_actual"], nuevo["max_reintentos"]),
                         ("en_correccion", 4, 4))


class TestRecordProbador(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / ".claude").mkdir()
        harness.write_json(self.root / ".claude" / "rules.json", {"perfil": "p"})
        carpeta = harness.ticket_dir(self.root, TICKET)
        harness.write_json(carpeta / "ticket_context.json", {"ticket_id": TICKET})
        harness.write_json(carpeta / "plan.json", PLAN)
        plan_aprobado.aprobar(carpeta, PLAN, "11-12-2026")
        state.abrir_fase(self.root, TICKET, FASE)
        harness.write_json(harness.current_pointer_path(self.root),
                           {"ticket_id": TICKET, "fase_id": "fase_1"})
        self.esperar_al_humano()

    def esperar_al_humano(self, guion: list | None = GUION) -> None:
        """Deja la fase como tras el escéptico y `generar-prueba`."""
        state.set_estado(self.root, TICKET, "fase_1", "esperando_humano")
        if guion is not None:
            harness.write_json(self.intento() / "prueba_pasos.json", guion)

    def estado(self) -> dict:
        return state.leer_fase(self.root, TICKET, "fase_1")

    def intento(self) -> Path:
        return harness.intento_dir(self.root, TICKET, "fase_1", self.estado()["intento_actual"])

    def registrar(self, *pasos: dict) -> subprocess.CompletedProcess:
        ruta = self.intento() / "probador_entrada.json"
        harness.write_json(ruta, {"pasos": list(pasos)})
        return correr("record-probador", "--project", str(self.root), "--archivo", str(ruta))

    def falla(self) -> subprocess.CompletedProcess:
        return self.registrar(_paso(1), _paso(3, "falla", "Salió 'Error 500'"))

    def test_sin_fallas_el_turno_es_del_humano(self):
        carpeta = self.intento()
        resultado = self.registrar(_paso(1), _paso(3))
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertEqual(self.estado()["estado"], "esperando_humano")
        self.assertEqual(self.estado()["historial_fallos"], [])
        self.assertIn("/fase-ok", resultado.stdout)
        guardado = harness.read_json(carpeta / "probador.json")
        self.assertEqual([p["resultado"] for p in guardado["pasos"]], ["pasa", "pasa"])

    def test_una_falla_devuelve_la_fase_a_correccion_sin_esperar_al_humano(self):
        resultado = self.falla()
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        estado = self.estado()
        self.assertEqual((estado["estado"], estado["intento_actual"]), ("en_correccion", 2))
        fallo = estado["historial_fallos"][-1]
        self.assertEqual((fallo["origen"], fallo["intento"]), ("probador", 1))
        for esperado in ("paso 3", "Guardar un cliente nuevo", "Cliente guardado",
                         "Error 500"):
            with self.subTest(esperado=esperado):
                self.assertIn(esperado, fallo["razon"])

    def test_la_devolucion_no_gasta_un_intento_del_plan_y_lo_dice(self):
        resultado = self.falla()
        self.assertEqual(self.estado()["max_reintentos"], 4)
        self.assertIn("no gasta", resultado.stdout)
        self.assertIn(f"1/{contracts.MAX_DEVOLUCIONES_PROBADOR}", resultado.stdout)

    def test_en_el_ultimo_intento_la_falla_del_probador_no_escala(self):
        for n in range(2):
            state.registrar_fallo(self.root, TICKET, "fase_1", "esceptico", f"rechazo {n}")
        self.esperar_al_humano()
        self.falla()
        self.assertEqual(self.estado()["estado"], "en_correccion")

    def test_con_cero_devoluciones_en_los_ajustes_el_probador_nunca_devuelve(self):
        harness.write_json(self.root / ".claude" / "ajustes.json",
                           {"limites": {"devoluciones_probador": 0}})
        resultado = self.falla()
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertEqual(self.estado()["estado"], "esperando_humano")
        self.assertEqual(self.estado()["historial_fallos"], [])
        self.assertIn("/fase-fallo", resultado.stdout)

    def test_el_tope_de_devoluciones_es_el_de_los_ajustes(self):
        harness.write_json(self.root / ".claude" / "ajustes.json",
                           {"limites": {"devoluciones_probador": 1}})
        self.assertEqual(self.falla().returncode, 0)
        self.assertEqual(self.estado()["estado"], "en_correccion")
        self.esperar_al_humano()
        self.falla()
        estado = self.estado()
        self.assertEqual(estado["estado"], "esperando_humano")
        self.assertEqual(len(estado["historial_fallos"]), 1)

    def test_pasado_el_tope_la_falla_queda_para_el_humano(self):
        for _ in range(contracts.MAX_DEVOLUCIONES_PROBADOR):
            self.falla()
            self.esperar_al_humano()
        antes = self.estado()
        carpeta = self.intento()
        resultado = self.falla()
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertEqual(self.estado(), antes)
        self.assertIn("/fase-fallo", resultado.stdout)
        self.assertIn("paso 3", resultado.stdout)
        self.assertTrue((carpeta / "probador.json").is_file())

    def test_lo_que_el_probador_no_pudo_correr_no_es_una_falla(self):
        resultado = self.registrar(_paso(1, "bloqueado", "pantalla de login"),
                                   _paso(3, "no ejecutado", "sin navegador"))
        self.assertEqual(self.estado()["estado"], "esperando_humano")
        self.assertEqual(self.estado()["historial_fallos"], [])
        self.assertIn("paso 1 (bloqueado)", resultado.stdout)
        self.assertIn("paso 3 (no ejecutado)", resultado.stdout)

    def test_solo_se_registra_esperando_al_humano(self):
        state.set_estado(self.root, TICKET, "fase_1", "en_verificacion")
        resultado = self.registrar(_paso(1), _paso(3))
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("esperando_humano", resultado.stderr)
        self.assertFalse((self.intento() / "probador.json").exists())

    def test_sin_guion_con_pasos_del_probador_no_hay_que_registrar(self):
        (self.intento() / "prueba_pasos.json").unlink()
        self.assertIn("generar-prueba", self.registrar(_paso(1)).stderr)
        self.esperar_al_humano([{"paso": "Mirar", "esperado": "x", "quien": "humano",
                                 "motivo": "visual"}])
        resultado = self.registrar()
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("no tiene pasos del probador", resultado.stderr)

    def test_una_propuesta_invalida_no_cambia_nada(self):
        antes = self.estado()
        resultado = self.registrar(_paso(1))
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("paso 3", resultado.stderr)
        self.assertEqual(self.estado(), antes)
        self.assertFalse((self.intento() / "probador.json").exists())

    def test_el_cierre_dice_que_lo_atrapo_el_probador(self):
        self.falla()
        resultado = correr("cierre", "--project", str(self.root),
                           "--ticket", TICKET, "--fase", "fase_1")
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertIn("probador", resultado.stdout)

    def test_el_guion_avisa_que_hay_que_registrar_lo_que_diga_el_probador(self):
        pasos = self.root / "pasos.json"
        pasos.write_text(json.dumps(GUION), encoding="utf-8")
        resultado = correr("generar-prueba", "--project", str(self.root),
                           "--pasos-json", str(pasos))
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertIn("record-probador", resultado.stdout)


if __name__ == "__main__":
    unittest.main()
