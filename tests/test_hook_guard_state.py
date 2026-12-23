"""Hooks que convierten en mecanismo lo que antes solo pedía el prompt.

`guard_state.py` (PreToolUse) no deja editar a mano el estado que escribe el CLI, ni
correr por cuenta propia una decisión que es del humano. `human_mark.py`
(UserPromptSubmit) anota qué comando tecleó el humano en este turno.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
GUARDIA = RAIZ / "harness" / "hooks" / "guard_state.py"
MARCA = RAIZ / "harness" / "hooks" / "human_mark.py"
sys.path.insert(0, str(RAIZ / "harness" / "hooks"))
from lib import harness  # noqa: E402

CLI = 'python "$HOME/.claude/hooks/cli.py"'
T = "T-1"


def lanzar(script: Path, payload, entorno: dict | None = None) -> subprocess.CompletedProcess:
    texto = payload if isinstance(payload, str) else json.dumps(payload)
    limpio = {k: v for k, v in os.environ.items() if k != "HARNESS_MARCA_HUMANA"}
    return subprocess.run([sys.executable, str(script)], input=texto, capture_output=True,
                          text=True, encoding="utf-8", env={**limpio, **(entorno or {})})


class ConProyecto(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.ticket = harness.ticket_dir(self.root, T)
        self.fase = self.ticket / "fase_1"
        self.intento = self.fase / "intento_1"
        self.intento.mkdir(parents=True)
        harness.write_current(self.root, T, "fase_1")
        self.poner_fase(["read", "edit"], "en_ejecucion")
        (self.root / "codigo.txt").write_text("uno\n", encoding="utf-8")

    def poner_fase(self, herramientas: list, estado: str) -> None:
        harness.write_json(self.ticket / "plan.json", {
            "ticket_id": T, "perfil": "p",
            "fases": [{"id": "fase_1", "herramientas_permitidas": herramientas}]})
        harness.write_json(self.fase / "fase_state.json", {"estado": estado})

    def editar(self, ruta: Path, herramienta: str = "Edit",
               campo: str = "file_path") -> subprocess.CompletedProcess:
        return lanzar(GUARDIA, {"session_id": "s1", "cwd": str(self.root),
                                "hook_event_name": "PreToolUse", "tool_name": herramienta,
                                "tool_input": {campo: str(ruta)}})

    def bash(self, comando: str, sesion: str = "s1", cwd: Path | None = None,
             herramienta: str = "Bash", entorno: dict | None = None):
        return lanzar(GUARDIA, {"session_id": sesion, "cwd": str(cwd or self.root),
                                "hook_event_name": "PreToolUse", "tool_name": herramienta,
                                "tool_input": {"command": comando}}, entorno)

    def humano_escribe(self, texto: str, sesion: str = "s1", cwd: Path | None = None):
        return lanzar(MARCA, {"session_id": sesion, "cwd": str(cwd or self.root),
                              "hook_event_name": "UserPromptSubmit", "prompt": texto})

    def marca(self) -> dict | None:
        archivo = self.root / ".harness" / "humano.json"
        return harness.read_json(archivo) if archivo.is_file() else None

    def assertBloquea(self, resultado, *fragmentos: str) -> None:
        self.assertEqual(resultado.returncode, 2, resultado.stdout + resultado.stderr)
        self.assertIn("HARNESS", resultado.stderr)
        for fragmento in fragmentos:
            self.assertIn(fragmento, resultado.stderr)

    def assertDejaPasar(self, resultado) -> None:
        self.assertEqual((resultado.returncode, resultado.stdout, resultado.stderr),
                         (0, "", ""))


class TestElEstadoLoEscribeSoloElCli(ConProyecto):
    def test_no_se_edita_a_mano_el_estado_de_la_fase(self):
        self.assertBloquea(self.editar(self.fase / "fase_state.json"),
                           "fase_state.json", "solo el CLI")

    def test_ningun_archivo_de_estado_se_edita_a_mano(self):
        for ruta in (self.root / ".harness" / "current.json",
                     self.root / ".harness" / "humano.json",
                     self.ticket / "ticket_context.json",
                     self.ticket / "plan_aprobado.json",
                     self.ticket / "auditoria_plan.json",
                     self.fase / "base.json", self.fase / "hallazgos.json",
                     self.fase / "base_sucios" / "src" / "x.cs",
                     self.intento / "checks.json", self.intento / "veredicto.json",
                     self.intento / "cambio.diff", self.intento / "piezas.json",
                     self.intento / "ensayo.json", self.intento / "ensayos.json",
                     self.intento / "probador.json"):
            with self.subTest(archivo=ruta.name):
                self.assertBloquea(self.editar(ruta))

    def test_las_marcas_y_el_consumo_tampoco(self):
        for nombre in ("marcas.jsonl", "consumo.json"):
            with self.subTest(nombre=nombre):
                self.assertBloquea(self.editar(self.ticket / nombre), nombre)

    def test_vale_para_cada_herramienta_que_escribe(self):
        ruta = self.intento / "veredicto.json"
        for herramienta in ("Write", "MultiEdit"):
            with self.subTest(herramienta=herramienta):
                self.assertBloquea(self.editar(ruta, herramienta))
        self.assertBloquea(self.editar(ruta, "NotebookEdit", "notebook_path"))

    def test_los_archivos_de_trabajo_del_ciclo_si_se_escriben(self):
        for ruta in (self.ticket / "ticket.md", self.ticket / "plan.md",
                     self.ticket / "plan.json", self.ticket / "auditoria_entrada.json",
                     self.fase / "propuesta_hallazgos.json",
                     self.intento / "resultado.md", self.intento / "veredicto_entrada.json",
                     self.intento / "probador_entrada.json",
                     self.intento / "prueba_asistida.md"):
            with self.subTest(archivo=ruta.name):
                self.assertDejaPasar(self.editar(ruta))

    def test_el_requerimiento_no_se_cambia_con_el_plan_ya_aprobado(self):
        harness.write_json(self.ticket / "plan_aprobado.json", {"aprobaciones": []})
        self.assertBloquea(self.editar(self.ticket / "ticket.md"), "ticket.md")

    def test_los_ajustes_del_proyecto_tampoco_se_editan_a_mano(self):
        self.assertBloquea(self.editar(self.root / ".claude" / "ajustes.json"),
                           "ajustes.json", "/harness-ajustes")

    def test_la_biblioteca_de_lecciones_tampoco_se_edita_a_mano(self):
        self.assertBloquea(self.editar(self.root / ".claude" / "biblioteca" / "INDEX.md"),
                           "biblioteca")

    def test_un_archivo_con_el_mismo_nombre_fuera_de_harness_no_se_toca(self):
        self.assertDejaPasar(self.editar(self.root / "src" / "checks.json"))

    def test_el_codigo_del_proyecto_se_edita_como_siempre(self):
        self.assertDejaPasar(self.editar(self.root / "codigo.txt"))

    def test_una_entrada_que_no_se_entiende_no_bloquea(self):
        for entrada in ("no es json", "[]", json.dumps({"tool_name": "Edit"}),
                        json.dumps({"tool_name": "Edit", "tool_input": "x"})):
            with self.subTest(entrada=entrada[:12]):
                self.assertDejaPasar(lanzar(GUARDIA, entrada))


class TestFaseDeSoloLectura(ConProyecto):
    """`herramientas_permitidas` deja de ser un dato que nadie aplica."""

    def test_una_fase_sin_edit_no_modifica_archivos_del_proyecto(self):
        self.poner_fase(["read"], "en_ejecucion")
        self.assertBloquea(self.editar(self.root / "codigo.txt"),
                           "fase_1", "herramientas_permitidas")

    def test_tampoco_mientras_se_corrige(self):
        self.poner_fase(["read", "bash"], "en_correccion")
        self.assertBloquea(self.editar(self.root / "codigo.txt", "Write"))

    def test_sus_archivos_de_trabajo_en_harness_si_se_escriben(self):
        self.poner_fase(["read"], "en_ejecucion")
        self.assertDejaPasar(self.editar(self.intento / "resultado.md", "Write"))

    def test_edit_se_reconoce_sin_importar_mayusculas(self):
        self.poner_fase(["Read", "Edit"], "en_ejecucion")
        self.assertDejaPasar(self.editar(self.root / "codigo.txt"))

    def test_fuera_de_la_ejecucion_no_aplica(self):
        for estado in ("pausada", "en_verificacion", "esperando_humano", "aprobada"):
            with self.subTest(estado=estado):
                self.poner_fase(["read"], estado)
                self.assertDejaPasar(self.editar(self.root / "codigo.txt"))

    def test_sin_fase_activa_no_aplica(self):
        self.poner_fase(["read"], "en_ejecucion")
        harness.write_current(self.root, T, None)
        self.assertDejaPasar(self.editar(self.root / "codigo.txt"))

    def test_un_archivo_de_otro_proyecto_no_es_de_esta_fase(self):
        self.poner_fase(["read"], "en_ejecucion")
        with tempfile.TemporaryDirectory() as otro:
            self.assertDejaPasar(self.editar(Path(otro) / "codigo.txt"))


class TestLaMarcaDelHumano(ConProyecto):
    def test_anota_el_comando_que_tecleo_el_humano(self):
        self.assertDejaPasar(self.humano_escribe("/plan-ok"))
        marca = self.marca()
        self.assertEqual((marca["sesion"], marca["comando"], marca["argumentos"]),
                         ("s1", "plan-ok", ""))

    def test_guarda_los_argumentos_tal_cual(self):
        self.humano_escribe("/plan-ok sin-auditar el auditor no responde ")
        self.assertEqual(self.marca()["argumentos"], "sin-auditar el auditor no responde")

    def test_un_mensaje_que_no_es_un_comando_borra_la_marca_anterior(self):
        self.humano_escribe("/plan-ok")
        self.humano_escribe("sí, dale")
        self.assertIsNone(self.marca()["comando"])

    def test_una_barra_a_mitad_del_mensaje_no_es_un_comando(self):
        self.humano_escribe("corre /plan-ok por mí")
        self.assertIsNone(self.marca()["comando"])

    def test_desde_una_subcarpeta_la_marca_queda_en_el_proyecto(self):
        sub = self.root / "src" / "api"
        sub.mkdir(parents=True)
        self.humano_escribe("/fase-ok", cwd=sub)
        self.assertEqual(self.marca()["comando"], "fase-ok")
        self.assertFalse((sub / ".harness").exists())

    def test_fuera_de_un_proyecto_del_harness_no_escribe_nada(self):
        with tempfile.TemporaryDirectory() as otro:
            self.assertDejaPasar(self.humano_escribe("/plan-ok", cwd=Path(otro)))
            self.assertEqual(list(Path(otro).iterdir()), [])

    def test_una_entrada_que_no_se_entiende_no_estorba(self):
        for entrada in ("no es json", "[]", json.dumps({"prompt": 3, "cwd": str(self.root)})):
            with self.subTest(entrada=entrada[:12]):
                self.assertDejaPasar(lanzar(MARCA, entrada))


class TestLasDecisionesDelHumano(ConProyecto):
    def test_el_agente_no_aprueba_el_plan_por_su_cuenta(self):
        self.assertBloquea(self.bash(f"{CLI} aprobar-plan"), "aprobar-plan", "/plan-ok")

    def test_si_el_humano_tecleo_plan_ok_se_aprueba(self):
        self.humano_escribe("/plan-ok")
        self.assertDejaPasar(self.bash(f"{CLI} aprobar-plan"))

    def test_la_marca_de_otra_sesion_no_vale(self):
        self.humano_escribe("/plan-ok", sesion="otra")
        self.assertBloquea(self.bash(f"{CLI} aprobar-plan"))

    def test_la_marca_no_sobrevive_al_siguiente_mensaje(self):
        self.humano_escribe("/plan-ok")
        self.humano_escribe("espera, antes explícame la fase 2")
        self.assertBloquea(self.bash(f"{CLI} aprobar-plan"))

    def test_la_marca_de_un_comando_no_sirve_para_otro(self):
        self.humano_escribe("/fase-ok")
        self.assertBloquea(self.bash(f"{CLI} aprobar-plan"))

    def test_aprobar_sin_auditar_exige_que_el_humano_lo_haya_escrito(self):
        self.humano_escribe("/plan-ok")
        self.assertBloquea(self.bash(f'{CLI} aprobar-plan --sin-auditar "no hace falta"'),
                           "sin-auditar")
        self.humano_escribe("/plan-ok sin-auditar el auditor no responde")
        self.assertDejaPasar(
            self.bash(f'{CLI} aprobar-plan --sin-auditar "el auditor no responde"'))

    def test_la_prueba_manual_ok_la_da_el_humano_y_el_fallo_lo_registra_cualquiera(self):
        self.assertBloquea(self.bash(f"{CLI} record-manual --resultado ok"), "/fase-ok")
        self.assertDejaPasar(self.bash(
            f'{CLI} record-manual --resultado fallo --paso 2 --observacion "no guardó"'))
        self.humano_escribe("/fase-ok")
        self.assertDejaPasar(self.bash(f"{CLI} record-manual --resultado ok"))

    def test_seguir_sin_verificar_lo_decide_el_humano(self):
        self.assertDejaPasar(self.bash(f"{CLI} run-checks"))
        comando = f'{CLI} run-checks --aceptar-sin-verificar "no hay dotnet aquí"'
        self.assertBloquea(self.bash(comando), "/fase-sin-verificar")
        self.humano_escribe("/fase-sin-verificar no hay dotnet aquí")
        self.assertDejaPasar(self.bash(comando))

    def test_reabrir_una_fase_escalada_lo_decide_el_humano(self):
        comando = f'{CLI} reabrir-fase --motivo "el criterio estaba mal leído"'
        self.assertBloquea(self.bash(comando), "/fase-reabrir")
        self.humano_escribe("/fase-reabrir el criterio estaba mal leído")
        self.assertDejaPasar(self.bash(comando))

    def test_cuantos_intentos_mas_lo_dice_el_humano(self):
        self.humano_escribe("/fase-reabrir el criterio estaba mal leído")
        con_mas = f'{CLI} reabrir-fase --motivo "el criterio estaba mal leído" --intentos 5'
        self.assertBloquea(self.bash(con_mas), "--intentos")
        self.humano_escribe("/fase-reabrir el criterio estaba mal leído --intentos 5")
        self.assertDejaPasar(self.bash(con_mas))

    def test_ver_los_ajustes_no_necesita_marca(self):
        self.assertDejaPasar(self.bash(f"{CLI} ajustes"))
        self.assertDejaPasar(self.bash(f'{CLI} ajustes --project="{self.root}"'))
        self.assertDejaPasar(self.bash(f"{CLI} modelo-agente auditor"))

    def test_cambiar_los_ajustes_lo_decide_el_humano(self):
        self.assertBloquea(self.bash(f"{CLI} ajustes ensayos=9"), "/harness-ajustes")
        self.humano_escribe("/harness-ajustes ensayos=5 esceptico=opus")
        self.assertDejaPasar(self.bash(f"{CLI} ajustes ensayos=5 esceptico=opus"))
        self.assertDejaPasar(self.bash(f"{CLI} ajustes esceptico=opus"))

    def test_solo_valen_los_valores_que_el_humano_tecleo(self):
        self.humano_escribe("/harness-ajustes ensayos=5")
        self.assertBloquea(self.bash(f"{CLI} ajustes ensayos=9"), "ensayos=9")
        self.assertBloquea(self.bash(f"{CLI} ajustes ensayos=5 esceptico=haiku"),
                           "esceptico=haiku")
        self.assertBloquea(self.bash(f"{CLI} ajustes ensayos=50"), "ensayos=50")

    def test_disfrazar_el_valor_no_lo_cuela(self):
        self.humano_escribe("/harness-ajustes ensayos=5")
        for disfraz in ('"ensayos"=9', "ensa''yos=9", "ensayos\\=9", "'ensayos=9'",
                        "--res", "ensayos=5 --restablecer"):
            with self.subTest(disfraz=disfraz):
                self.assertBloquea(self.bash(f"{CLI} ajustes {disfraz}"))
        self.assertDejaPasar(self.bash(f'{CLI} ajustes "ensayos=5"'))
        self.assertDejaPasar(self.bash(f"{CLI} ajustes 2>&1"))

    def test_restablecer_los_ajustes_exige_que_el_humano_lo_haya_escrito(self):
        self.humano_escribe("/harness-ajustes ensayos=5")
        self.assertBloquea(self.bash(f"{CLI} ajustes --restablecer"), "--restablecer")
        self.humano_escribe("/harness-ajustes --restablecer")
        self.assertDejaPasar(self.bash(f"{CLI} ajustes --restablecer"))

    def test_las_decisiones_sobre_la_biblioteca_son_del_humano(self):
        casos = (("resolver-hallazgo --decision ok --id h1", "hallazgo-ok"),
                 ("resolver-hallazgo --decision no --id h1 --motivo x", "hallazgo-no"),
                 ("resolver-hallazgo --decision editar --id h1", "hallazgo-editar"),
                 ("resolver-curacion --decision ok --id c1", "curacion-ok"),
                 ("resolver-curacion --decision no --id c1 --motivo x", "curacion-no"),
                 ('hallazgo --texto "siempre releer"', "hallazgo"),
                 ("hallazgo-hecho --id T-1/fase_1/h1", "hallazgo-hecho"))
        for subcomando, comando in casos:
            with self.subTest(subcomando=subcomando):
                self.humano_escribe("sigue")
                self.assertBloquea(self.bash(f"{CLI} {subcomando}"), f"/{comando}")
                self.humano_escribe(f"/{comando} h1")
                self.assertDejaPasar(self.bash(f"{CLI} {subcomando}"))

    def test_aprobar_un_hallazgo_no_sirve_para_rechazar_otro(self):
        self.humano_escribe("/hallazgo-ok h1")
        self.assertBloquea(self.bash(f"{CLI} resolver-hallazgo --decision no --id h2"))

    def test_el_resto_del_ciclo_no_necesita_marca(self):
        for subcomando in ("open-fase --fase fase_1", "run-checks", "resumen-plan",
                           "record-veredicto --archivo x.json", "hallazgos-pendientes",
                           "record-hallazgos --archivo x.json", "record-auditoria --archivo x",
                           "pausar-fase", "doctor"):
            with self.subTest(subcomando=subcomando):
                self.assertDejaPasar(self.bash(f"{CLI} {subcomando}"))

    def test_encadenar_comandos_no_esconde_la_decision(self):
        self.assertBloquea(self.bash(f"{CLI} resumen-plan && {CLI} aprobar-plan"))

    def test_vale_tambien_desde_powershell(self):
        self.assertBloquea(self.bash(f"{CLI} aprobar-plan", herramienta="PowerShell"))

    def test_el_proyecto_puede_venir_en_el_comando(self):
        with tempfile.TemporaryDirectory() as otro:
            comando = f'{CLI} aprobar-plan --project "{self.root}"'
            self.assertBloquea(self.bash(comando, cwd=Path(otro)))
            self.assertDejaPasar(self.bash(f"{CLI} aprobar-plan", cwd=Path(otro)))

    def test_el_humano_puede_apagar_la_marca_desde_su_entorno(self):
        # Salida de emergencia: la variable la fija el humano antes de abrir la sesión;
        # el agente no puede cambiar el entorno con el que corre un hook.
        apagada = {"HARNESS_MARCA_HUMANA": "off"}
        self.assertDejaPasar(self.bash(f"{CLI} aprobar-plan", entorno=apagada))
        self.assertBloquea(self.bash("echo x > .harness/humano.json", entorno=apagada))


class TestEscribirElEstadoDesdeLaTerminal(ConProyecto):
    def test_redirigir_una_salida_sobre_el_estado_se_bloquea(self):
        self.assertBloquea(self.bash(
            """echo '{"estado": "aprobada"}' > .harness/tickets/T-1/fase_1/fase_state.json"""),
            "fase_state.json")

    def test_tampoco_con_otras_formas_de_escribir(self):
        for comando in (
                "sed -i 's/false/true/' .harness/tickets/T-1/fase_1/intento_1/veredicto.json",
                "rm .harness/tickets/T-1/plan_aprobado.json",
                "mv /tmp/x.json .harness/tickets/T-1/fase_1/intento_1/checks.json",
                'python -c "import pathlib; pathlib.Path(\'.harness/humano.json\')'
                '.write_text(\'{}\')"',
                "Set-Content .harness/current.json '{}'",
                "cat x | tee .harness/tickets/T-1/auditoria_plan.json"):
            with self.subTest(comando=comando[:30]):
                self.assertBloquea(self.bash(comando))

    def test_los_ajustes_no_se_pisan_desde_la_terminal(self):
        self.assertBloquea(self.bash('echo "{}" > .claude/ajustes.json'), "ajustes.json")
        self.assertDejaPasar(self.bash("cat .claude/ajustes.json"))

    def test_leer_el_estado_no_se_bloquea(self):
        for comando in ("cat .harness/tickets/T-1/fase_1/fase_state.json",
                        "cat .harness/tickets/T-1/fase_1/intento_1/checks.json 2>/dev/null",
                        "python -m json.tool .harness/current.json 2>&1 | head -5",
                        "git diff > .harness/tickets/T-1/fase_1/intento_1/mi_diff.txt",
                        "ls .harness/tickets/T-1 > lista.txt"):
            with self.subTest(comando=comando[:30]):
                self.assertDejaPasar(self.bash(comando))

    def test_nombrar_un_archivo_de_estado_no_es_escribirlo(self):
        # Casos reales de la prueba con Lonja: un script que solo leía el estado, y otro
        # que escribía un documento y nombraba esos archivos en el texto.
        for comando in (
                "python -c \"import json; print(json.load(open("
                "'.harness/tickets/T-1/auditoria_plan.json'))['rondas'])\"",
                "python -c \"print(open('.harness/tickets/T-1/fase_1/intento_1/checks.json',"
                " encoding='utf-8').read())\"",
                "cat .harness/tickets/T-1/fase_1/intento_1/checks.json > copia.json",
                "cat .harness/tickets/T-1/fase_1/intento_1/checks.json | tee /tmp/copia.json",
                "grep -c fallo .harness/tickets/T-1/fase_1/intento_1/checks.json; rm -f x.txt",
                "Get-Content .harness/current.json | Out-File copia.json",
                "python - <<'EOF'\nfrom pathlib import Path\n"
                "Path('docs/bitacora.md').write_text('El estado del ticket: ver "
                ".harness/tickets/T-1/auditoria_plan.json y checks.json, y la biblioteca',"
                " encoding='utf-8')\nEOF",
                "cat > docs/nota.md <<'EOF'\nEl estado del ticket quedó en "
                ".harness/tickets/T-1/fase_1/fase_state.json\nEOF",
                'echo "rm borra; el veredicto del intento está en '
                '.harness/tickets/T-1/fase_1/intento_1/veredicto.json" >> docs/nota.md',
                "cat .harness/tickets/T-1/fase_1/intento_1/checks.json > /tmp/checks.json",
                "rm -f tmp_*.txt; ls .harness/tickets/T-1/fase_1/intento_1",
                "python -c \"import json; d = json.load(open('.harness/current.json'));"
                " json.dump(d, open('copia.json', 'w'))\"",
                "for f in a b; do echo $f > $f.txt; done; cat .harness/current.json",
                "Get-Content .harness\\tickets\\T-1\\fase_1\\fase_state.json"
                " | Select-Object -First 5",
                "sed -i 's/a/b/' docs/nota.md && cat .harness/current.json",
                "echo listo > .harness/tickets/T-1/fase_1/intento_1/notas.md"):
            with self.subTest(comando=comando[:40]):
                self.assertDejaPasar(self.bash(comando))

    def test_escribir_el_estado_se_bloquea_aunque_venga_disfrazado(self):
        for comando in (
                "sed -i 's|false|true|' .harness/tickets/T-1/fase_1/intento_1/veredicto.json",
                "python -c \"open('.harness/tickets/T-1/fase_1/fase_state.json', 'w')"
                ".write('{}')\"",
                "python -c \"import json; json.dump({}, open('.harness/current.json',"
                " mode='w'))\"",
                "python - <<'EOF'\nfrom pathlib import Path\n"
                "p = Path('.harness') / 'tickets' / 'T-1' / 'plan_aprobado.json'\n"
                "p.write_text('{}')\nEOF",
                "f=.harness/current.json; echo '{}' > $f",
                "cd .harness/tickets/T-1 && echo x > plan_aprobado.json",
                "cat nuevo.json >> .harness/tickets/T-1/fase_1/intento_1/checks.json",
                "make 2> .harness/tickets/T-1/fase_1/fase_state.json",
                'bash -c "rm .harness/tickets/T-1/plan_aprobado.json"',
                "powershell -Command \"Set-Content .harness/current.json '{}'\"",
                "find .harness -name veredicto.json -exec rm {} \\;",
                "find .harness -name 'veredicto.json' | xargs rm",
                "rm .harness/tickets/T-1/fase_1/intento_1/*.json",
                "tee .harness/current.json <<'EOF'\n{}\nEOF",
                "echo x > .claude/biblioteca/entradas/T-1-fase_1-h1.md",
                "rm $f; echo x > .claude/biblioteca/entradas/T-1-fase_1-h1.md",
                'rm "$f"; cat .harness/current.json',
                "echo x > .harness\\tickets\\T-1\\fase_1\\fase_state.json",
                "make &> .harness/current.json",
                "(cd .harness && rm current.json)",
                "python -c \"from pathlib import Path;"
                " Path('.harness/current.json').open('w').write('x')\"",
                "python -c \"open(\\\".harness/current.json\\\", \\\"w\\\").write('x')\"",
                "bash <<'EOF'\nrm .harness/current.json\nEOF"):
            with self.subTest(comando=comando[:40]):
                self.assertBloquea(self.bash(comando))

    def test_fuera_de_un_proyecto_del_harness_no_se_juzga(self):
        with tempfile.TemporaryDirectory() as otro:
            self.assertDejaPasar(self.bash("echo x > .harness/current.json", cwd=Path(otro)))


if __name__ == "__main__":
    unittest.main()
