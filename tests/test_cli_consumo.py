"""El ciclo deja marcas, el cierre muestra el gasto y `consumo` da el corte."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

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


class TestElCorte(Ciclo):
    def cerrado(self):
        self.abrir()
        self.fase()
        self.cli("record-manual", "--resultado", "ok")

    def precios(self, contenido):
        ruta = self.root / ".claude" / "precios.json"
        ruta.write_text(contenido if isinstance(contenido, str) else json.dumps(contenido),
                        encoding="utf-8")

    def test_consumo_sin_argumentos_da_una_linea_por_ticket_y_los_totales(self):
        self.cerrado()
        salida = self.cli("consumo").stdout
        self.assertIn(T, salida)
        self.assertIn("Por papel", salida)
        self.assertIn("Por modelo", salida)
        self.assertIn("2 k", salida)  # dos llamadas de 1000 de salida

    def test_consumo_de_un_ticket_va_tramo_por_tramo_y_marca_en_curso(self):
        self.abrir()
        self.cli("open-fase", "--fase", "fase_1")
        salida = self.cli("consumo", "--ticket", T).stdout
        self.assertIn("plan · reloj", salida)
        self.assertIn("fase_1 (en curso)", salida)

    def test_desde_hasta_solo_suma_ese_periodo(self):
        self.cerrado()
        hoy = datetime.now().strftime("%d-%m-%Y")
        self.assertIn("modelo-a", self.cli("consumo", "--desde", hoy, "--hasta", hoy).stdout)
        antes = self.cli("consumo", "--desde", "01-01-2000", "--hasta", "02-01-2000").stdout
        self.assertNotIn("modelo-a", antes)
        self.assertIn("sin datos", antes.lower())

    def test_fecha_mal_escrita_es_error(self):
        for args in (["--desde", "2026-12-01"], ["--desde", "02-12-2026", "--hasta",
                                                 "01-12-2026"]):
            with self.subTest(args=args):
                self.cli("consumo", *args, codigo=1)

    def test_con_precios_muestra_costo(self):
        self.abrir()
        self.precios({"modelos": {"modelo-a": {"entrada": 0, "cache_escrita": 0,
                                               "cache_leida": 0, "salida": 10}}})
        self.cli("open-fase", "--fase", "fase_1")
        self.modelo(salida=999_000)
        salida = self.cli("consumo").stdout  # 1000 del plan + 999 000 de la fase
        self.assertIn("costo", salida)
        self.assertIn("10.00", salida)

    def test_un_modelo_sin_precio_no_tiene_costo(self):
        self.cerrado()
        self.precios({"modelos": {"otro": {"entrada": 1, "cache_escrita": 1,
                                           "cache_leida": 1, "salida": 1}}})
        salida = self.cli("consumo").stdout
        self.assertNotIn("0.00", salida)

    def test_precios_mal_formados_dan_el_motivo(self):
        self.cerrado()
        for malo in ("{roto", {"modelos": {"modelo-a": {"salida": 1}}}, {"modelos": 3}):
            with self.subTest(malo=malo):
                self.precios(malo)
                salida = self.cli("consumo").stdout
                self.assertIn("precios.json", salida)
                self.assertNotIn("0.00", salida)

    def test_un_proyecto_sin_marcas_dice_sin_datos(self):
        self.assertIn("sin datos", self.cli("consumo").stdout.lower())
        harness.ticket_dir(self.root, "VIEJO-1").mkdir(parents=True)
        self.assertIn("VIEJO-1", self.cli("consumo").stdout)

    def test_consumo_no_escribe_nada(self):
        self.abrir()
        foto = lambda: {p: p.read_bytes() for p in (self.root / ".harness").rglob("*")
                        if p.is_file()}
        self.modelo()
        antes = foto()
        self.cli("consumo")
        self.cli("report")
        self.assertEqual(foto(), antes)

    def test_el_reporte_suma_por_papel_y_modelo(self):
        self.cerrado()
        salida = self.cli("report").stdout
        seccion = salida[salida.index("\nConsumo\n"):]
        self.assertIn("orquestador", seccion)
        self.assertIn("modelo-a", seccion)


class TestLoQueEncontroLaRevision(Ciclo):
    def test_un_consumo_ilegible_no_frena_el_cierre(self):
        self.abrir()
        self.fase()
        self.modelo()
        ruta = harness.ticket_dir(self.root, T) / consumo.ARCHIVO
        harness.write_json(ruta, {"tramos": {"fase_1": {}}, "llamadas": {}})
        archivo = harness.ticket_dir(self.root, T) / marcas.ARCHIVO
        archivo.unlink()
        archivo.mkdir()  # nada puede recalcular: el cierre lee lo roto
        salida = self.cli("record-manual", "--resultado", "ok")
        self.assertNotIn("Traceback", salida.stderr)
        self.cli("cierre", "--ticket", T, "--fase", "fase_1")

    def test_el_plan_aprobado_en_otra_sesion_no_queda_en_curso(self):
        self.abrir()
        self.cli("aprobar-plan", "--sin-auditar", "prueba", sesion="s2")
        self.assertNotIn("en curso", self.cli("consumo").stdout)

    def test_hallazgos_tras_cerrar_desde_la_terminal_no_dejan_tramos_abiertos(self):
        self.abrir()
        self.fase()
        self.cli("record-manual", "--resultado", "ok", sesion="")
        ruta = self.root / ".harness" / "h.json"
        harness.write_json(ruta, {"fase_id": "fase_1", "hallazgos": []})
        self.cli("record-hallazgos", "--archivo", str(ruta))
        self.assertNotIn("en curso", self.cli("consumo").stdout)

    def test_volver_a_un_ticket_terminado_no_reabre_nada(self):
        self.abrir()
        self.fase()
        self.cli("record-manual", "--resultado", "ok")
        ruta = self.root / ".harness" / "h.json"
        harness.write_json(ruta, {"fase_id": "fase_1", "hallazgos": []})
        self.cli("record-hallazgos", "--archivo", str(ruta))
        self.cli("open-ticket", "--ticket-id", T, "--nroticket", "1", "--desarrollador", "X",
                 "--fecha", "02-12-2026", "--perfil", PERFIL)
        self.assertIsNone(self.tramos()[-1])

    def test_aprobar_el_plan_no_reabre_una_fase_pausada(self):
        self.abrir()
        self.cli("open-fase", "--fase", "fase_1")
        self.cli("pausar-fase")
        self.cli("aprobar-plan", "--sin-auditar", "prueba")
        self.assertIsNone(self.tramos()[-1])

    def test_el_motivo_de_los_precios_sale_en_el_reporte_y_en_el_cierre(self):
        self.abrir()
        (self.root / ".claude" / "precios.json").write_text("{roto", encoding="utf-8")
        self.fase()
        salida = self.cli("record-manual", "--resultado", "ok").stdout
        cierre = (harness.fase_dir(self.root, T, "fase_1") / "cierre.md").read_text("utf-8")
        for texto in (salida, cierre, self.cli("report").stdout):
            self.assertIn("precios.json", texto)

    def test_resumen_lee_las_marcas_una_vez(self):
        for ticket in ("A-1", "A-2", "A-3"):
            marcas.anotar(self.root, ticket, "p", "plan", "s1", "claude")
        with mock.patch.object(consumo.marcas, "leer", wraps=marcas.leer) as leer:
            consumo.resumen(self.root)
        self.assertEqual(leer.call_count, 1)


if __name__ == "__main__":
    unittest.main()
