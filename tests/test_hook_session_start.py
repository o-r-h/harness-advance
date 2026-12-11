"""Hook SessionStart: una sesión nueva arranca sabiendo dónde quedó el ticket.

Lo que imprime por stdout entra al contexto del modelo antes del primer mensaje. Por
eso calla cuando no hay nada que retomar, y nunca estorba el arranque de la sesión.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
HOOK = RAIZ / "harness" / "hooks" / "session_start.py"
sys.path.insert(0, str(RAIZ / "harness" / "hooks"))
from lib import anfitrion, harness, plan_aprobado, state  # noqa: E402

TICKET = "ISR-110722"
FASE = {"id": "fase_1", "titulo": "Endpoint de alta", "pasos": ["p"], "anclajes": [],
        "criterio_exito": "c", "checks_deterministas": [],
        "prueba_manual": {"requerida": True}, "herramientas_permitidas": ["edit"],
        "max_reintentos": 3, "depende_de": []}
PLAN = {"ticket_id": TICKET, "perfil": "p", "fases": [FASE]}
HEREDADAS = (anfitrion.VARIABLE, harness.VARIABLE_SESION)


def lanzar(entrada: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(HOOK)], input=entrada,
                          capture_output=True, text=True, encoding="utf-8",
                          env={k: v for k, v in os.environ.items() if k not in HEREDADAS})


def foto(raiz: Path) -> dict[str, bytes]:
    return {p.relative_to(raiz).as_posix(): p.read_bytes()
            for p in sorted(raiz.rglob("*")) if p.is_file()}


class TestHookSessionStart(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / ".claude").mkdir()
        harness.write_json(self.root / ".claude" / "rules.json", {"perfil": "p"})

    def con_fase(self, sesion: str | None = None) -> None:
        carpeta = harness.ticket_dir(self.root, TICKET)
        harness.write_json(carpeta / "ticket_context.json", {"ticket_id": TICKET})
        harness.write_json(carpeta / "plan.json", PLAN)
        plan_aprobado.aprobar(carpeta, PLAN, "11-12-2026")
        state.abrir_fase(self.root, TICKET, FASE)
        actual = {"ticket_id": TICKET, "fase_id": "fase_1"}
        if sesion:
            actual["sesion"] = sesion
        harness.write_json(harness.current_pointer_path(self.root), actual)

    def payload(self, source: str = "startup", sesion: str = "sesion-nueva",
                cwd: Path | None = None) -> str:
        return json.dumps({"hook_event_name": "SessionStart", "source": source,
                           "session_id": sesion, "cwd": str(cwd or self.root)})

    def test_con_una_fase_abierta_dice_donde_quedo_y_que_sigue(self):
        self.con_fase()
        resultado = lanzar(self.payload())
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        for esperado in ("HARNESS", TICKET, "en_ejecucion, intento 1/3", "Siguiente paso:"):
            with self.subTest(esperado=esperado):
                self.assertIn(esperado, resultado.stdout)

    def test_lo_encuentra_desde_una_subcarpeta_del_proyecto(self):
        self.con_fase()
        sub = self.root / "src" / "api"
        sub.mkdir(parents=True)
        self.assertIn(TICKET, lanzar(self.payload(cwd=sub)).stdout)

    def test_al_arrancar_es_contexto_y_no_una_orden(self):
        self.con_fase()
        salida = lanzar(self.payload("startup")).stdout
        self.assertIn("no es una orden", salida)
        self.assertNotIn("compactación", salida)

    def test_tras_compactar_manda_el_disco_sobre_lo_que_se_recuerde(self):
        self.con_fase(sesion="la-misma")
        salida = lanzar(self.payload("compact", sesion="la-misma")).stdout
        self.assertIn("compactación", salida)
        self.assertNotIn("no es una orden", salida)
        self.assertNotIn("otra sesión", salida)

    def test_avisa_si_la_fase_la_conducia_otra_sesion(self):
        self.con_fase(sesion="la-de-ayer")
        self.assertIn("otra sesión", lanzar(self.payload(sesion="la-de-hoy")).stdout)

    def test_calla_sin_ticket_activo(self):
        resultado = lanzar(self.payload())
        self.assertEqual((resultado.returncode, resultado.stdout), (0, ""))

    def test_calla_fuera_de_un_proyecto_con_perfil(self):
        with tempfile.TemporaryDirectory() as otro:
            resultado = lanzar(self.payload(cwd=Path(otro)))
        self.assertEqual((resultado.returncode, resultado.stdout), (0, ""))

    def test_calla_en_el_repo_fuente_del_harness(self):
        self.con_fase()
        (self.root / "harness" / "hooks").mkdir(parents=True)
        (self.root / "profiles").mkdir()
        self.assertEqual(lanzar(self.payload()).stdout, "")

    def test_una_entrada_que_no_es_json_no_estorba_el_arranque(self):
        for entrada in ("", "no es json", "[]", '{"cwd": 3}'):
            with self.subTest(entrada=entrada):
                resultado = lanzar(entrada)
                self.assertEqual((resultado.returncode, resultado.stdout), (0, ""))

    def test_un_estado_roto_no_estorba_el_arranque(self):
        self.con_fase()
        harness.current_pointer_path(self.root).write_text("{ roto", encoding="utf-8")
        resultado = lanzar(self.payload())
        self.assertEqual((resultado.returncode, resultado.stdout), (0, ""))

    def test_no_escribe_nada(self):
        self.con_fase()
        antes = foto(self.root)
        lanzar(self.payload())
        self.assertEqual(foto(self.root), antes)

    def test_cabe_en_el_tope_de_salida_de_un_hook(self):
        self.con_fase()
        state.registrar_fallo(self.root, TICKET, "fase_1", "check", "y" * 20000)
        self.assertLess(len(lanzar(self.payload()).stdout), 10000)


if __name__ == "__main__":
    unittest.main()
