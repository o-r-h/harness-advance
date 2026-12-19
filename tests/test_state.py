import json
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "harness" / "hooks"))
from lib import contracts, state  # noqa: E402

FASE = {"id": "fase_1", "titulo": "Agregar campo", "max_reintentos": 3,
        "prueba_manual": {"requerida": True}}


class TestMaquinaDeEstados(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def abrir(self):
        return state.abrir_fase(self.root, "ISR-110722", FASE)

    def test_abrir_fase_arranca_en_intento_1_y_en_ejecucion(self):
        estado = self.abrir()
        self.assertEqual(estado["intento_actual"], 1)
        self.assertEqual(estado["estado"], "en_ejecucion")
        self.assertEqual(estado["max_reintentos"], 3)
        self.assertEqual(estado["historial_fallos"], [])
        self.assertEqual(contracts.validate_fase_state(estado), [])

    def test_abrir_fase_es_idempotente(self):
        self.abrir()
        state.registrar_fallo(self.root, "ISR-110722", "fase_1", "check", "designer_sync falló")
        estado = self.abrir()
        self.assertEqual(estado["intento_actual"], 2)

    def test_anotar_correccion_llena_el_fallo_del_intento_anterior(self):
        self.abrir()
        state.registrar_fallo(self.root, "ISR-110722", "fase_1", "check", "falló")
        estado = state.anotar_correccion(self.root, "ISR-110722", "fase_1", 1,
                                         "cambió: a.txt")
        self.assertEqual(estado["historial_fallos"][0]["correccion_aplicada"],
                         "cambió: a.txt")
        self.assertEqual(estado["intento_actual"], 2)      # no mueve el contador
        self.assertEqual(estado["estado"], "en_correccion")

    def test_anotar_correccion_no_pisa_ni_toca_otros_intentos(self):
        self.abrir()
        state.registrar_fallo(self.root, "ISR-110722", "fase_1", "check", "uno")
        state.anotar_correccion(self.root, "ISR-110722", "fase_1", 1, "cambió: a.txt")
        state.registrar_fallo(self.root, "ISR-110722", "fase_1", "esceptico", "dos")
        estado = state.anotar_correccion(self.root, "ISR-110722", "fase_1", 1, "otra cosa")
        self.assertEqual([f["correccion_aplicada"] for f in estado["historial_fallos"]],
                         ["cambió: a.txt", ""])

    def test_registrar_fallo_incrementa_el_intento_y_deja_en_correccion(self):
        self.abrir()
        estado = state.registrar_fallo(self.root, "ISR-110722", "fase_1",
                                       "check", "designer_sync falló")
        self.assertEqual(estado["intento_actual"], 2)
        self.assertEqual(estado["estado"], "en_correccion")
        self.assertEqual(estado["historial_fallos"][0]["origen"], "check")
        self.assertEqual(estado["historial_fallos"][0]["intento"], 1)

    def test_al_agotar_los_reintentos_escala_y_no_pasa_del_maximo(self):
        self.abrir()
        for i in range(3):
            estado = state.registrar_fallo(self.root, "ISR-110722", "fase_1",
                                           "esceptico", f"rechazo {i}")
        self.assertEqual(estado["estado"], "escalado")
        self.assertEqual(estado["intento_actual"], 3)
        self.assertEqual(len(estado["historial_fallos"]), 3)
        self.assertEqual(contracts.validate_fase_state(estado), [])

    def test_una_fase_escalada_no_acepta_mas_fallos(self):
        self.abrir()
        for i in range(3):
            state.registrar_fallo(self.root, "ISR-110722", "fase_1", "check", f"x{i}")
        with self.assertRaises(state.TransicionInvalida):
            state.registrar_fallo(self.root, "ISR-110722", "fase_1", "check", "uno más")

    def test_un_fallo_puede_escalar_con_intentos_de_sobra(self):
        self.abrir()
        estado = state.registrar_fallo(self.root, "ISR-110722", "fase_1", "check",
                                       "el mismo check otra vez", escalar=True)
        self.assertEqual((estado["estado"], estado["intento_actual"],
                          estado["max_reintentos"]), ("escalado", 1, 3))
        self.assertEqual(len(estado["historial_fallos"]), 1)

    def test_registrar_fallo_guarda_el_origen_humano(self):
        self.abrir()
        estado = state.registrar_fallo(self.root, "ISR-110722", "fase_1", "humano",
                                       "falló en el paso 3: el campo volvió vacío")
        self.assertEqual(estado["historial_fallos"][0]["origen"], "humano")

    def test_rechaza_un_origen_desconocido(self):
        self.abrir()
        with self.assertRaises(state.TransicionInvalida):
            state.registrar_fallo(self.root, "ISR-110722", "fase_1", "intuicion", "porque sí")

    def test_aprobar_fase_deja_estado_aprobada(self):
        self.abrir()
        estado = state.aprobar_fase(self.root, "ISR-110722", "fase_1")
        self.assertEqual(estado["estado"], "aprobada")

    def progreso(self):
        ruta = self.root / ".harness" / "tickets" / "ISR-110722" / "ticket_state.json"
        return json.loads(ruta.read_text(encoding="utf-8"))

    def test_aprobar_fase_la_anota_en_el_progreso_del_ticket(self):
        self.abrir()
        state.marcar_fase_actual(self.root, "ISR-110722", "fase_1")
        self.assertEqual(self.progreso()["fase_actual"], "fase_1")
        self.assertEqual(self.progreso()["fases_aprobadas"], [])

        state.aprobar_fase(self.root, "ISR-110722", "fase_1")
        self.assertEqual(self.progreso(), {"ticket_id": "ISR-110722", "fase_actual": None,
                                           "fases_aprobadas": ["fase_1"]})

    def test_el_progreso_acumula_fases_sin_repetirlas(self):
        for fase_id in ("fase_1", "fase_2"):
            state.abrir_fase(self.root, "ISR-110722", dict(FASE, id=fase_id))
            state.aprobar_fase(self.root, "ISR-110722", fase_id)
        state.aprobar_fase(self.root, "ISR-110722", "fase_2")
        self.assertEqual(self.progreso()["fases_aprobadas"], ["fase_1", "fase_2"])

    def test_un_progreso_ilegible_se_rehace_sin_frenar_la_aprobacion(self):
        self.abrir()
        ruta = self.root / ".harness" / "tickets" / "ISR-110722" / "ticket_state.json"
        ruta.write_text("{ roto", encoding="utf-8")
        estado = state.aprobar_fase(self.root, "ISR-110722", "fase_1")
        self.assertEqual(estado["estado"], "aprobada")
        self.assertEqual(self.progreso()["fases_aprobadas"], ["fase_1"])

    def test_no_se_puede_aprobar_una_fase_escalada(self):
        self.abrir()
        for i in range(3):
            state.registrar_fallo(self.root, "ISR-110722", "fase_1", "check", f"x{i}")
        with self.assertRaises(state.TransicionInvalida):
            state.aprobar_fase(self.root, "ISR-110722", "fase_1")

    def test_set_estado_rechaza_un_estado_fuera_del_contrato(self):
        self.abrir()
        with self.assertRaises(state.TransicionInvalida):
            state.set_estado(self.root, "ISR-110722", "fase_1", "meditando")

    def test_leer_fase_devuelve_none_si_no_existe(self):
        self.assertIsNone(state.leer_fase(self.root, "ISR-110722", "fase_9"))

    def test_pausar_guarda_el_estado_previo_sin_tocar_intento_ni_historial(self):
        self.abrir()
        state.registrar_fallo(self.root, "ISR-110722", "fase_1", "check", "falló")
        antes = state.leer_fase(self.root, "ISR-110722", "fase_1")
        historial = list(antes["historial_fallos"])
        estado = state.pausar_fase(self.root, "ISR-110722", "fase_1", "almuerzo", "02-11-2026")
        self.assertEqual(estado["estado"], "pausada")
        self.assertEqual(estado["intento_actual"], 2)
        self.assertEqual(estado["historial_fallos"], historial)
        self.assertEqual(estado["pausas"], [
            {"desde": "en_correccion", "fecha": "02-11-2026", "motivo": "almuerzo"}])
        self.assertEqual(state.leer_fase(self.root, "ISR-110722", "fase_1"), estado)

    def test_pausar_se_rechaza_fuera_del_ciclo(self):
        for nombre in ("esperando_humano", "aprobada", "escalado", "pausada"):
            with self.subTest(estado=nombre):
                self.tmp.cleanup()
                self.tmp = tempfile.TemporaryDirectory()
                self.root = Path(self.tmp.name)
                self.abrir()
                if nombre == "pausada":
                    state.pausar_fase(self.root, "ISR-110722", "fase_1", "x", "02-11-2026")
                else:
                    state.set_estado(self.root, "ISR-110722", "fase_1", nombre)
                with self.assertRaises(state.TransicionInvalida) as ctx:
                    state.pausar_fase(self.root, "ISR-110722", "fase_1", "x", "02-11-2026")
                self.assertIn(nombre, str(ctx.exception))
                if nombre == "esperando_humano":
                    self.assertIn("ya no bloquea", str(ctx.exception))

    def test_reanudar_vuelve_al_estado_previo(self):
        self.abrir()
        state.set_estado(self.root, "ISR-110722", "fase_1", "en_verificacion")
        state.pausar_fase(self.root, "ISR-110722", "fase_1", "x", "02-11-2026")
        estado = state.reanudar_fase(self.root, "ISR-110722", "fase_1")
        self.assertEqual(estado["estado"], "en_verificacion")
        self.assertEqual(estado["intento_actual"], 1)
        self.assertEqual(len(estado["pausas"]), 1)

    def test_segunda_pausa_acumula_y_reanuda_a_la_ultima(self):
        self.abrir()
        state.pausar_fase(self.root, "ISR-110722", "fase_1", "uno", "02-11-2026")
        state.reanudar_fase(self.root, "ISR-110722", "fase_1")
        state.registrar_fallo(self.root, "ISR-110722", "fase_1", "check", "falló")
        state.pausar_fase(self.root, "ISR-110722", "fase_1", "dos", "02-11-2026")
        estado = state.reanudar_fase(self.root, "ISR-110722", "fase_1")
        self.assertEqual(len(estado["pausas"]), 2)
        self.assertEqual(estado["estado"], "en_correccion")

    def test_reanudar_exige_pausada(self):
        self.abrir()
        with self.assertRaises(state.TransicionInvalida):
            state.reanudar_fase(self.root, "ISR-110722", "fase_1")

    def test_fallo_y_aprobacion_se_rechazan_en_pausada(self):
        self.abrir()
        state.pausar_fase(self.root, "ISR-110722", "fase_1", "x", "02-11-2026")
        with self.assertRaises(state.TransicionInvalida):
            state.registrar_fallo(self.root, "ISR-110722", "fase_1", "check", "falló")
        with self.assertRaises(state.TransicionInvalida):
            state.aprobar_fase(self.root, "ISR-110722", "fase_1")


class TestReabrirUnaFaseEscalada(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        state.abrir_fase(self.root, "ISR-110722", FASE)
        for i in range(3):
            state.registrar_fallo(self.root, "ISR-110722", "fase_1", "esceptico", f"x{i}")

    def reabrir(self, motivo="el criterio estaba mal leído", **extra):
        return state.reabrir_fase(self.root, "ISR-110722", "fase_1", motivo,
                                  "11-12-2026", **extra)

    def test_vuelve_al_ciclo_con_un_intento_mas(self):
        estado = self.reabrir()
        self.assertEqual((estado["estado"], estado["intento_actual"],
                          estado["max_reintentos"]), ("en_correccion", 4, 4))
        self.assertEqual(contracts.validate_fase_state(estado), [])
        self.assertEqual(state.leer_fase(self.root, "ISR-110722", "fase_1"), estado)

    def test_conserva_el_historial_de_fallos(self):
        self.assertEqual([f["razon"] for f in self.reabrir()["historial_fallos"]],
                         ["x0", "x1", "x2"])

    def test_anota_cuando_por_que_y_para_que_intento(self):
        self.assertEqual(self.reabrir()["reaperturas"], [
            {"fecha": "11-12-2026", "motivo": "el criterio estaba mal leído",
             "intentos": 1, "intento": 4}])

    def test_el_humano_puede_dar_mas_de_un_intento(self):
        estado = self.reabrir(intentos=2)
        self.assertEqual((estado["intento_actual"], estado["max_reintentos"]), (4, 5))
        self.assertEqual(estado["reaperturas"][0]["intentos"], 2)

    def test_agotado_lo_que_se_le_dio_vuelve_a_escalar(self):
        self.reabrir()
        estado = state.registrar_fallo(self.root, "ISR-110722", "fase_1", "check", "otra vez")
        self.assertEqual((estado["estado"], estado["intento_actual"]), ("escalado", 4))
        estado = self.reabrir("segunda vuelta")
        self.assertEqual((estado["intento_actual"], estado["max_reintentos"]), (5, 5))
        self.assertEqual([r["intento"] for r in estado["reaperturas"]], [4, 5])

    def test_exige_un_motivo(self):
        for motivo in ("", "   "):
            with self.subTest(motivo=motivo):
                with self.assertRaises(state.TransicionInvalida):
                    self.reabrir(motivo)
        self.assertEqual(state.leer_fase(self.root, "ISR-110722", "fase_1")["estado"],
                         "escalado")

    def test_exige_al_menos_un_intento(self):
        with self.assertRaises(state.TransicionInvalida):
            self.reabrir(intentos=0)

    def test_solo_se_reabre_una_fase_escalada(self):
        for nombre in ("en_ejecucion", "esperando_humano", "aprobada"):
            with self.subTest(estado=nombre):
                state.set_estado(self.root, "ISR-110722", "fase_1", nombre)
                with self.assertRaises(state.TransicionInvalida) as ctx:
                    self.reabrir()
                self.assertIn(nombre, str(ctx.exception))

    def test_una_fase_sin_abrir_no_se_reabre(self):
        with self.assertRaises(state.TransicionInvalida):
            state.reabrir_fase(self.root, "ISR-110722", "fase_9", "x", "11-12-2026")


if __name__ == "__main__":
    unittest.main()
