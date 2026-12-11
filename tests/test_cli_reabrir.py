"""Una fase escalada tiene salida, y la decide el humano: `reabrir-fase`.

Sin ella, `escalado` solo se dejaba editando `fase_state.json` a mano, que es justo lo
que el harness prohíbe.
"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
CLI = RAIZ / "harness" / "hooks" / "cli.py"
sys.path.insert(0, str(RAIZ / "harness" / "hooks"))
from lib import harness, state  # noqa: E402

REGLAS = {"perfil": "p", "audit_comments": {"requerido": True, "severidad": "error"}}
TICKET = "ISR-110722"
MOTIVO = "el criterio pedía el aviso en español: tradúcelo"


def _fase(id_: str, depende_de: list[str]) -> dict:
    return {"id": id_, "titulo": "t", "pasos": ["p"], "anclajes": [],
            "criterio_exito": "c", "checks_deterministas": ["audit_comments"],
            "prueba_manual": {"requerida": True},
            "herramientas_permitidas": ["edit"], "max_reintentos": 3,
            "depende_de": depende_de}


PLAN = {"ticket_id": TICKET, "perfil": "p",
        "fases": [_fase("fase_1", []), _fase("fase_2", []), _fase("fase_3", ["fase_1"])]}


def correr(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CLI), *args],
                          capture_output=True, text=True, encoding="utf-8")


class TestReabrirFase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / ".claude").mkdir()
        harness.write_json(self.root / ".claude" / "rules.json", REGLAS)
        self.plan = harness.ticket_dir(self.root, TICKET) / "plan.json"
        harness.write_json(self.plan, PLAN)
        correr("open-ticket", "--project", str(self.root), "--ticket-id", TICKET,
               "--nroticket", "110722", "--desarrollador", "OMAR RODRIGUEZ",
               "--fecha", "28-07-2026", "--perfil", "p")
        self.cli("aprobar-plan", "--sin-auditar", "prueba")

    def cli(self, *args: str) -> subprocess.CompletedProcess:
        return correr(*args, "--project", str(self.root))

    def escalar(self, fase: str = "fase_1") -> None:
        self.assertEqual(self.cli("open-fase", "--fase", fase).returncode, 0)
        for n in range(3):
            state.registrar_fallo(self.root, TICKET, fase, "esceptico", f"rechazo {n}")
        self.assertEqual(self.estado(fase)["estado"], "escalado")

    def estado(self, fase: str = "fase_1") -> dict:
        return state.leer_fase(self.root, TICKET, fase)

    def test_abrir_una_fase_escalada_no_corre_otro_intento(self):
        self.escalar()
        r = self.cli("open-fase", "--fase", "fase_1")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("escalada", r.stderr)
        self.assertIn("/fase-reabrir", r.stderr)
        self.assertEqual(self.estado()["estado"], "escalado")

    def test_reabrir_la_devuelve_al_ciclo_con_un_intento_mas(self):
        self.escalar()
        r = self.cli("reabrir-fase", "--motivo", MOTIVO)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("intento 4/4", r.stdout)
        self.assertIn("/fase fase_1", r.stdout)
        e = self.estado()
        self.assertEqual((e["estado"], e["intento_actual"], e["max_reintentos"]),
                         ("en_correccion", 4, 4))
        self.assertEqual(len(e["historial_fallos"]), 3)
        self.assertEqual(e["reaperturas"][-1]["motivo"], MOTIVO)

    def test_el_humano_puede_dar_mas_de_un_intento(self):
        self.escalar()
        r = self.cli("reabrir-fase", "--motivo", MOTIVO, "--intentos", "2")
        self.assertEqual(r.returncode, 0, r.stderr)
        e = self.estado()
        self.assertEqual((e["intento_actual"], e["max_reintentos"]), (4, 5))

    def test_sin_motivo_no_se_reabre(self):
        self.escalar()
        for args in ((), ("--motivo", "   ")):
            with self.subTest(args=args):
                r = self.cli("reabrir-fase", *args)
                self.assertNotEqual(r.returncode, 0)
                self.assertEqual(self.estado()["estado"], "escalado")

    def test_no_se_reabre_lo_que_no_esta_escalado(self):
        self.cli("open-fase", "--fase", "fase_1")
        r = self.cli("reabrir-fase", "--motivo", MOTIVO)
        self.assertEqual(r.returncode, 1)
        self.assertIn("escalad", r.stderr)
        self.assertEqual(self.estado()["estado"], "en_ejecucion")

    def test_sin_fase_activa_ni_fase_nombrada_falla(self):
        r = self.cli("reabrir-fase", "--motivo", MOTIVO)
        self.assertEqual(r.returncode, 1)
        self.assertIn("--fase", r.stderr)

    def test_se_reabre_por_nombre_cuando_la_activa_es_otra(self):
        self.escalar()
        self.cli("open-fase", "--fase", "fase_2")
        en_vuelo = self.cli("reabrir-fase", "--fase", "fase_1", "--motivo", MOTIVO)
        self.assertEqual(en_vuelo.returncode, 1)
        self.assertIn("fase_2", en_vuelo.stderr)
        self.assertEqual(self.estado()["estado"], "escalado")

        self.cli("pausar-fase")
        r = self.cli("reabrir-fase", "--fase", "fase_1", "--motivo", MOTIVO)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(harness.read_current(self.root)["fase_id"], "fase_1")
        self.assertEqual(self.estado("fase_2")["estado"], "pausada")

    def test_no_se_reabre_con_el_plan_cambiado_tras_la_aprobacion(self):
        self.escalar()
        plan = harness.read_json(self.plan)
        plan["fases"][0]["criterio_exito"] = "otro criterio"
        harness.write_json(self.plan, plan)
        r = self.cli("reabrir-fase", "--motivo", MOTIVO)
        self.assertEqual(r.returncode, 1)
        self.assertIn("/plan-ok", r.stderr)
        self.assertEqual(self.estado()["estado"], "escalado")

    def test_al_retomarla_el_motivo_del_humano_queda_a_la_vista(self):
        self.escalar()
        self.cli("reabrir-fase", "--motivo", MOTIVO)
        r = self.cli("open-fase", "--fase", "fase_1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("intento 4/4", r.stdout)
        self.assertIn(MOTIVO, r.stdout)

    def test_una_fase_que_depende_de_ella_sigue_bloqueada_hasta_que_se_apruebe(self):
        self.escalar()
        self.cli("reabrir-fase", "--motivo", MOTIVO)
        self.cli("pausar-fase")
        r = self.cli("open-fase", "--fase", "fase_3")
        self.assertEqual(r.returncode, 1)
        self.assertIn("fase_1", r.stderr)

    def test_si_vuelve_a_fallar_escala_otra_vez_y_se_puede_reabrir_de_nuevo(self):
        self.escalar()
        self.cli("reabrir-fase", "--motivo", MOTIVO)
        state.registrar_fallo(self.root, TICKET, "fase_1", "check", "otra vez")
        self.assertEqual(self.estado()["estado"], "escalado")
        r = self.cli("reabrir-fase", "--motivo", "ahora con la cadena correcta")
        self.assertEqual(r.returncode, 0, r.stderr)
        e = self.estado()
        self.assertEqual((e["intento_actual"], e["max_reintentos"]), (5, 5))
        self.assertEqual(len(e["reaperturas"]), 2)


if __name__ == "__main__":
    unittest.main()
