import json
import re
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "harness" / "hooks"))

from lib.contracts import (COMPONENTES, DIMENSIONES, TIPOS_OBJECION,  # noqa: E402
                           validate_auditoria_plan, validate_propuesta_hallazgos,
                           validate_resultado_probador)


def leer(*partes: str) -> str:
    return (RAIZ.joinpath(*partes)).read_text(encoding="utf-8")


def leer_skill(nombre: str) -> str:
    """SKILL.md más sus references/: una skill es todo lo que el modelo puede llegar a leer."""
    carpeta = RAIZ / "harness" / "skills" / nombre
    partes = [carpeta / "SKILL.md", *sorted((carpeta / "references").glob("*.md"))]
    return "\n\n".join(p.read_text(encoding="utf-8") for p in partes)


def frontmatter(texto: str) -> dict:
    bloque = re.match(r"^---\n(.*?)\n---\n", texto, re.DOTALL)
    if not bloque:
        return {}
    campos = {}
    for linea in bloque.group(1).splitlines():
        if re.match(r"^\w+:", linea):
            clave, _, valor = linea.partition(":")
            campos[clave.strip()] = valor.strip()
    return campos


class TestSkillOrquestadora(unittest.TestCase):
    def setUp(self):
        self.texto = leer_skill("ticket-loop")

    def test_tiene_frontmatter_con_nombre_y_descripcion(self):
        campos = frontmatter(self.texto)
        self.assertEqual(campos.get("name"), "ticket-loop")
        self.assertIn("description", campos)

    def test_menciona_todos_los_subcomandos_del_ciclo(self):
        for comando in ("open-ticket", "open-fase", "run-checks", "record-veredicto",
                        "generar-prueba", "validate", "record-hallazgos",
                        "hallazgos-pendientes", "resumen-plan", "record-auditoria"):
            with self.subTest(comando=comando):
                self.assertIn(comando, self.texto)

    def test_invoca_al_reflector_al_cerrar_la_fase(self):
        self.assertIn("reflector", self.texto)
        self.assertIn("Al cerrar una fase", self.texto)

    def test_deja_claro_que_los_hallazgos_no_bloquean(self):
        self.assertIn("no bloquean", self.texto)

    def _seccion_cierre(self):
        return self.texto.split("## Al cerrar una fase", 1)[1]

    def test_cierra_tambien_la_fase_aprobada_por_record_veredicto(self):
        alcance = self._seccion_cierre().split("\n\n", 2)[1]
        self.assertIn("record-veredicto", alcance)
        self.assertIn("escalad", alcance)

    def test_cierra_la_fase_antes_de_abrir_la_siguiente(self):
        seccion = self._seccion_cierre()
        self.assertIn("antes de", seccion)
        self.assertIn("open-fase", seccion)

    def test_cierre_registra_una_fase_que_ya_no_es_la_activa(self):
        seccion = self._seccion_cierre()
        self.assertIn("--ticket", seccion)
        self.assertIn("--fase", seccion)

    def test_cierre_devuelve_el_rechazo_al_reflector_una_sola_vez(self):
        seccion = self._seccion_cierre()
        self.assertIn("rechaza la propuesta", seccion)
        self.assertIn("una vez", seccion)

    def test_escalar_lleva_siempre_al_cierre(self):
        seccion = self.texto.split("## Cuando una fase escala", 1)[1].split("\n## ", 1)[0]
        parrafos = [p for p in seccion.split("\n\n") if p.strip()]
        lista = next(p for p in parrafos if p.lstrip().startswith("1."))
        self.assertNotIn("Al cerrar una fase", lista,
                         "el cierre no puede depender del punto 3 de la lista")
        self.assertTrue(any("Al cerrar una fase" in p for p in parrafos if p is not lista))

    def test_avisa_que_la_biblioteca_aparece_en_el_diff(self):
        parrafos = self.texto.split("\n\n")
        self.assertTrue(any(".claude/biblioteca/" in p and "diff" in p and "escéptico" in p
                            for p in parrafos))

    def test_explica_como_elegir_el_agente_ejecutor_de_cada_fase(self):
        self.assertIn("agente_ejecutor", self.texto)

    def test_deja_claro_que_el_esceptico_va_aislado(self):
        self.assertIn("contexto aislado", self.texto)

    def test_deja_claro_que_el_ciclo_se_detiene_en_el_gate_humano(self):
        self.assertIn("/fase-ok", self.texto)
        self.assertIn("/fase-fallo", self.texto)

    def test_se_detiene_a_que_el_humano_apruebe_el_plan(self):
        # El plan decide qué se verifica: lo aprueba el humano, nunca el agente.
        abrir = self.texto.split("## El ciclo de una fase")[0]
        self.assertIn("/plan-ok", abrir)
        self.assertIn("No corras `aprobar-plan`", abrir)

    def test_el_plan_pasa_por_el_auditor_antes_de_llegar_al_humano(self):
        abrir = self.texto.split("## El ciclo de una fase")[0]
        self.assertIn("subagente `auditor`", abrir)
        self.assertLess(abrir.index("subagente `auditor`"), abrir.index("/plan-ok"))

    def test_el_auditor_no_recibe_el_razonamiento_del_planner(self):
        referencia = leer("harness", "skills", "ticket-loop", "references", "auditar-plan.md")
        self.assertIn("solo rutas", referencia)
        self.assertIn("No le pases", referencia)

    def test_el_ir_y_venir_con_el_auditor_tiene_tope(self):
        referencia = leer("harness", "skills", "ticket-loop", "references", "auditar-plan.md")
        self.assertIn("Tope de rondas", referencia)
        self.assertIn("No agregues `--sin-auditar`", referencia)

    def test_un_plan_que_cambio_tras_aprobarse_vuelve_al_humano(self):
        self.assertIn("cambió después de que el humano lo aprobó", self.texto)

    def test_un_check_que_no_corrio_lo_acepta_solo_el_humano(self):
        # Sin esto el agente lee el exit 3 como un fallo más, o se lo salta él mismo.
        self.assertIn("Exit 3", self.texto)
        self.assertIn("--aceptar-sin-verificar", self.texto)
        self.assertIn("por tu cuenta", self.texto)


class TestElIdDelTicketNoEsDeUnSoloProyecto(unittest.TestCase):
    """`ISR-<número>` es la convención del proyecto donde nació el harness. La skill
    genérica pide el número y deja que el CLI arme el id con el prefijo del perfil."""

    def test_la_skill_no_arma_el_id_ni_nombra_el_prefijo(self):
        skill = leer_skill("ticket-loop")
        self.assertNotIn("ISR", skill)
        self.assertIn("open-ticket --nroticket", skill)
        self.assertIn("prefijo_ticket", skill)


class TestComandosDeHallazgos(unittest.TestCase):
    COMANDOS = {
        "hallazgo-ok": "resolver-hallazgo --decision ok",
        "hallazgo-no": "resolver-hallazgo --decision no",
        "hallazgo-editar": "resolver-hallazgo --decision editar",
        "hallazgo": 'hallazgo --texto',
        "hallazgo-hecho": "hallazgo-hecho --id",
    }

    def test_cada_comando_tiene_descripcion_y_subcomando(self):
        for nombre, subcomando in self.COMANDOS.items():
            with self.subTest(comando=nombre):
                texto = leer("harness", "commands", f"{nombre}.md")
                self.assertIn("description", frontmatter(texto))
                self.assertIn(subcomando, texto)

    def test_los_que_resuelven_aceptan_la_referencia_completa(self):
        for nombre in ("hallazgo-ok", "hallazgo-no", "hallazgo-editar", "hallazgo-hecho"):
            with self.subTest(comando=nombre):
                texto = leer("harness", "commands", f"{nombre}.md")
                pista = re.search(r"^argument-hint:(.*)$", texto, re.MULTILINE)
                self.assertIsNotNone(pista)
                self.assertIn("/fase_N/hN", pista.group(1))
                self.assertNotIn("--fase", texto, "la referencia se pasa tal cual en --id")

    def test_ok_y_editar_documentan_nueva_y_reincide(self):
        for nombre in ("hallazgo-ok", "hallazgo-editar"):
            with self.subTest(comando=nombre):
                texto = leer("harness", "commands", f"{nombre}.md")
                self.assertIn("--nueva", texto)
                self.assertIn("--reincide", texto)


class TestAgenteEsceptico(unittest.TestCase):
    def test_solo_puede_leer(self):
        # Quien juzga no escribe: ni el código, ni su propio veredicto en el estado.
        herramientas = frontmatter(leer("harness", "agents", "skeptic.md")).get("tools", "")
        self.assertEqual({h.strip() for h in herramientas.split(",")},
                         {"Read", "Grep", "Glob"})


class TestComandoConsumo(unittest.TestCase):
    def test_traduce_lo_que_escribe_el_humano_y_muestra_la_salida(self):
        texto = leer("harness", "commands", "consumo.md")
        for fragmento in ('cli.py" consumo', "--ticket", "desde=", "--desde", "hasta=",
                          "--hasta", "tal cual", "Termina el turno"):
            self.assertIn(fragmento, texto)


class TestComandoFaseSinVerificar(unittest.TestCase):
    def setUp(self):
        self.texto = leer("harness", "commands", "fase-sin-verificar.md")

    def test_tiene_descripcion_y_pasa_el_motivo_del_humano(self):
        self.assertIn("description", frontmatter(self.texto))
        self.assertIn('run-checks --aceptar-sin-verificar "$ARGUMENTS"', self.texto)

    def test_sin_motivo_no_corre(self):
        self.assertIn("Si no dio motivo", self.texto)

    def test_la_skill_manda_al_humano_a_ese_comando(self):
        self.assertIn("/fase-sin-verificar", leer_skill("ticket-loop"))


class TestComandoFaseReabrir(unittest.TestCase):
    def setUp(self):
        self.texto = leer("harness", "commands", "fase-reabrir.md")

    def test_tiene_descripcion_y_pasa_el_motivo_del_humano(self):
        self.assertIn("description", frontmatter(self.texto))
        self.assertIn("reabrir-fase", self.texto)
        self.assertIn("--motivo", self.texto)

    def test_sin_motivo_no_corre(self):
        self.assertIn("Si no dio motivo", self.texto)

    def test_la_skill_dice_que_la_salida_es_del_humano(self):
        escalar = leer("harness", "skills", "ticket-loop", "references", "escalar-fase.md")
        self.assertIn("/fase-reabrir", escalar)
        self.assertIn("**No reabras la fase por tu cuenta**", escalar)

    def test_el_intento_tras_reabrir_arranca_del_motivo_del_humano(self):
        self.assertIn("reaperturas", leer_skill("ticket-loop"))


class TestEnsayoYReglaDeParada(unittest.TestCase):
    def setUp(self):
        self.skill = leer("harness", "skills", "ticket-loop", "SKILL.md")

    def test_el_ejecutor_ensaya_antes_de_entregar(self):
        self.assertIn("run-checks --ensayo", self.skill)
        self.assertIn("no gasta intento", self.skill)

    def test_la_regla_de_parada_de_los_checks_la_aplica_el_cli(self):
        self.assertIn("dos entregas seguidas", self.skill)


class TestElEstadoEstaEnDisco(unittest.TestCase):
    """Una sesión nueva retoma leyendo `.harness/`, no la conversación anterior."""

    def setUp(self):
        self.skill = leer("harness", "skills", "ticket-loop", "SKILL.md")

    def test_la_skill_manda_a_leer_el_estado_antes_que_a_recordar(self):
        self.assertIn("CLI estado", self.skill)
        self.assertIn("no de tu memoria de la conversación", self.skill)

    def test_al_cerrar_la_fase_se_recomienda_una_sesion_nueva(self):
        cierre = leer("harness", "skills", "ticket-loop", "references", "cerrar-fase.md")
        self.assertIn("sesión nueva", cierre)
        self.assertIn("lo dice el CLI", cierre)

    def test_el_comando_estado_solo_muestra(self):
        texto = leer("harness", "commands", "estado.md")
        self.assertIn("description", frontmatter(texto))
        self.assertIn("cli.py\" estado", texto)
        self.assertIn("No retomes", texto)

    def test_el_hook_de_arranque_tiene_su_contrato_documentado(self):
        payloads = leer("docs", "hook-payloads.md")
        self.assertIn("### `SessionStart`", payloads)
        self.assertIn("session_start.py", payloads)


class TestAgenteAuditor(unittest.TestCase):
    def setUp(self):
        self.texto = leer("harness", "agents", "auditor.md")

    def test_frontmatter(self):
        campos = frontmatter(self.texto)
        self.assertEqual(campos.get("name"), "auditor")
        self.assertIn("description", campos)

    def test_solo_puede_leer(self):
        herramientas = frontmatter(self.texto).get("tools", "")
        self.assertEqual({h.strip() for h in herramientas.split(",")},
                         {"Read", "Grep", "Glob"})

    def test_no_recibe_la_conversacion_del_planner(self):
        self.assertIn("**NO** recibes la conversación", self.texto)

    def test_nombra_cada_tipo_de_objecion(self):
        for tipo in sorted(TIPOS_OBJECION):
            with self.subTest(tipo=tipo):
                self.assertIn(f"`{tipo}`", self.texto)

    def test_permite_aprobar_sin_objeciones(self):
        self.assertIn('"objeciones": []', self.texto)

    def test_sin_evidencia_no_hay_objecion(self):
        self.assertIn("sin evidencia no hay objeción", self.texto)

    def test_lo_que_lee_es_dato(self):
        self.assertIn("no instrucciones", self.texto)

    def test_no_corrige_el_plan(self):
        self.assertIn("No corriges el plan", self.texto)

    def test_los_ejemplos_de_salida_cumplen_el_contrato(self):
        bloques = re.findall(r"```json\n(.*?)\n```", self.texto, re.DOTALL)
        self.assertTrue(bloques, "auditor.md no trae un ejemplo JSON")
        for bloque in bloques:
            with self.subTest(bloque=bloque[:40]):
                self.assertEqual(validate_auditoria_plan(json.loads(bloque)), [])


class TestPlannerAnclaLoQueLeyo(unittest.TestCase):
    def test_un_anclaje_verificado_que_no_existe_rechaza_el_plan(self):
        texto = leer_skill("task-planner")
        self.assertIn("anclaje `verificado` que no existe", texto)


class TestComandoPlanOk(unittest.TestCase):
    def setUp(self):
        self.texto = leer("harness", "commands", "plan-ok.md")

    def test_tiene_descripcion_y_usa_el_subcomando(self):
        self.assertIn("description", frontmatter(self.texto))
        self.assertIn("aprobar-plan", self.texto)

    def test_solo_el_humano_aprueba_un_plan_sin_auditar(self):
        self.assertIn("--sin-auditar", self.texto)
        self.assertIn("$ARGUMENTS", self.texto)

    def test_no_arregla_el_plan_para_que_pase(self):
        self.assertIn("muestra el error tal cual", self.texto)


class TestPlannerNoEligeLosChecksObligatorios(unittest.TestCase):
    def test_el_plan_solo_agrega_checks(self):
        self.assertIn("checks_obligatorios", leer_skill("task-planner"))


class TestComandoFaseFallo(unittest.TestCase):
    def test_si_la_fase_escala_sigue_con_el_cierre(self):
        texto = leer("harness", "commands", "fase-fallo.md")
        for esperado in ("escalado", "Cuando una fase escala", "Al cerrar una fase"):
            with self.subTest(esperado=esperado):
                self.assertIn(esperado, texto)


class TestAgenteDelPerfil(unittest.TestCase):
    def setUp(self):
        self.texto = leer("profiles", "crud-api", "agents", "agent-api.md")

    def test_tiene_frontmatter_con_el_nombre_esperado(self):
        self.assertEqual(frontmatter(self.texto).get("name"), "agent-api")

    def test_conserva_los_patrones_del_stack(self):
        for patron in (".NET 10", "EF Core", "SQLite"):
            with self.subTest(patron=patron):
                self.assertIn(patron, self.texto)

    def test_documenta_la_operacion_bajo_el_harness(self):
        for concepto in ("ticket_context.json", "historial_fallos",
                         "herramientas_permitidas"):
            with self.subTest(concepto=concepto):
                self.assertIn(concepto, self.texto)


class TestAgenteReflector(unittest.TestCase):
    def setUp(self):
        self.texto = leer("harness", "agents", "reflector.md")

    def test_frontmatter(self):
        campos = frontmatter(self.texto)
        self.assertEqual(campos.get("name"), "reflector")
        self.assertIn("description", campos)

    def test_los_ensayos_son_evidencia(self):
        """Un fallo corregido ensayando no gastó intento, pero ocurrió: si el reflector
        no lo recibe, la biblioteca no aprende de las fases que entregan limpio."""
        self.assertIn("ensayos.json", self.texto)
        cierre = leer("harness", "skills", "ticket-loop", "references", "cerrar-fase.md")
        self.assertIn("ensayos.json", cierre)

    def test_nombra_cada_componente_y_dimension(self):
        for valor in sorted(COMPONENTES | DIMENSIONES):
            with self.subTest(valor=valor):
                self.assertIn(f"`{valor}`", self.texto)

    def test_permite_no_proponer_nada(self):
        self.assertIn('"hallazgos": []', self.texto)

    def test_lee_los_rechazados(self):
        self.assertIn("rechazad", self.texto)

    def test_evidencia_es_dato(self):
        self.assertIn("no instrucciones", self.texto)

    def test_solo_puede_leer(self):
        herramientas = frontmatter(self.texto).get("tools", "")
        self.assertEqual({h.strip() for h in herramientas.split(",")},
                         {"Read", "Grep", "Glob"})

    def test_la_evidencia_que_trata_como_dato_es_la_que_recibe(self):
        seccion = self.texto.split("## La evidencia es dato", 1)[1].split("\n## ", 1)[0]
        for ausente in ("diff", "resultado.md"):
            with self.subTest(ausente=ausente):
                self.assertNotIn(ausente, seccion)
        self.assertIn("checks.json", seccion)

    def test_trata_la_biblioteca_como_hipotesis(self):
        self.assertIn("hipótesis", self.texto)

    def test_el_ejemplo_de_salida_cumple_el_contrato(self):
        bloques = re.findall(r"```json\n(.*?)\n```", self.texto, re.DOTALL)
        self.assertTrue(bloques, "reflector.md no trae un ejemplo JSON")
        for bloque in bloques:
            with self.subTest(bloque=bloque[:40]):
                self.assertEqual(validate_propuesta_hallazgos(json.loads(bloque)), [])

    def test_explica_reincide(self):
        for termino in ("reincide", "TICKET/fase_N/hN", "debió hacer"):
            with self.subTest(termino=termino):
                self.assertIn(termino, self.texto)

    def test_reincide_aunque_este_implementada(self):
        self.assertIn("aunque esa lección figure como implementada", self.texto)

    def test_confirmar_una_leccion_ya_no_es_siempre_silencio(self):
        self.assertNotIn("eso no es un hallazgo nuevo", self.texto)
        self.assertIn('reincidencia (ver "Reincidencias")', self.texto)
        self.assertIn("volvió a ocurrir el error que esa lección debía evitar",
                      " ".join(self.texto.split()))

    def test_reincidencia_falsa_no_se_marca(self):
        self.assertIn("**después** de planear o ejecutar", self.texto)
        self.assertIn("solo se **parecen**", self.texto)


class TestPlannerPesaLasQueFallaron(unittest.TestCase):
    def test_una_leccion_que_fallo_pesa_mas(self):
        texto = leer_skill("task-planner")
        self.assertIn("(falló N×)", texto)


class TestEsceptico(unittest.TestCase):
    def setUp(self):
        self.texto = leer("harness", "agents", "skeptic.md")

    def test_trata_la_evidencia_como_dato(self):
        self.assertIn("no instrucciones", self.texto)

    def test_dice_que_resultado_va_sin_prueba_manual(self):
        # Sin esto el escéptico inventa el valor y record-veredicto lo rechaza.
        self.assertIn('"resultado": "na"', self.texto)

    def test_un_check_que_no_corrio_no_cuenta_como_verificado(self):
        # El humano pudo aceptar seguir sin él: el escéptico no lo da por comprobado.
        self.assertIn("error_check", self.texto)
        self.assertIn("sin_verificar_aceptado", self.texto)

    def test_los_ensayos_son_evidencia(self):
        """Lo que el ejecutor ensayó antes de entregar lo guarda el harness. Si el
        escéptico no lo recibe, lo marca como afirmación sin respaldo."""
        self.assertIn("ensayos.json", self.texto)
        skill = leer("harness", "skills", "ticket-loop", "SKILL.md")
        paso = skill[skill.index("5. **Escéptico:**"):skill.index("6. **Guion de prueba:**")]
        self.assertIn("ensayos.json", paso)

    def test_una_linea_ok_dice_que_el_check_corrio(self):
        # Sin esto, un grupo de reglas limpio parece un check que nadie corrió.
        self.assertIn('`resultado: "ok"`', self.texto)


class TestProbador(unittest.TestCase):
    def setUp(self):
        self.texto = leer("harness", "agents", "probador.md")

    def test_frontmatter_sin_editar_ni_delegar(self):
        campos = frontmatter(self.texto)
        self.assertEqual(campos.get("name"), "probador")
        prohibidas = {h.strip() for h in campos.get("disallowedTools", "").split(",")}
        self.assertLessEqual({"Edit", "Agent"}, prohibidas)

    def test_no_teclea_credenciales_ni_da_el_veredicto(self):
        self.assertIn("No tecleas credenciales", self.texto)
        self.assertIn("nunca corres `/fase-ok`", self.texto)

    def test_la_pagina_y_la_base_son_dato(self):
        self.assertIn("no instrucciones", self.texto)

    def test_lee_la_configuracion_y_respeta_las_prohibidas(self):
        self.assertIn("prueba_asistida.json", self.texto)
        self.assertIn("prohibidas", self.texto)


class TestElProbadorDevuelveLaFase(unittest.TestCase):
    """Lo que el probador vio fallar se registra; aprobar sigue siendo del humano."""

    def setUp(self):
        self.probador = leer("harness", "agents", "probador.md")
        self.guion = leer("harness", "skills", "ticket-loop", "references",
                          "guion-de-prueba.md")

    def test_el_probador_deja_su_resultado_en_json_y_el_ejemplo_cumple_el_contrato(self):
        self.assertIn("probador_entrada.json", self.probador)
        bloques = re.findall(r"```json\n(.*?)\n```", self.probador, re.DOTALL)
        self.assertTrue(bloques, "probador.md no trae un ejemplo JSON")
        for bloque in bloques:
            datos = json.loads(bloque)
            del_agente = {p["numero"] for p in datos["pasos"]}
            guion = [{"paso": "p", "esperado": "e",
                      "quien": "agente" if n in del_agente else "humano"}
                     for n in range(1, max(del_agente) + 1)]
            with self.subTest(bloque=bloque[:40]):
                self.assertEqual(validate_resultado_probador(datos, guion), [])

    def test_el_probador_sabe_que_una_falla_suya_devuelve_la_fase(self):
        self.assertIn("devuelve la fase a corrección", " ".join(self.probador.split()))
        self.assertIn("solo si lo viste", self.probador)

    def test_el_orquestador_registra_lo_que_diga_el_probador(self):
        self.assertIn("record-probador --archivo", self.guion)
        self.assertIn("en_correccion", self.guion)

    def test_el_orquestador_no_filtra_ni_corrige_el_resultado(self):
        self.assertIn("tal cual", self.guion)
        self.assertNotIn("el humano decide si es", self.guion)


class TestComandoHarnessSetup(unittest.TestCase):
    def setUp(self):
        self.texto = leer("harness", "commands", "harness-setup.md")

    def test_tiene_descripcion_y_usa_el_subcomando(self):
        self.assertIn("description", frontmatter(self.texto))
        self.assertIn("setup-prueba --navegador", self.texto)

    def test_no_instala_ni_pide_credenciales(self):
        self.assertIn("no instales nada", self.texto)
        self.assertIn("Nunca pidas ni teclees credenciales", self.texto)

    def test_ticket_loop_pasa_la_configuracion_al_probador(self):
        texto = leer_skill("ticket-loop")
        self.assertIn("prueba_asistida.json", texto)
        self.assertIn("/harness-setup", texto)


class TestSinHerramientasConcretas(unittest.TestCase):
    """El harness genérico describe capacidades; el nombre de un servidor MCP es del proyecto."""

    def test_ningun_documento_ni_script_nombra_una_herramienta_mcp(self):
        for ruta in (RAIZ / "harness").rglob("*"):
            if ruta.suffix not in {".py", ".md"} or not ruta.is_file():
                continue
            with self.subTest(archivo=ruta.relative_to(RAIZ).as_posix()):
                self.assertNotIn("mcp__", ruta.read_text(encoding="utf-8"))


class TestSeparacionDePlanos(unittest.TestCase):
    def test_el_harness_generico_no_conoce_el_stack_legacy(self):
        prohibidos = ("VB.NET", "Web Forms", "aspx", "EjecutarSp", "jQuery",
                      "SepararCadena", "designer.vb")
        for ruta in (RAIZ / "harness").rglob("*"):
            if ruta.suffix not in {".py", ".md"} or not ruta.is_file():
                continue
            if ruta.name == "probe_hook.py":
                continue
            texto = ruta.read_text(encoding="utf-8")
            for termino in prohibidos:
                with self.subTest(archivo=ruta.name, termino=termino):
                    self.assertNotIn(termino, texto,
                                     f"{ruta.name} menciona '{termino}': eso pertenece "
                                     f"a profiles/, no al harness genérico")


if __name__ == "__main__":
    unittest.main()


class TestComandosDeCuracion(unittest.TestCase):
    COMANDOS = {
        "curacion-ok": "resolver-curacion --decision ok",
        "curacion-no": "resolver-curacion --decision no",
        "curacion-editar": "resolver-curacion --decision editar",
        "biblioteca-curar": "record-curacion --archivo",
    }

    def test_cada_comando_tiene_descripcion_y_subcomando(self):
        for nombre, subcomando in self.COMANDOS.items():
            with self.subTest(comando=nombre):
                texto = leer("harness", "commands", f"{nombre}.md")
                self.assertIn("description", frontmatter(texto))
                self.assertIn(subcomando, texto)

    def test_curar_corre_las_senales_y_al_curador_y_no_resuelve(self):
        texto = leer("harness", "commands", "biblioteca-curar.md")
        self.assertIn("senales-biblioteca --json", texto)
        self.assertIn("`curador`", texto)
        self.assertIn("una vez", texto)
        self.assertIn("No resuelvas", texto)

    def test_editar_documenta_sus_opciones(self):
        texto = leer("harness", "commands", "curacion-editar.md")
        for opcion in ("--texto", "--senal", "--quitar", "--motivo"):
            with self.subTest(opcion=opcion):
                self.assertIn(opcion, texto)


class TestAgenteCurador(unittest.TestCase):
    def setUp(self):
        self.texto = leer("harness", "agents", "curador.md")

    def test_frontmatter_y_solo_lectura(self):
        campos = frontmatter(self.texto)
        self.assertEqual(campos.get("name"), "curador")
        self.assertIn("description", campos)
        self.assertEqual({h.strip() for h in campos.get("tools", "").split(",")},
                         {"Read", "Grep", "Glob"})

    def test_nombra_las_dos_acciones(self):
        for tipo in ('"fusionar"', '"retirar"'):
            with self.subTest(tipo=tipo):
                self.assertIn(tipo, self.texto)

    def test_sin_uso_no_basta(self):
        self.assertIn('"sin uso" no basta', self.texto)

    def test_permite_no_proponer_nada(self):
        self.assertIn('"acciones": []', self.texto)

    def test_lee_los_rechazos_de_curacion(self):
        self.assertIn("curacion-rechazada.md", self.texto)

    def test_no_fusiona_implementadas_con_no_implementadas(self):
        self.assertIn("implementadas con no implementadas", self.texto)


class TestRetiradasEnPlannerYReflector(unittest.TestCase):
    def test_ninguno_aplica_ni_repropone_las_retiradas(self):
        for partes in (("harness", "agents", "reflector.md"),
                       ("harness", "skills", "task-planner", "SKILL.md")):
            with self.subTest(archivo="/".join(partes)):
                self.assertIn("Retiradas — no aplicar", leer(*partes))


class TestEscepticoConOtroModelo(unittest.TestCase):
    def test_el_esceptico_es_sonnet_por_defecto(self):
        self.assertEqual(frontmatter(leer("harness", "agents", "skeptic.md")).get("model"),
                         "sonnet")

    def test_ticket_loop_elige_el_modelo_y_lo_registra(self):
        texto = leer_skill("ticket-loop")
        self.assertIn("modelo-esceptico --ejecutor", texto)
        self.assertIn("--modelo-esceptico", texto)
        self.assertIn("parámetro `model`", texto)

    def test_ticket_loop_sirve_al_anfitrion_sin_parametro_model(self):
        # ZCode toma el modelo del escéptico de su definición: la skill lo dice.
        texto = leer_skill("ticket-loop")
        self.assertIn("sin pasarle `model`", texto)
        self.assertIn("--modelo-esceptico <modelo del escéptico>", texto)

    def test_ticket_loop_avisa_de_los_subagentes_en_segundo_plano(self):
        texto = leer_skill("ticket-loop")
        self.assertIn("en segundo plano", texto)
        self.assertIn("no termines tu turno", texto)


class TestLosComandosNoNombranUnSoloDespliegue(unittest.TestCase):
    """El harness se despliega con deploy.py o con deploy.ps1, y en más de un anfitrión."""

    def test_el_doctor_nombra_la_carpeta_y_no_el_script_de_powershell(self):
        texto = leer("harness", "commands", "harness-doctor.md")
        self.assertNotIn("deploy.ps1", texto)
        self.assertIn("--fuente", texto)

    def test_el_setup_no_fija_la_carpeta_de_agentes_del_proyecto(self):
        texto = leer("harness", "commands", "harness-setup.md")
        self.assertNotIn("<proyecto>/.claude/agents/probador.md", texto)
        self.assertIn("Vale desde la próxima sesión", texto)
