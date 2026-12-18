"""Cierre de fase: la hoja derivada que dice qué se encontró, corrigió y aprendió.

Corre el ciclo real por el CLI, con git, y con respuestas fijas donde iría un modelo.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
HOOKS = RAIZ / "harness" / "hooks"
sys.path.insert(0, str(HOOKS))
from lib import cierre, harness, piezas, state  # noqa: E402
import report  # noqa: E402

T = "ISR-9"
AGENTE = ".claude/agents/agent-x.md"
REGLAS = {"perfil": "demo",
          "prohibido": [{"id": "no_todo", "archivos": [".txt"], "severidad": "error",
                         "patron": r"\bTODO\b", "mensaje": "no se entrega con un TODO"}]}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / ".claude" / "agents").mkdir(parents=True)
        harness.write_json(self.root / ".claude" / "rules.json", REGLAS)
        (self.root / AGENTE).write_text("# agente\nhaz el trabajo\n", encoding="utf-8")
        self.git("init")
        self.git("config", "user.email", "t@t.t")
        self.git("config", "user.name", "t")
        (self.root / "base.txt").write_text("base\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-m", "base")

    def git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

    def cli(self, *args: str, codigo: int = 0) -> subprocess.CompletedProcess:
        resultado = subprocess.run(
            [sys.executable, str(HOOKS / "cli.py"), *args, "--project", str(self.root)],
            capture_output=True, text=True, encoding="utf-8",
            env={k: v for k, v in os.environ.items() if k != "HARNESS_STOP"})
        self.assertEqual(resultado.returncode, codigo,
                         f"cli {args[0]}: {resultado.stdout}{resultado.stderr}")
        return resultado

    def entrada(self, nombre: str, datos) -> str:
        ruta = self.root / ".harness" / "entrada" / nombre
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
        return str(ruta)

    def abrir(self, max_reintentos: int = 3, manual: bool = True) -> None:
        self.cli("open-ticket", "--ticket-id", T, "--nroticket", "9", "--desarrollador",
                 "OMAR RODRIGUEZ", "--fecha", "02-12-2026", "--perfil", "demo")
        harness.write_json(harness.ticket_dir(self.root, T) / "plan.json", {
            "ticket_id": T, "perfil": "demo",
            "fases": [{"id": "fase_1", "titulo": "Agregar el módulo",
                       "pasos": ["crear modulo.txt"], "anclajes": [],
                       "criterio_exito": "modulo.txt existe",
                       "checks_deterministas": ["no_todo"],
                       "prueba_manual": {"requerida": manual},
                       "herramientas_permitidas": ["edit"], "agente_ejecutor": "agent-x",
                       "max_reintentos": max_reintentos, "depende_de": []}]})
        self.cli("aprobar-plan", "--sin-auditar", "prueba")
        self.cli("open-fase", "--fase", "fase_1")

    def ejecutor(self, archivo: str, contenido: str) -> None:
        (self.root / archivo).write_text(contenido, encoding="utf-8")

    def veredicto(self, intento: int, aprobado: bool, razon: str = "") -> None:
        ruta = self.entrada(f"veredicto_{intento}.json", {
            "fase_id": "fase_1", "intento": intento, "aprobado": False,
            "juicio_esceptico": {"aprobado": aprobado,
                                 "razones_rechazo": [razon] if razon else [],
                                 "claims_sin_evidencia": [], "anclajes_sin_resolver": []},
            "prueba_manual": {"requerida": True, "ejecutada": False,
                              "resultado": "pendiente"}})
        self.cli("record-veredicto", "--archivo", ruta, "--modelo-esceptico", "sonnet")

    def reflector(self) -> None:
        ruta = self.entrada("propuesta.json", {"fase_id": "fase_1", "hallazgos": [{
            "senal": "el cambio llegó con un TODO", "leccion": "Resolver los TODO antes",
            "evidencia": "intento_1/checks.json", "confianza": "alta",
            "dimension": "proceso", "componente": "agente"}]})
        self.cli("record-hallazgos", "--archivo", ruta)

    def texto(self) -> str:
        return cierre.ruta(self.root, T, "fase_1").read_text(encoding="utf-8")

    def ciclo_con_tres_capas(self) -> None:
        """Intento 1 lo paran los checks; el 2, el escéptico; el 3, el humano; el 4 pasa."""
        self.abrir(max_reintentos=4)
        self.ejecutor("modulo.txt", "leer\nTODO: validar\n")
        self.cli("run-checks", codigo=1)
        self.ejecutor("modulo.txt", "leer\n")
        self.cli("run-checks")
        self.veredicto(2, False, "no valida la entrada | vacía")
        self.ejecutor("modulo.txt", "leer\nvalidar\n")
        self.ejecutor("extra.txt", "ayuda\n")
        self.cli("run-checks")
        self.veredicto(3, True)
        self.cli("record-manual", "--resultado", "fallo", "--paso", "2",
                 "--observacion", "el mensaje sale en inglés")
        self.ejecutor("modulo.txt", "leer\nvalidar\nmensaje en español\n")
        self.cli("run-checks")
        self.veredicto(4, True)


class TestCierre(Base):
    def test_no_se_escribe_mientras_la_fase_sigue_en_ciclo(self):
        self.abrir()
        self.ejecutor("modulo.txt", "leer\nTODO\n")
        salida = self.cli("run-checks", codigo=1).stdout
        self.assertNotIn("Cierre de la fase", salida)
        self.assertFalse(cierre.ruta(self.root, T, "fase_1").exists())

    def test_fase_limpia(self):
        self.abrir()
        self.ejecutor("modulo.txt", "leer\n")
        self.cli("run-checks")
        self.veredicto(1, True)
        salida = self.cli("record-manual", "--resultado", "ok").stdout
        self.assertIn("Cierre de la fase", salida)
        texto = self.texto()
        self.assertIn(f"# Cierre — {T} / fase_1 — Agregar el módulo", texto)
        self.assertIn("Estado: **aprobada** · intento 1 de 3", texto)
        self.assertIn("Ningún fallo registrado", texto)
        self.assertIn("Nada que corregir.", texto)
        self.assertIn("todavía no registró hallazgos", texto)
        self.assertIn("Corrió con: agent-x sin versión · rules.json sin versión", texto)

    def test_dice_quien_atrapo_cada_fallo_y_que_cambio(self):
        self.ciclo_con_tres_capas()
        self.cli("record-manual", "--resultado", "ok")
        texto = self.texto()
        self.assertIn("Estado: **aprobada** · intento 4 de 4", texto)
        self.assertIn("| 1 | checks (no_todo) |", texto)
        # La barra de la razón se escapa: la tabla no se rompe y la cita sigue siendo la misma.
        self.assertIn("| 2 | escéptico (sonnet) | no valida la entrada \\| vacía |", texto)
        self.assertIn("| 3 | humano, en la prueba manual (paso 2) | el mensaje sale en inglés |",
                      texto)
        self.assertIn("**Intento 2**, tras el fallo del intento 1:", texto)
        self.assertIn("  - cambió: `modulo.txt`", texto)
        self.assertIn("  - nuevo: `extra.txt`", texto)

        d = cierre.datos(self.root, T, "fase_1")
        self.assertEqual([e["origen"] for e in d["encontrado"]],
                         ["check", "esceptico", "humano"])
        self.assertEqual(d["corregido"][1]["archivos"],
                         {"nuevos": ["extra.txt"], "cambiados": ["modulo.txt"], "quitados": []})

    def test_cada_fallo_queda_con_lo_que_cambio_el_intento_siguiente(self):
        self.ciclo_con_tres_capas()
        fallos = state.leer_fase(self.root, T, "fase_1")["historial_fallos"]
        self.assertEqual([f["correccion_aplicada"] for f in fallos],
                         ["cambió: modulo.txt",
                          "cambió: modulo.txt; nuevo: extra.txt",
                          "cambió: modulo.txt"])

    def test_el_fallo_sin_intento_siguiente_queda_sin_correccion(self):
        self.abrir()
        self.ejecutor("modulo.txt", "leer\nTODO\n")
        self.cli("run-checks", codigo=1)
        fallos = state.leer_fase(self.root, T, "fase_1")["historial_fallos"]
        self.assertEqual([f["correccion_aplicada"] for f in fallos], [""])

    def test_fase_escalada(self):
        self.abrir(max_reintentos=1)
        self.ejecutor("modulo.txt", "leer\nTODO\n")
        salida = self.cli("run-checks", codigo=1).stdout
        self.assertIn("Cierre de la fase", salida)
        texto = self.texto()
        self.assertIn("Estado: **escalado** · intento 1 de 1", texto)
        self.assertIn("sin corrección registrada. La fase escaló sin otro intento.", texto)

    def test_fase_reabierta_tras_escalar(self):
        self.abrir(max_reintentos=1)
        self.ejecutor("modulo.txt", "leer\nTODO\n")
        self.cli("run-checks", codigo=1)
        self.cli("reabrir-fase", "--motivo", "el TODO era de otra tarea: quítalo")
        texto = self.texto()
        self.assertIn("Estado: **en_correccion (fase sin cerrar)** · intento 2 de 2 · "
                      "1 reapertura(s)", texto)
        self.assertIn("- Reabierta por el humano para el intento 2: el TODO era de otra "
                      "tarea: quítalo", texto)
        self.assertNotIn("La fase escaló sin otro intento.", texto)

    def test_fase_sin_prueba_manual_se_cierra_con_el_veredicto(self):
        self.abrir(manual=False)
        self.ejecutor("modulo.txt", "leer\n")
        self.cli("run-checks")
        ruta = self.entrada("v.json", {
            "fase_id": "fase_1", "intento": 1, "aprobado": True,
            "juicio_esceptico": {"aprobado": True, "razones_rechazo": [],
                                 "claims_sin_evidencia": [], "anclajes_sin_resolver": []},
            "prueba_manual": {"requerida": False, "ejecutada": False, "resultado": "na"}})
        salida = self.cli("record-veredicto", "--archivo", ruta).stdout
        self.assertIn("Cierre de la fase", salida)
        self.assertIn("Estado: **aprobada**", self.texto())

    def test_aprendido_sigue_a_los_hallazgos_y_a_la_pieza(self):
        self.ciclo_con_tres_capas()
        self.cli("record-manual", "--resultado", "ok")
        self.reflector()
        ref = f"{T}/fase_1/h1"
        self.assertIn(f"`{ref}` · propuesto · reflector · proceso → agente — "
                      "Resolver los TODO antes", self.texto())

        self.cli("resolver-hallazgo", "--id", ref, "--decision", "ok")
        self.assertIn("pieza: sin implementar", self.texto())

        (self.root / AGENTE).write_text("# agente\nresuelve los TODO\n", encoding="utf-8")
        self.cli("hallazgo-hecho", "--id", ref, "--nota", "regla de TODO", "--pieza", AGENTE)
        texto = self.texto()
        self.assertIn("pieza: implementada", texto)
        self.assertIn("Versiones nuevas por lecciones de esta fase:", texto)
        self.assertIn(f"`{AGENTE}` → v1 ·", texto)
        self.assertIn(f"{ref} — regla de TODO", texto)

    def test_propuesta_vacia_del_reflector(self):
        self.abrir()
        self.ejecutor("modulo.txt", "leer\n")
        self.cli("run-checks")
        self.veredicto(1, True)
        self.cli("record-manual", "--resultado", "ok")
        self.cli("record-hallazgos", "--archivo",
                 self.entrada("vacia.json", {"fase_id": "fase_1", "hallazgos": []}))
        self.assertIn("no encontró lecciones que guardar", self.texto())

    def test_comando_cierre(self):
        self.abrir()
        self.ejecutor("modulo.txt", "leer\nTODO\n")
        self.cli("run-checks", codigo=1)
        salida = self.cli("cierre").stdout
        self.assertIn("en_correccion (fase sin cerrar)", salida)
        self.assertIn("Todavía no hay un intento posterior.", salida)
        self.assertIn("Cierre escrito en", salida)
        self.assertIn("| 1 | checks (no_todo) |",
                      self.cli("cierre", "--ticket", T, "--fase", "fase_1").stdout)

    def test_comando_cierre_rechaza(self):
        self.abrir()
        casos = ((["--ticket", T], "van juntos"),
                 (["--ticket", T, "--fase", "fase_7"], "no se ha abierto"),
                 (["--ticket", "mal id", "--fase", "fase_1"], "no es un id"))
        for args, esperado in casos:
            with self.subTest(args=args):
                self.assertIn(esperado, self.cli("cierre", *args, codigo=1).stderr)

    def test_datos_rotos_no_detienen_el_cierre(self):
        self.ciclo_con_tres_capas()
        self.cli("record-manual", "--resultado", "ok")
        carpeta = harness.fase_dir(self.root, T, "fase_1")
        (carpeta / "intento_1" / "checks.json").write_text("{roto", encoding="utf-8")
        (carpeta / "hallazgos.json").write_text("[]", encoding="utf-8")
        (carpeta / "intento_2" / piezas.ARCHIVO).unlink()
        texto = self.cli("cierre").stdout
        self.assertIn("| 1 | checks |", texto)
        self.assertIn("sin huella con qué comparar", texto)
        self.assertIn("todavía no registró hallazgos", texto)

    def test_el_cierre_no_cuenta_como_cambio_de_la_fase(self):
        self.abrir()
        self.ejecutor("modulo.txt", "leer\n")
        self.cli("run-checks")
        self.cli("cierre")
        self.cli("registrar-pieza", "--pieza", AGENTE, "--nota", "inicial")
        self.veredicto(1, True)  # rechazaría si el código hubiera cambiado tras run-checks
        self.assertEqual(state.leer_fase(self.root, T, "fase_1")["estado"], "esperando_humano")


class TestFotoPorIntento(Base):
    def test_run_checks_guarda_con_que_piezas_corrio(self):
        self.cli("registrar-pieza", "--pieza", AGENTE, "--nota", "inicial")
        self.abrir()
        self.ejecutor("modulo.txt", "leer\nTODO\n")
        self.cli("run-checks", codigo=1)
        foto = harness.read_json(
            harness.intento_dir(self.root, T, "fase_1", 1) / piezas.ARCHIVO)
        self.assertEqual((foto["agente"]["nombre"], foto["agente"]["version"],
                          foto["agente"]["registrada"]), ("agent-x", 1, True))

    def test_el_cierre_dice_si_las_piezas_cambiaron_entre_intentos(self):
        self.cli("registrar-pieza", "--pieza", AGENTE, "--nota", "inicial")
        self.abrir()
        self.ejecutor("modulo.txt", "leer\nTODO\n")
        self.cli("run-checks", codigo=1)
        (self.root / AGENTE).write_text("# agente\nsin TODO\n", encoding="utf-8")
        self.cli("registrar-pieza", "--pieza", AGENTE, "--nota", "sin TODO")
        self.ejecutor("modulo.txt", "leer\n")
        self.cli("run-checks")
        texto = self.cli("cierre").stdout
        self.assertIn("Las piezas cambiaron entre intentos:", texto)
        self.assertIn("- intento 1: agent-x v1 ·", texto)
        self.assertIn("- intento 2: agent-x v2 ·", texto)


class TestEnsayos(Base):
    """Lo que el ejecutor corrige ensayando no gasta intento, pero ocurrió: queda en
    `ensayos.json` para el reflector, en el cierre y en el reporte."""

    def ensayar_corregir_y_entregar(self) -> None:
        self.abrir()
        self.ejecutor("modulo.txt", "leer\nTODO: validar\n")
        self.cli("run-checks", "--ensayo", codigo=1)
        self.ejecutor("modulo.txt", "leer\n")
        self.cli("run-checks", "--ensayo")
        self.cli("run-checks")
        self.veredicto(1, True)
        self.cli("record-manual", "--resultado", "ok")

    def test_cada_ensayo_queda_guardado_no_solo_el_ultimo(self):
        self.ensayar_corregir_y_entregar()
        intento = harness.intento_dir(self.root, T, "fase_1", 1)
        guardado = harness.read_json(intento / "ensayos.json")
        self.assertEqual([(e["numero"], e["resultado"]) for e in guardado["ensayos"]],
                         [(1, "fallo"), (2, "ok")])
        self.assertEqual([c["id"] for c in guardado["ensayos"][0]["checks"]], ["no_todo"])
        self.assertEqual(harness.read_json(intento / "ensayo.json")["numero"], 2)

    def test_el_cierre_dice_lo_que_se_corrigio_ensayando(self):
        self.ensayar_corregir_y_entregar()
        texto = self.texto()
        self.assertNotIn("Ningún fallo registrado", texto)
        self.assertIn("Ningún intento rechazado", texto)
        self.assertIn("Atrapado ensayando, sin gastar intento", texto)
        self.assertRegex(texto, r"\| 1 \| 1 \| no_todo \| .*TODO.* \| corregido \|")
        d = cierre.datos(self.root, T, "fase_1")
        self.assertEqual([(e["intento"], e["id"], e["ensayos"], e["entrega"])
                          for e in d["ensayando"]], [(1, "no_todo", [1], "corregido")])
        self.assertEqual(d["encontrado"], [])

    def test_lo_que_el_ensayo_aviso_y_se_entrego_igual(self):
        self.abrir()
        self.ejecutor("modulo.txt", "leer\nTODO\n")
        self.cli("run-checks", "--ensayo", codigo=1)
        self.cli("run-checks", codigo=1)
        self.ejecutor("modulo.txt", "leer\n")
        self.cli("run-checks")
        self.veredicto(2, True)
        self.cli("record-manual", "--resultado", "ok")
        texto = self.texto()
        self.assertIn("| 1 | checks (no_todo) |", texto)
        self.assertRegex(texto, r"\| 1 \| 1 \| no_todo \| .* \| volvió a fallar \|")

    def test_con_ensayos_limpios_el_cierre_no_cambia(self):
        self.abrir()
        self.ejecutor("modulo.txt", "leer\n")
        self.cli("run-checks", "--ensayo")
        self.cli("run-checks")
        self.veredicto(1, True)
        self.cli("record-manual", "--resultado", "ok")
        texto = self.texto()
        self.assertIn("Ningún fallo registrado", texto)
        self.assertNotIn("ensayando", texto)

    def test_el_reporte_cuenta_lo_corregido_ensayando(self):
        self.ensayar_corregir_y_entregar()
        datos = report.agregar(self.root)
        self.assertEqual(datos["fases"]["corregido_ensayando"], {"no_todo": 1})
        self.assertEqual(datos["fases"]["origen_de_fallos"], {})
        self.assertEqual(datos["piezas"]["por_version_del_agente"], {
            "agent-x sin versión": {"intentos": 1, "fallos": {}, "ensayando": 1}})
        texto = report.render(datos)
        self.assertIn("  Corregido ensayando (no gastó intento): no_todo 1×", texto)
        self.assertIn("    agent-x sin versión: 1 intento(s) — sin fallos · "
                      "corregido ensayando: 1", texto)


class TestReporte(Base):
    def test_fallos_por_version_del_agente(self):
        self.cli("registrar-pieza", "--pieza", AGENTE, "--nota", "inicial")
        self.abrir()
        self.ejecutor("modulo.txt", "leer\nTODO\n")
        self.cli("run-checks", codigo=1)
        (self.root / AGENTE).write_text("# agente\nsin TODO\n", encoding="utf-8")
        self.cli("registrar-pieza", "--pieza", AGENTE, "--nota", "sin TODO")
        self.ejecutor("modulo.txt", "leer\n")
        self.cli("run-checks")

        datos = report.agregar(self.root)["piezas"]
        self.assertEqual(datos["por_version_del_agente"], {
            "agent-x v1": {"intentos": 1, "fallos": {"check": 1}, "ensayando": 0},
            "agent-x v2": {"intentos": 1, "fallos": {}, "ensayando": 0}})
        self.assertEqual([(p["ruta"], p["etiqueta"]) for p in datos["actuales"]],
                         [(AGENTE, "v2")])

        texto = self.cli("report").stdout
        seccion = texto.split("\nPiezas\n", 1)[1]
        self.assertIn(f"    {AGENTE}: v2", seccion)
        self.assertIn("    agent-x v1: 1 intento(s) — fallos: check 1×", seccion)
        self.assertIn("    agent-x v2: 1 intento(s) — sin fallos", seccion)

    def test_sin_piezas_la_seccion_dice_que_no_hay_datos(self):
        texto = report.render(report.agregar(self.root))
        self.assertIn("Sin datos todavía.", texto.split("\nPiezas\n", 1)[1])


if __name__ == "__main__":
    unittest.main()
