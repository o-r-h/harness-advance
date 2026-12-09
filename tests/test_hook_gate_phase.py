import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
HOOK = RAIZ / "harness" / "hooks" / "gate_phase.py"
sys.path.insert(0, str(RAIZ / "harness" / "hooks"))
from lib import anfitrion, harness  # noqa: E402

# Lo que el entorno del que corre la suite no debe decidir.
HEREDADAS = ("HARNESS_STOP", anfitrion.VARIABLE)


def lanzar(payload: dict, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload),
                          capture_output=True, text=True, encoding="utf-8",
                          env={**{k: v for k, v in os.environ.items() if k not in HEREDADAS},
                              **(env or {})})


class TestHookStop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / ".claude").mkdir()
        harness.write_json(self.root / ".claude" / "rules.json", {"perfil": "p"})
        harness.write_current(self.root, "ISR-110722", "fase_1")

    def tearDown(self):
        self.tmp.cleanup()

    def con_estado(self, estado: str, intento: int = 1, maximo: int = 3) -> None:
        datos = {"fase_id": "fase_1", "estado": estado, "intento_actual": intento,
                 "max_reintentos": maximo, "historial_fallos": []}
        if estado == "pausada":
            datos["pausas"] = [{"desde": "en_ejecucion", "fecha": "02-11-2026",
                                "motivo": "almuerzo"}]
        harness.write_json(
            harness.fase_dir(self.root, "ISR-110722", "fase_1") / "fase_state.json",
            datos)

    def payload(self, reentrada: bool = False) -> dict:
        return {"hook_event_name": "Stop", "cwd": str(self.root),
                "stop_hook_active": reentrada}

    def test_bloquea_si_la_fase_esta_en_ejecucion(self):
        self.con_estado("en_ejecucion")
        resultado = lanzar(self.payload())
        self.assertEqual(resultado.returncode, 2)
        self.assertIn("en_ejecucion", resultado.stderr)

    def test_bloquea_si_la_fase_esta_en_correccion(self):
        self.con_estado("en_correccion", intento=2)
        self.assertEqual(lanzar(self.payload()).returncode, 2)

    def test_bloquea_si_la_fase_esta_en_verificacion(self):
        self.con_estado("en_verificacion")
        self.assertEqual(lanzar(self.payload()).returncode, 2)

    def test_NO_bloquea_esperando_humano(self):
        self.con_estado("esperando_humano")
        resultado = lanzar(self.payload())
        self.assertEqual(resultado.returncode, 0, resultado.stderr)

    def test_NO_bloquea_una_fase_escalada(self):
        self.con_estado("escalado", intento=3)
        self.assertEqual(lanzar(self.payload()).returncode, 0)

    def test_NO_bloquea_una_fase_aprobada(self):
        self.con_estado("aprobada")
        self.assertEqual(lanzar(self.payload()).returncode, 0)

    def test_NO_bloquea_una_fase_pausada(self):
        self.con_estado("pausada")
        resultado = lanzar(self.payload())
        self.assertEqual(resultado.returncode, 0, resultado.stderr)

    def test_HARNESS_STOP_off_apaga_el_hook(self):
        self.con_estado("en_ejecucion")
        for valor in ("off", "OFF", " off "):
            with self.subTest(valor=valor):
                resultado = lanzar(self.payload(), env={"HARNESS_STOP": valor})
                self.assertEqual(resultado.returncode, 0, resultado.stderr)

    def test_HARNESS_STOP_con_otro_valor_no_apaga(self):
        self.con_estado("en_ejecucion")
        for valor in ("0", "", "no"):
            with self.subTest(valor=valor):
                resultado = lanzar(self.payload(), env={"HARNESS_STOP": valor})
                self.assertEqual(resultado.returncode, 2)

    def test_el_bloqueo_ofrece_la_pausa(self):
        self.con_estado("en_ejecucion")
        self.assertIn("/fase-pausa", lanzar(self.payload()).stderr)

    def test_no_bloquea_con_hallazgos_pendientes(self):
        self.con_estado("aprobada")
        harness.write_json(
            harness.fase_dir(self.root, "ISR-110722", "fase_1") / "hallazgos.json",
            {"ticket_id": "ISR-110722", "fase_id": "fase_1",
             "hallazgos": [{"id": "h1", "origen": "reflector", "estado": "propuesto",
                            "senal": "s", "leccion": "l", "evidencia": "e",
                            "confianza": "alta", "dimension": "proceso",
                            "componente": "skill"}]})
        resultado = lanzar(self.payload())
        self.assertEqual(resultado.returncode, 0, resultado.stderr)

    def test_NO_bloquea_en_la_reentrada_del_propio_hook(self):
        self.con_estado("en_ejecucion")
        self.assertEqual(lanzar(self.payload(reentrada=True)).returncode, 0)

    # Formas de background_tasks capturadas con probe_hook.py (docs/hook-payloads.md).
    SUBAGENTE = {"id": "a1c6734a796fdfbd9", "type": "subagent", "status": "running",
                 "description": "Ejecutar fase_1", "agent_type": "agent-api"}
    SHELL = {"id": "b322jltpk", "type": "shell", "status": "running",
             "description": "API de prueba", "command": "dotnet run"}

    def con_tareas(self, tareas) -> dict:
        return {**self.payload(), "background_tasks": tareas}

    def test_NO_bloquea_mientras_un_subagente_sigue_corriendo(self):
        for estado in ("en_ejecucion", "en_verificacion", "en_correccion"):
            with self.subTest(estado=estado):
                self.con_estado(estado)
                resultado = lanzar(self.con_tareas([self.SUBAGENTE]))
                self.assertEqual(resultado.returncode, 0, resultado.stderr)
                self.assertEqual(resultado.stderr.strip(), "")

    def test_un_shell_en_segundo_plano_no_apaga_el_gate(self):
        self.con_estado("en_ejecucion")
        self.assertEqual(lanzar(self.con_tareas([self.SHELL])).returncode, 2)

    def test_un_subagente_que_ya_no_corre_no_apaga_el_gate(self):
        self.con_estado("en_ejecucion")
        terminado = {**self.SUBAGENTE, "status": "completed"}
        self.assertEqual(lanzar(self.con_tareas([terminado])).returncode, 2)

    def test_basta_un_subagente_corriendo_entre_varias_tareas(self):
        self.con_estado("en_verificacion")
        self.assertEqual(lanzar(self.con_tareas([self.SHELL, self.SUBAGENTE])).returncode, 0)

    def test_background_tasks_con_forma_inesperada_bloquea_igual(self):
        self.con_estado("en_ejecucion")
        for tareas in ([], None, "subagent", [None, "x", 3], {"type": "subagent"}):
            with self.subTest(tareas=tareas):
                self.assertEqual(lanzar(self.con_tareas(tareas)).returncode, 2)

    # El Stop de ZCode, capturado el 08-12-2026 con un subagente en vuelo: sin
    # background_tasks (docs/hook-payloads.md). El gate no puede eximir, así que avisa.
    def test_en_zcode_el_bloqueo_avisa_de_los_subagentes_en_segundo_plano(self):
        for estado in ("en_ejecucion", "en_verificacion", "en_correccion"):
            with self.subTest(estado=estado):
                self.con_estado(estado)
                resultado = lanzar(self.payload(), env={anfitrion.VARIABLE: "zcode"})
                self.assertEqual(resultado.returncode, 2)
                self.assertIn("no lo vuelvas a lanzar", resultado.stderr)
                self.assertIn("cuando te llegue su resultado", resultado.stderr)

    def test_en_claude_code_el_bloqueo_no_habla_de_segundo_plano(self):
        # Allá el hook ve los subagentes en vuelo y directamente no bloquea.
        self.con_estado("en_verificacion")
        resultado = lanzar(self.payload(), env={anfitrion.VARIABLE: "claude"})
        self.assertEqual(resultado.returncode, 2)
        self.assertNotIn("segundo plano", resultado.stderr)

    def test_en_zcode_tampoco_bloquea_si_el_payload_trajera_el_subagente(self):
        # El aviso no reemplaza la exención: si una versión futura de ZCode informa las
        # tareas, vale lo mismo que en Claude Code.
        self.con_estado("en_verificacion")
        resultado = lanzar(self.con_tareas([self.SUBAGENTE]),
                           env={anfitrion.VARIABLE: "zcode"})
        self.assertEqual((resultado.returncode, resultado.stderr), (0, ""))

    def con_duena(self, sesion: str | None) -> None:
        datos = {"ticket_id": "ISR-110722", "fase_id": "fase_1"}
        if sesion is not None:
            datos["sesion"] = sesion
        harness.write_json(harness.current_pointer_path(self.root), datos)

    def desde(self, sesion: str | None) -> dict:
        payload = self.payload()
        if sesion is not None:
            payload["session_id"] = sesion
        return payload

    def test_NO_bloquea_a_otra_sesion_abierta_en_el_mismo_proyecto(self):
        for estado in ("en_ejecucion", "en_verificacion", "en_correccion"):
            with self.subTest(estado=estado):
                self.con_estado(estado)
                self.con_duena("sesion-que-abrio-la-fase")
                resultado = lanzar(self.desde("otra-sesion"))
                self.assertEqual(resultado.returncode, 0, resultado.stderr)
                self.assertEqual(resultado.stderr.strip(), "")

    def test_bloquea_a_la_sesion_que_conduce_la_fase(self):
        self.con_estado("en_ejecucion")
        self.con_duena("sesion-que-abrio-la-fase")
        self.assertEqual(lanzar(self.desde("sesion-que-abrio-la-fase")).returncode, 2)

    def test_sin_saber_quien_conduce_bloquea_como_siempre(self):
        self.con_estado("en_ejecucion")
        for duena, esta in ((None, "otra-sesion"), ("sesion-a", None), ("", "otra-sesion"),
                            ("sesion-a", ""), (None, None)):
            with self.subTest(duena=duena, esta=esta):
                self.con_duena(duena)
                self.assertEqual(lanzar(self.desde(esta)).returncode, 2)

    def test_es_inerte_sin_perfil(self):
        with tempfile.TemporaryDirectory() as sin_perfil:
            resultado = lanzar({"hook_event_name": "Stop", "cwd": sin_perfil,
                                "stop_hook_active": False})
            self.assertEqual(resultado.returncode, 0)
            self.assertEqual(resultado.stderr.strip(), "")

    def test_es_inerte_sin_fase_activa(self):
        harness.write_json(harness.current_pointer_path(self.root),
                           {"ticket_id": "ISR-110722", "fase_id": None})
        self.assertEqual(lanzar(self.payload()).returncode, 0)

    def test_un_payload_ilegible_no_rompe_nada(self):
        resultado = subprocess.run([sys.executable, str(HOOK)], input="no json",
                                   capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(resultado.returncode, 0)


if __name__ == "__main__":
    unittest.main()
