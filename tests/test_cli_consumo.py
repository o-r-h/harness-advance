"""El ciclo deja marcas, el cierre muestra el gasto y `consumo` da el corte."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
CLI = RAIZ / "harness" / "hooks" / "cli.py"
sys.path.insert(0, str(RAIZ / "harness" / "hooks"))
from lib import consumo, harness, marcas  # noqa: E402

PERFIL = "demo"
T = "ISR-1"


class Ciclo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "proyecto"
        self.claude = Path(tmp.name) / "claude"
        (self.root / ".claude").mkdir(parents=True)
        self.registro = self.claude / "projects" / "p" / "s1.jsonl"
        self.registro.parent.mkdir(parents=True)
        self.registro.write_text("", encoding="utf-8")
        harness.write_json(self.root / ".claude" / "rules.json", {
            "perfil": PERFIL,
            "prohibido": [{"id": "no_todo", "archivos": [".txt"], "severidad": "error",
                           "patron": r"\bTODO\b", "mensaje": "sin TODO"}]})
        for args in (("init",), ("config", "user.email", "t@t.t"),
                     ("config", "user.name", "t")):
            self.git(*args)
        (self.root / "base.txt").write_text("base\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-m", "base")
        self.llamadas = 0

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

    def cli(self, *args, codigo=0, sesion="s1"):
        entorno = {**os.environ, "CLAUDE_CONFIG_DIR": str(self.claude),
                   "CLAUDE_CODE_SESSION_ID": sesion}
        r = subprocess.run([sys.executable, str(CLI), *args, "--project", str(self.root)],
                           capture_output=True, text=True, encoding="utf-8", env=entorno)
        self.assertEqual(r.returncode, codigo, f"{args[0]}: {r.stdout}{r.stderr}")
        return r

    def modelo(self, salida=1000, modelo="modelo-a"):
        """Una respuesta del modelo, ahora, en la sesión."""
        self.llamadas += 1
        with self.registro.open("a", encoding="utf-8") as archivo:
            archivo.write(json.dumps({
                "type": "assistant", "effort": "high",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "message": {"id": f"m{self.llamadas}", "model": modelo,
                            "usage": {"input_tokens": 5, "output_tokens": salida,
                                      "cache_creation_input_tokens": 0,
                                      "cache_read_input_tokens": 0}}}) + "\n")

    def abrir(self, ticket=T, fases=1, prueba=True):
        self.cli("open-ticket", "--ticket-id", ticket, "--nroticket", "1",
                 "--desarrollador", "X", "--fecha", "02-12-2026", "--perfil", PERFIL)
        self.modelo()
        plan = {"ticket_id": ticket, "perfil": PERFIL, "fases": [
            {"id": f"fase_{n}", "titulo": "t", "pasos": ["p"], "anclajes": [],
             "criterio_exito": "c", "checks_deterministas": ["no_todo"],
             "prueba_manual": {"requerida": prueba}, "herramientas_permitidas": ["edit"],
             "max_reintentos": 1, "depende_de": []} for n in range(1, fases + 1)]}
        harness.write_json(harness.ticket_dir(self.root, ticket) / "plan.json", plan)
        self.cli("aprobar-plan", "--sin-auditar", "prueba")

    def veredicto(self, fase="fase_1") -> str:
        ruta = self.root / ".harness" / "v.json"
        harness.write_json(ruta, {
            "fase_id": fase, "intento": 1, "aprobado": False,
            "juicio_esceptico": {"aprobado": True, "razones_rechazo": [],
                                 "claims_sin_evidencia": [], "anclajes_sin_resolver": []},
            "prueba_manual": {"requerida": True, "ejecutada": False,
                              "resultado": "pendiente"}})
        return str(ruta)

    def fase(self, fase="fase_1"):
        self.cli("open-fase", "--fase", fase)
        self.modelo()
        (self.root / f"{fase}.txt").write_text("hecho\n", encoding="utf-8")
        self.cli("run-checks")
        self.cli("record-veredicto", "--archivo", self.veredicto(fase))

    def tramos(self, ticket=T):
        return [m["tramo"] for m in marcas.leer(self.root) if m["ticket"] == ticket]

    def guardado(self, ticket=T):
        return consumo.leer_guardado(self.root, ticket)


class TestElCicloMarca(Ciclo):
    def test_el_ciclo_completo_deja_los_tramos_plan_fase_y_reflexion(self):
        self.abrir()
        self.fase()
        self.cli("record-manual", "--resultado", "ok")
        self.modelo()
        ruta = self.root / ".harness" / "h.json"
        harness.write_json(ruta, {"fase_id": "fase_1", "hallazgos": []})
        self.cli("record-hallazgos", "--archivo", str(ruta))
        self.assertEqual(self.tramos(), ["plan", None, "fase_1", "fase_1", "fase_1",
                                         "reflexion fase_1", None])
        datos = self.guardado()
        self.assertEqual(sorted(datos["tramos"]), ["fase_1", "plan", "reflexion fase_1"])
        self.assertEqual(sorted(l["tramo"] for l in datos["llamadas"].values()),
                         ["fase_1", "plan", "reflexion fase_1"])

    def test_un_paso_rechazado_no_marca(self):
        self.abrir()
        antes = self.tramos()
        self.cli("open-fase", "--fase", "fase_9", codigo=1)
        self.assertEqual(self.tramos(), antes)

    def test_al_cerrar_la_fase_el_cierre_y_la_salida_traen_el_consumo(self):
        self.abrir(fases=2)
        self.fase()
        salida = self.cli("record-manual", "--resultado", "ok").stdout
        cierre = (harness.fase_dir(self.root, T, "fase_1") / "cierre.md").read_text("utf-8")
        for texto in (salida, cierre):
            self.assertIn("orquestador", texto)
            self.assertIn("modelo-a", texto)
        self.assertIn("## Consumo", cierre)
        self.assertNotIn("Total del ticket", salida)

    def test_al_cerrar_la_ultima_fase_sale_el_total_del_ticket(self):
        self.abrir()
        self.fase()
        salida = self.cli("record-manual", "--resultado", "ok").stdout
        self.assertIn("Total del ticket", salida)

    def test_un_registro_roto_no_cambia_el_codigo_de_salida(self):
        self.abrir()
        archivo = harness.ticket_dir(self.root, T) / marcas.ARCHIVO
        archivo.unlink()
        archivo.mkdir()
        resultado = self.cli("open-fase", "--fase", "fase_1")
        self.assertIn("consumo", resultado.stderr)

    def test_reabrir_suma_un_intervalo_a_la_misma_fase(self):
        self.abrir()
        self.cli("open-fase", "--fase", "fase_1")
        (self.root / "fase_1.txt").write_text("TODO\n", encoding="utf-8")
        self.cli("run-checks", codigo=1)
        self.assertEqual(self.tramos()[-1], "reflexion fase_1")
        self.cli("run-checks", codigo=1)
        self.assertEqual(self.tramos().count("reflexion fase_1"), 1,
                         "un rechazo posterior no vuelve a marcar")
        self.cli("reabrir-fase", "--fase", "fase_1", "--motivo", "otra vez")
        self.assertEqual(self.tramos()[-1], "fase_1")


if __name__ == "__main__":
    unittest.main()
