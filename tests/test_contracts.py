import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "harness" / "hooks"))
from lib import contracts  # noqa: E402

CONTEXTO_OK = {
    "ticket_id": "ISR-110722",
    "nroticket": "110722",
    "desarrollador": "OMAR RODRIGUEZ",
    "fecha": "28-07-2026",
    "perfil": "perfil-demo",
}

PLAN_OK = {
    "ticket_id": "ISR-110722",
    "perfil": "perfil-demo",
    "generado_por": "task-planner-v3",
    "fases": [{
        "id": "fase_1",
        "titulo": "Agregar campo de comentario en Other Q",
        "pasos": ["Agregar el HiddenField", "Guardar vía SP"],
        "anclajes": [{"ref": "frmReviewReport.aspx.vb:412", "confianza": "verificado"}],
        "criterio_exito": "El comentario se guarda y se relee al reabrir la review",
        "checks_deterministas": ["audit_comments", "fw35_syntax"],
        "prueba_manual": {"requerida": True, "url": "frmReviewReport.aspx",
                          "datos": "review 4471, idioma EN"},
        "herramientas_permitidas": ["read", "edit"],
        "max_reintentos": 3,
        "depende_de": [],
    }],
}

REGLAS_OK = {
    "perfil": "perfil-demo",
    "prohibido": [{"id": "no_async", "archivos": [".vb"], "severidad": "error",
                   "patron": r"\b(Async|Await)\b", "mensaje": "FW 3.5 no soporta async/await"}],
    "audit_comments": {"requerido": True, "severidad": "error"},
    "checks_estructurales": ["designer_sync"],
    "grupos": {"fw35_syntax": ["no_async"]},
}


class TestTicketContext(unittest.TestCase):
    def test_contexto_valido_no_produce_errores(self):
        self.assertEqual(contracts.validate_ticket_context(CONTEXTO_OK), [])

    def test_rechaza_fecha_en_formato_iso(self):
        malo = dict(CONTEXTO_OK, fecha="2026-07-28")
        errores = contracts.validate_ticket_context(malo)
        self.assertTrue(any("DD-MM-YYYY" in e for e in errores))

    def test_rechaza_desarrollador_vacio(self):
        malo = dict(CONTEXTO_OK, desarrollador="   ")
        self.assertTrue(contracts.validate_ticket_context(malo))


class TestPlan(unittest.TestCase):
    def test_plan_valido_no_produce_errores(self):
        self.assertEqual(contracts.validate_plan(PLAN_OK, REGLAS_OK), [])

    def test_acepta_agente_ejecutor_opcional_bien_formado(self):
        plan = copy.deepcopy(PLAN_OK)
        plan["fases"][0]["agente_ejecutor"] = "agent-crud"
        self.assertEqual(contracts.validate_plan(plan, REGLAS_OK), [])

    def test_rechaza_agente_ejecutor_vacio_o_que_no_es_texto(self):
        for valor in ("", "   ", 7, None):
            with self.subTest(valor=valor):
                plan = copy.deepcopy(PLAN_OK)
                plan["fases"][0]["agente_ejecutor"] = valor
                errores = contracts.validate_plan(plan, REGLAS_OK)
                self.assertTrue(any("agente_ejecutor" in e for e in errores))

    def test_rechaza_agente_ejecutor_con_forma_de_ruta_o_espacios(self):
        for valor in ("../agent-x", "agents/agent-x.md", "Agent X"):
            with self.subTest(valor=valor):
                plan = copy.deepcopy(PLAN_OK)
                plan["fases"][0]["agente_ejecutor"] = valor
                errores = contracts.validate_plan(plan, REGLAS_OK)
                self.assertTrue(any("agente_ejecutor" in e for e in errores))

    def test_rechaza_agente_ejecutor_que_no_existe_en_el_proyecto(self):
        plan = copy.deepcopy(PLAN_OK)
        plan["fases"][0]["agente_ejecutor"] = "agent-crud"
        errores = contracts.validate_plan(plan, REGLAS_OK, agentes={"agent-otro"})
        self.assertTrue(any("agent-crud" in e and ".claude/agents" in e for e in errores))

    def test_acepta_agente_ejecutor_que_existe_en_el_proyecto(self):
        plan = copy.deepcopy(PLAN_OK)
        plan["fases"][0]["agente_ejecutor"] = "agent-crud"
        self.assertEqual(
            contracts.validate_plan(plan, REGLAS_OK, agentes={"agent-crud"}), [])

    def test_rechaza_lista_de_fases_vacia(self):
        malo = dict(PLAN_OK, fases=[])
        self.assertTrue(contracts.validate_plan(malo))

    def test_rechaza_confianza_no_reconocida(self):
        malo = copy.deepcopy(PLAN_OK)
        malo["fases"][0]["anclajes"][0]["confianza"] = "quiza"
        errores = contracts.validate_plan(malo)
        self.assertTrue(any("confianza" in e for e in errores))

    def test_rechaza_max_reintentos_fuera_de_rango(self):
        malo = copy.deepcopy(PLAN_OK)
        malo["fases"][0]["max_reintentos"] = 0
        self.assertTrue(contracts.validate_plan(malo))

    def test_rechaza_dependencia_a_una_fase_inexistente(self):
        malo = copy.deepcopy(PLAN_OK)
        malo["fases"][0]["depende_de"] = ["fase_9"]
        errores = contracts.validate_plan(malo)
        self.assertTrue(any("fase_9" in e for e in errores))

    def test_rechaza_check_que_no_existe_ni_como_grupo(self):
        malo = copy.deepcopy(PLAN_OK)
        malo["fases"][0]["checks_deterministas"] = ["no_existe"]
        errores = contracts.validate_plan(malo, REGLAS_OK)
        self.assertTrue(any("no_existe" in e for e in errores))

    def test_sin_reglas_no_valida_nombres_de_checks(self):
        raro = copy.deepcopy(PLAN_OK)
        raro["fases"][0]["checks_deterministas"] = ["no_existe"]
        self.assertEqual(contracts.validate_plan(raro), [])


class TestResolucionDeChecks(unittest.TestCase):
    def test_expande_un_grupo_a_sus_checks(self):
        resueltos, desconocidos = contracts.resolve_check_names(["fw35_syntax"], REGLAS_OK)
        self.assertEqual(resueltos, ["no_async"])
        self.assertEqual(desconocidos, [])

    def test_reporta_los_nombres_desconocidos(self):
        resueltos, desconocidos = contracts.resolve_check_names(["fantasma"], REGLAS_OK)
        self.assertEqual(resueltos, [])
        self.assertEqual(desconocidos, ["fantasma"])

    def test_acepta_audit_comments_y_los_estructurales(self):
        resueltos, desconocidos = contracts.resolve_check_names(
            ["audit_comments", "designer_sync"], REGLAS_OK)
        self.assertEqual(desconocidos, [])
        self.assertEqual(sorted(resueltos), ["audit_comments", "designer_sync"])


class TestFaseState(unittest.TestCase):
    def test_estado_valido(self):
        estado = {"fase_id": "fase_1", "estado": "en_correccion", "intento_actual": 2,
                  "max_reintentos": 3,
                  "historial_fallos": [{"intento": 1, "origen": "check",
                                        "razon": "designer_sync falló",
                                        "correccion_aplicada": "se declaró el control"}]}
        self.assertEqual(contracts.validate_fase_state(estado), [])

    def test_rechaza_estado_desconocido(self):
        estado = {"fase_id": "fase_1", "estado": "meditando", "intento_actual": 1,
                  "max_reintentos": 3, "historial_fallos": []}
        self.assertTrue(contracts.validate_fase_state(estado))

    def test_rechaza_origen_de_fallo_desconocido(self):
        estado = {"fase_id": "fase_1", "estado": "en_correccion", "intento_actual": 2,
                  "max_reintentos": 3,
                  "historial_fallos": [{"intento": 1, "origen": "intuicion",
                                        "razon": "x", "correccion_aplicada": "y"}]}
        self.assertTrue(contracts.validate_fase_state(estado))

    def test_rechaza_intento_mayor_al_maximo(self):
        estado = {"fase_id": "fase_1", "estado": "en_correccion", "intento_actual": 5,
                  "max_reintentos": 3, "historial_fallos": []}
        errores = contracts.validate_fase_state(estado)
        self.assertTrue(any("max_reintentos" in e for e in errores))

    def _base(self, **cambios):
        estado = {"fase_id": "fase_1", "estado": "en_ejecucion", "intento_actual": 1,
                  "max_reintentos": 3, "historial_fallos": []}
        estado.update(cambios)
        return estado

    def test_fase_state_acepta_pausada_con_pausas(self):
        estado = self._base(estado="pausada", pausas=[
            {"desde": "en_correccion", "fecha": "02-11-2026", "motivo": "sin motivo"}])
        self.assertEqual(contracts.validate_fase_state(estado), [])

    def test_fase_state_pausada_exige_pausas(self):
        for estado in (self._base(estado="pausada"),
                       self._base(estado="pausada", pausas=[])):
            with self.subTest(estado=estado):
                errores = contracts.validate_fase_state(estado)
                self.assertTrue(any("pausas" in e for e in errores))

    def test_fase_state_pausas_es_opcional_fuera_de_pausada(self):
        self.assertEqual(contracts.validate_fase_state(self._base()), [])
        pausas = [{"desde": "en_ejecucion", "fecha": "02-11-2026", "motivo": "a"},
                  {"desde": "en_correccion", "fecha": "02-11-2026", "motivo": "b"}]
        self.assertEqual(contracts.validate_fase_state(self._base(pausas=pausas)), [])

    def test_fase_state_rechaza_pausas_mal_formadas(self):
        bien = {"desde": "en_correccion", "fecha": "02-11-2026", "motivo": "x"}
        casos = {
            "no es lista": "algo",
            "elemento no es objeto": ["algo"],
            "falta motivo": [{"desde": "en_correccion", "fecha": "02-11-2026"}],
            "fecha mal formada": [dict(bien, fecha="2026-11-02")],
            "desde fuera del ciclo": [dict(bien, desde="aprobada")],
        }
        for nombre, pausas in casos.items():
            with self.subTest(caso=nombre):
                errores = contracts.validate_fase_state(self._base(pausas=pausas))
                self.assertTrue(any("pausas" in e for e in errores), errores)

    def test_fase_state_acepta_reaperturas(self):
        estado = self._base(estado="en_correccion", intento_actual=4, max_reintentos=4,
                            reaperturas=[{"fecha": "11-12-2026", "motivo": "criterio mal leído",
                                          "intentos": 1, "intento": 4}])
        self.assertEqual(contracts.validate_fase_state(estado), [])

    def test_fase_state_rechaza_reaperturas_mal_formadas(self):
        bien = {"fecha": "11-12-2026", "motivo": "x", "intentos": 1, "intento": 4}
        casos = {
            "no es lista": "algo",
            "elemento no es objeto": ["algo"],
            "falta motivo": [{k: v for k, v in bien.items() if k != "motivo"}],
            "motivo vacío": [dict(bien, motivo="  ")],
            "fecha mal formada": [dict(bien, fecha="2026-12-11")],
            "intentos en cero": [dict(bien, intentos=0)],
            "intento no es entero": [dict(bien, intento="4")],
        }
        for nombre, reaperturas in casos.items():
            with self.subTest(caso=nombre):
                errores = contracts.validate_fase_state(self._base(reaperturas=reaperturas))
                self.assertTrue(any("reaperturas" in e for e in errores), errores)


class TestVeredicto(unittest.TestCase):
    def test_veredicto_valido(self):
        v = {"fase_id": "fase_1", "intento": 2, "aprobado": False,
             "juicio_esceptico": {"aprobado": True, "razones_rechazo": [],
                                  "claims_sin_evidencia": [], "anclajes_sin_resolver": []},
             "prueba_manual": {"requerida": True, "ejecutada": True, "resultado": "fallo",
                               "fallo_en_paso": 3, "observacion": "el campo volvió vacío"}}
        self.assertEqual(contracts.validate_veredicto(v), [])

    def test_no_puede_estar_aprobado_si_el_esceptico_rechazo(self):
        v = {"fase_id": "fase_1", "intento": 1, "aprobado": True,
             "juicio_esceptico": {"aprobado": False, "razones_rechazo": ["falta validación"],
                                  "claims_sin_evidencia": [], "anclajes_sin_resolver": []},
             "prueba_manual": {"requerida": False, "ejecutada": False, "resultado": "na"}}
        errores = contracts.validate_veredicto(v)
        self.assertTrue(any("aprobado" in e for e in errores))

    def test_no_puede_estar_aprobado_si_la_prueba_manual_requerida_no_paso(self):
        v = {"fase_id": "fase_1", "intento": 1, "aprobado": True,
             "juicio_esceptico": {"aprobado": True, "razones_rechazo": [],
                                  "claims_sin_evidencia": [], "anclajes_sin_resolver": []},
             "prueba_manual": {"requerida": True, "ejecutada": False, "resultado": "pendiente"}}
        self.assertTrue(contracts.validate_veredicto(v))

    def test_rechazo_del_esceptico_exige_al_menos_una_razon(self):
        v = {"fase_id": "fase_1", "intento": 1, "aprobado": False,
             "juicio_esceptico": {"aprobado": False, "razones_rechazo": [],
                                  "claims_sin_evidencia": [], "anclajes_sin_resolver": []},
             "prueba_manual": {"requerida": False, "ejecutada": False, "resultado": "na"}}
        errores = contracts.validate_veredicto(v)
        self.assertTrue(any("razones_rechazo" in e for e in errores))


class TestChecksResult(unittest.TestCase):
    def test_resultado_agregado_debe_coincidir_con_los_checks(self):
        malo = {"fase_id": "fase_1", "intento": 1, "resultado": "ok",
                "checks": [{"id": "designer_sync", "resultado": "fallo", "severidad": "error",
                            "detalle": "control sin declarar"}]}
        errores = contracts.validate_checks_result(malo)
        self.assertTrue(any("resultado" in e for e in errores))

    def test_un_warning_no_vuelve_fallido_el_agregado(self):
        bueno = {"fase_id": "fase_1", "intento": 1, "resultado": "ok",
                 "checks": [{"id": "no_es6", "resultado": "fallo", "severidad": "warning",
                             "detalle": "arrow function"}]}
        self.assertEqual(contracts.validate_checks_result(bueno), [])

    ERROR_CHECK = {"id": "sp_params", "resultado": "error_check",
                   "severidad": "error", "detalle": "Traceback..."}

    def test_un_error_check_no_vuelve_fallido_el_agregado_pero_tampoco_ok(self):
        base = {"fase_id": "fase_1", "intento": 1, "checks": [self.ERROR_CHECK]}
        self.assertEqual(
            contracts.validate_checks_result(dict(base, resultado="no_verificado")), [])
        for resultado in ("ok", "fallo"):
            with self.subTest(resultado=resultado):
                errores = contracts.validate_checks_result(dict(base, resultado=resultado))
                self.assertTrue(any("no_verificado" in e for e in errores))

    def test_no_verificado_sin_ningun_error_check_es_invalido(self):
        malo = {"fase_id": "fase_1", "intento": 1, "resultado": "no_verificado",
                "checks": [{"id": "sin_hallazgos", "resultado": "ok"}]}
        self.assertTrue(contracts.validate_checks_result(malo))

    def test_un_fallo_bloqueante_manda_sobre_un_error_check(self):
        datos = {"fase_id": "fase_1", "intento": 1, "resultado": "fallo",
                 "checks": [self.ERROR_CHECK,
                            {"id": "no_fetch", "resultado": "fallo", "severidad": "error",
                             "detalle": "fetch"}]}
        self.assertEqual(contracts.validate_checks_result(datos), [])

    def test_sin_verificar_aceptado_lleva_motivo_y_checks(self):
        base = {"fase_id": "fase_1", "intento": 1, "resultado": "no_verificado",
                "checks": [self.ERROR_CHECK]}
        bueno = dict(base, sin_verificar_aceptado={"motivo": "sin compilador",
                                                   "checks": ["sp_params"]})
        self.assertEqual(contracts.validate_checks_result(bueno), [])
        for malo in ({"motivo": " ", "checks": ["sp_params"]}, {"motivo": "x"}, "sí"):
            with self.subTest(aceptado=malo):
                self.assertTrue(contracts.validate_checks_result(
                    dict(base, sin_verificar_aceptado=malo)))

    def test_sin_verificar_aceptado_solo_vale_en_no_verificado(self):
        malo = {"fase_id": "fase_1", "intento": 1, "resultado": "ok",
                "checks": [{"id": "sin_hallazgos", "resultado": "ok"}],
                "sin_verificar_aceptado": {"motivo": "x", "checks": ["sp_params"]}}
        self.assertTrue(contracts.validate_checks_result(malo))


class TestGuardasPayloadNoDict(unittest.TestCase):
    """El payload top-level puede ser cualquier cosa deserializable desde JSON
    (None, string, lista, número): nunca debe provocar AttributeError."""

    def test_validate_ticket_context_con_none(self):
        errores = contracts.validate_ticket_context(None)
        self.assertIsInstance(errores, list)
        self.assertTrue(errores)

    def test_validate_plan_con_string(self):
        errores = contracts.validate_plan("not a dict")
        self.assertIsInstance(errores, list)
        self.assertTrue(errores)

    def test_validate_checks_result_con_lista(self):
        errores = contracts.validate_checks_result([1, 2, 3])
        self.assertIsInstance(errores, list)
        self.assertTrue(errores)

    def test_validate_veredicto_con_entero(self):
        errores = contracts.validate_veredicto(42)
        self.assertIsInstance(errores, list)
        self.assertTrue(errores)

    def test_validate_fase_state_con_string(self):
        errores = contracts.validate_fase_state("x")
        self.assertIsInstance(errores, list)
        self.assertTrue(errores)

    def test_resolve_check_names_con_rules_none(self):
        resueltos, desconocidos = contracts.resolve_check_names(["a"], None)
        self.assertEqual(resueltos, [])
        self.assertEqual(desconocidos, ["a"])


ITEM_REFLECTOR = {
    "senal": "Al editar un formulario con campos nuevos",
    "leccion": "Agregar un check que cruce el designer con el código",
    "evidencia": "Fallo del intento 1: campo no declarado en el designer",
    "confianza": "media",
    "dimension": "proceso",
    "componente": "check",
}

PROPUESTA_OK = {"fase_id": "fase_1", "hallazgos": [ITEM_REFLECTOR]}


def _guardado(**cambios):
    item = {"id": "h1", "origen": "reflector", "estado": "aprobado", **ITEM_REFLECTOR}
    item.update(cambios)
    return {"ticket_id": "ISR-110722", "fase_id": "fase_1", "hallazgos": [item]}


class TestHallazgos(unittest.TestCase):
    def test_propuesta_valida_no_tiene_errores(self):
        self.assertEqual(contracts.validate_propuesta_hallazgos(copy.deepcopy(PROPUESTA_OK)), [])

    def test_propuesta_vacia_es_valida(self):
        self.assertEqual(
            contracts.validate_propuesta_hallazgos({"fase_id": "fase_1", "hallazgos": []}), [])

    def test_propuesta_sin_evidencia_falla(self):
        datos = copy.deepcopy(PROPUESTA_OK)
        del datos["hallazgos"][0]["evidencia"]
        errores = contracts.validate_propuesta_hallazgos(datos)
        self.assertTrue(any("evidencia" in e for e in errores), errores)

    def test_componente_desconocido_falla(self):
        datos = copy.deepcopy(PROPUESTA_OK)
        datos["hallazgos"][0]["componente"] = "plugin"
        errores = contracts.validate_propuesta_hallazgos(datos)
        self.assertTrue(any("componente" in e for e in errores), errores)

    def test_dimension_y_confianza_fuera_de_rango_fallan(self):
        datos = copy.deepcopy(PROPUESTA_OK)
        datos["hallazgos"][0]["dimension"] = "otra"
        datos["hallazgos"][0]["confianza"] = "total"
        errores = contracts.validate_propuesta_hallazgos(datos)
        self.assertTrue(any("dimension" in e for e in errores), errores)
        self.assertTrue(any("confianza" in e for e in errores), errores)

    def test_guardado_valido_no_tiene_errores(self):
        self.assertEqual(contracts.validate_hallazgos(_guardado()), [])

    def test_guardado_rechazado_sin_motivo_falla(self):
        errores = contracts.validate_hallazgos(_guardado(estado="rechazado"))
        self.assertTrue(any("motivo" in e for e in errores), errores)
        self.assertEqual(
            contracts.validate_hallazgos(_guardado(estado="rechazado", motivo="ya existe")), [])

    def test_guardado_ids_duplicados_falla(self):
        datos = _guardado()
        datos["hallazgos"].append(copy.deepcopy(datos["hallazgos"][0]))
        errores = contracts.validate_hallazgos(datos)
        self.assertTrue(any("duplicado" in e for e in errores), errores)

    def test_guardado_humano_solo_con_leccion_es_valido(self):
        datos = {"ticket_id": "ISR-110722", "fase_id": "fase_1", "hallazgos": [
            {"id": "h1", "origen": "humano", "estado": "aprobado", "leccion": "Revisar X"}]}
        self.assertEqual(contracts.validate_hallazgos(datos), [])

    def test_guardado_humano_con_componente_invalido_falla(self):
        datos = {"ticket_id": "ISR-110722", "fase_id": "fase_1", "hallazgos": [
            {"id": "h1", "origen": "humano", "estado": "aprobado", "leccion": "Revisar X",
             "componente": "plugin"}]}
        errores = contracts.validate_hallazgos(datos)
        self.assertTrue(any("componente" in e for e in errores), errores)

    def test_guardado_id_con_formato_invalido_falla(self):
        errores = contracts.validate_hallazgos(_guardado(id="uno"))
        self.assertTrue(any("id" in e for e in errores), errores)

    def test_no_dict_falla(self):
        self.assertEqual(contracts.validate_hallazgos([]), ["hallazgos: requerido, objeto JSON"])
        self.assertEqual(
            contracts.validate_propuesta_hallazgos("x"), ["hallazgos: requerido, objeto JSON"])


class TestReincide(unittest.TestCase):
    def test_propuesta_sin_reincide_sigue_valida(self):
        self.assertEqual(contracts.validate_propuesta_hallazgos(copy.deepcopy(PROPUESTA_OK)), [])

    def test_propuesta_con_reincide_valido(self):
        datos = copy.deepcopy(PROPUESTA_OK)
        datos["hallazgos"][0]["reincide"] = "ISR-109204-P5/fase_1/h2"
        self.assertEqual(contracts.validate_propuesta_hallazgos(datos), [])

    def test_reincide_mal_formado(self):
        for malo in ("ISR-1/fase_1", r"ISR-1\fase_1\h1", "T/fase_1/h1\n", "", 7):
            datos = copy.deepcopy(PROPUESTA_OK)
            datos["hallazgos"][0]["reincide"] = malo
            errores = contracts.validate_propuesta_hallazgos(datos)
            self.assertTrue(any(e.startswith("hallazgos[0].reincide:") for e in errores),
                            (malo, errores))

    def test_referencia_rechaza_ticket_que_se_sale_de_la_carpeta(self):
        for malo in (r"..\..\x/fase_1/h1", "../x/fase_1/h1", "a.b/fase_1/h1", "..x/fase_1/h1"):
            with self.subTest(ref=malo):
                self.assertIsNone(contracts.RE_REFERENCIA.fullmatch(malo))
                datos = copy.deepcopy(PROPUESTA_OK)
                datos["hallazgos"][0]["reincide"] = malo
                self.assertTrue(contracts.validate_propuesta_hallazgos(datos))

    def test_referencia_acepta_ids_reales(self):
        for bueno in ("ISR-109204-P5/fase_1/h2", "ISR-111269-T10/fase_12/h10", "T/fase_1/h1"):
            self.assertIsNotNone(contracts.RE_REFERENCIA.fullmatch(bueno), bueno)

    def test_hallazgos_guardado_acepta_reincide(self):
        self.assertEqual(
            contracts.validate_hallazgos(_guardado(reincide="ISR-109204-P5/fase_1/h2")), [])
        errores = contracts.validate_hallazgos(_guardado(reincide="x"))
        self.assertTrue(any(e.startswith("hallazgos[0].reincide:") for e in errores), errores)

    def test_hallazgos_humano_valida_reincide(self):
        base = {"id": "h1", "origen": "humano", "estado": "aprobado", "leccion": "Revisar X"}
        datos = {"ticket_id": "T", "fase_id": "fase_1",
                 "hallazgos": [{**base, "reincide": "T-1/fase_2/h3"}]}
        self.assertEqual(contracts.validate_hallazgos(datos), [])
        datos["hallazgos"][0]["reincide"] = "x"
        errores = contracts.validate_hallazgos(datos)
        self.assertTrue(any(e.startswith("hallazgos[0].reincide:") for e in errores), errores)


if __name__ == "__main__":
    unittest.main()


class TestFormaDelTicket(unittest.TestCase):
    """Revisión del paso 6, #6: una sola forma de id, sin '\n' final ni puntos."""

    def test_el_id_no_acepta_un_salto_de_linea_final(self):
        self.assertIsNone(contracts.RE_TICKET_ID.match("ISR-2\n"))
        self.assertIsNone(contracts.RE_REFERENCIA.match("ISR-2/fase_1/h1\n"))

    def test_la_referencia_del_cli_usa_la_misma_forma(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "harness" / "hooks"))
        import cli
        for ref in ("T.1/fase_1/h1", "TÑ/fase_1/h1", "ISR-1/fase_1/h1\n"):
            with self.subTest(ref=ref):
                self.assertIsNone(cli.RE_REF_HALLAZGO.match(ref))
        self.assertIsNotNone(cli.RE_REF_HALLAZGO.match("ISR-109204-P11/fase_1/h1"))


OBJECION_OK = {"fase_id": "fase_1", "tipo": "requerimiento_sin_cubrir",
               "detalle": "Ninguna fase muestra el mensaje de error que pide el ticket",
               "evidencia": 'ticket.md: "Si se guarda vacío mostrar un mensaje"'}


class TestAuditoriaDelPlan(unittest.TestCase):
    def errores(self, **cambios) -> list[str]:
        datos = {"ticket_id": "ISR-110722", "aprobado": False, "objeciones": [OBJECION_OK]}
        datos.update(cambios)
        return contracts.validate_auditoria_plan(datos, PLAN_OK)

    def test_una_auditoria_que_rechaza_con_sus_objeciones_es_valida(self):
        self.assertEqual(self.errores(), [])

    def test_una_auditoria_que_aprueba_sin_objeciones_es_valida(self):
        self.assertEqual(self.errores(aprobado=True, objeciones=[]), [])

    def test_aprobar_con_objeciones_no_es_valido(self):
        self.assertTrue(self.errores(aprobado=True))

    def test_rechazar_sin_decir_por_que_no_es_valido(self):
        self.assertTrue(self.errores(objeciones=[]))

    def test_aprobado_es_booleano(self):
        self.assertTrue(self.errores(aprobado="no"))

    def test_una_objecion_puede_ser_sobre_el_plan_entero(self):
        self.assertEqual(self.errores(objeciones=[dict(OBJECION_OK, fase_id="plan")]), [])

    def test_una_objecion_nombra_una_fase_del_plan(self):
        errores = self.errores(objeciones=[dict(OBJECION_OK, fase_id="fase_9")])
        self.assertTrue(any("fase_9" in e for e in errores), errores)

    def test_el_tipo_de_objecion_sale_de_la_lista(self):
        self.assertTrue(self.errores(objeciones=[dict(OBJECION_OK, tipo="no_me_gusta")]))

    def test_una_objecion_sin_evidencia_no_es_objecion(self):
        for campo in ("detalle", "evidencia"):
            with self.subTest(campo=campo):
                self.assertTrue(self.errores(objeciones=[dict(OBJECION_OK, **{campo: " "})]))

    def test_lo_que_no_es_un_objeto_se_rechaza_sin_reventar(self):
        self.assertTrue(contracts.validate_auditoria_plan([], PLAN_OK))
        self.assertTrue(self.errores(objeciones=["mal"]))
