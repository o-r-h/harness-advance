"""Dónde quedó el ticket activo y qué sigue, leído solo del disco.

Una sesión nueva, o una que viene de compactar, no recuerda la conversación: lo que
necesita para retomar está en `.harness/`. Este módulo lo junta en una hoja corta
—plan, fases, a quién le toca y cuál es el siguiente paso— y no escribe nada. Un
archivo de estado que no se puede leer se dice, nunca tumba la hoja.

Lo usan el subcomando `estado`, el hook `SessionStart` y, para el texto del
siguiente paso, el hook `Stop`.
"""
from __future__ import annotations

from pathlib import Path

from . import ajustes, auditoria_plan, contracts, harness, plan_aprobado
from . import hallazgos as lib_hallazgos

AGENTE, HUMANO = "agente", "humano"
SIN_PLAN, ILEGIBLE, SIN_AUDITAR, CON_OBJECIONES = ("sin_plan", "ilegible", "sin_auditar",
                                                   "con_objeciones")
AUDITADO, CAMBIADO, APROBADO = "auditado", "cambiado", "aprobado"
SIN_ABRIR = "sin_abrir"

# Qué le toca al agente en cada estado en que el ciclo corre.
SIGUIENTE_PASO = {
    "en_ejecucion": "termina el trabajo de la fase y corre 'cli.py run-checks'",
    "en_verificacion": "invoca al escéptico y registra su veredicto con "
                       "'cli.py record-veredicto'",
    "en_correccion": "aplica la corrección leyendo el historial_fallos completo, "
                     "y vuelve a correr 'cli.py run-checks'",
}
# El paso de "El ciclo de una fase" (skill ticket-loop) desde el que se retoma.
_PASO_DE_LA_SKILL = {"en_ejecucion": 2, "en_correccion": 2, "en_verificacion": 5}

_PLAN = {
    SIN_PLAN: "sin plan",
    ILEGIBLE: "plan.json no se puede leer",
    SIN_AUDITAR: "sin auditar",
    CON_OBJECIONES: "con objeciones del auditor, sin aprobar",
    AUDITADO: "auditado, espera la aprobación del humano",
    CAMBIADO: "cambió después de que el humano lo aprobó",
    APROBADO: "aprobado",
}
_TOPE_NOTA, _TOPE_TITULO = 200, 60


def _json(ruta: Path) -> dict | None:
    """El objeto JSON de ese archivo; None si no está o no se puede leer."""
    try:
        datos = harness.read_json(ruta)
    except (OSError, ValueError):
        return None
    return datos if isinstance(datos, dict) else None


def _corto(valor, tope: int = _TOPE_NOTA) -> str:
    texto = " ".join(str(valor).split())
    return texto if len(texto) <= tope else texto[:tope - 1] + "…"


def _fase(raiz: Path, ticket_id: str, del_plan: dict) -> tuple[dict, dict | None]:
    """(lo que la hoja dice de la fase, su fase_state.json si se pudo leer)."""
    ruta = harness.fase_dir(raiz, ticket_id, del_plan["id"]) / "fase_state.json"
    linea = {"id": del_plan["id"], "titulo": _corto(del_plan.get("titulo", ""), _TOPE_TITULO),
             "estado": SIN_ABRIR, "intento": None, "max": None}
    if not ruta.is_file():
        return linea, None
    estado = _json(ruta)
    if estado is None or contracts.validate_fase_state(estado):
        return {**linea, "estado": ILEGIBLE}, None
    return {**linea, "estado": estado["estado"], "intento": estado["intento_actual"],
            "max": estado["max_reintentos"]}, estado


def _pendientes(raiz: Path) -> int:
    """Hallazgos del proyecto que el humano todavía no resolvió."""
    total = 0
    for archivo in harness.tickets_dir(raiz).glob("*/fase_*/hallazgos.json"):
        lista = (_json(archivo) or {}).get("hallazgos")
        total += sum(1 for h in lista if isinstance(h, dict)
                     and h.get("estado") == "propuesto") if isinstance(lista, list) else 0
    return total


def _nota_del_ultimo_fallo(estado: dict) -> list[str]:
    fallos = estado.get("historial_fallos") or []
    if not fallos:
        return []
    ultimo = fallos[-1]
    return [f"Último fallo ({ultimo.get('origen', '?')}, intento "
            f"{ultimo.get('intento', '?')}): {_corto(ultimo.get('razon', ''))}"]


def _notas_del_intento(raiz: Path, ticket_id: str, estado: dict) -> list[str]:
    notas = _nota_del_ultimo_fallo(estado)
    reapertura = (estado.get("reaperturas") or [None])[-1]
    if reapertura and reapertura.get("intento") == estado["intento_actual"]:
        notas.append(f"Reabierta por el humano para este intento: "
                     f"{_corto(reapertura.get('motivo', ''))}")
    carpeta = harness.intento_dir(raiz, ticket_id, estado["fase_id"], estado["intento_actual"])
    ensayos = (_json(carpeta / contracts.ARCHIVO_ENSAYO) or {}).get("numero")
    if isinstance(ensayos, int) and not isinstance(ensayos, bool):
        notas.append(f"Ensayos de este intento: {ensayos}/{ajustes.limite(raiz, 'ensayos')}")
    return notas


def _falta_el_reflector(raiz: Path, ticket_id: str, fase_id: str) -> bool:
    return not lib_hallazgos.ruta(raiz, ticket_id, fase_id).is_file()


def datos(project_root: str | Path, sesion: str | None = None) -> dict:
    """La hoja como datos. `sesion` es quien pregunta: si la fase en ciclo la conduce
    otra sesión, se avisa."""
    raiz = Path(project_root)
    d = {"ticket_id": None, "plan": None, "fases": [], "fase_id": None, "turno": HUMANO,
         "siguiente": "abre un ticket con /ticket-abrir", "notas": [],
         "hallazgos_pendientes": 0}
    actual = _json(harness.current_pointer_path(raiz)) or {}
    ticket_id = actual.get("ticket_id")
    if not isinstance(ticket_id, str) or not contracts.RE_TICKET_ID.match(ticket_id):
        return d
    carpeta = harness.ticket_dir(raiz, ticket_id)
    d.update(ticket_id=ticket_id, hallazgos_pendientes=_pendientes(raiz))

    def queda(turno: str, siguiente: str, **mas) -> dict:
        d.update(turno=turno, siguiente=siguiente, **mas)
        return d

    if not (carpeta / "plan.json").is_file():
        return queda(AGENTE, "genera el plan con la skill task-planner y valídalo (skill "
                             "ticket-loop, 'Al abrir un ticket', desde el paso 4)",
                     plan=SIN_PLAN)
    plan = _json(carpeta / "plan.json")
    del_plan = [f for f in (plan or {}).get("fases") or [] if isinstance(f, dict)
                and isinstance(f.get("id"), str) and contracts.RE_FASE_ID.match(f["id"])]
    if not del_plan:
        return queda(HUMANO, "plan.json no se puede leer o no trae fases: 'validate "
                             "--contrato plan' dice qué falla; no abras ninguna fase así",
                     plan=ILEGIBLE)
    leidas = [_fase(raiz, ticket_id, f) for f in del_plan]
    d["fases"] = [linea for linea, _ in leidas]
    estados = {linea["id"]: estado for linea, estado in leidas}

    aprobacion = plan_aprobado.estado(carpeta, plan)
    if aprobacion == plan_aprobado.CAMBIADO:
        return queda(HUMANO, "plan.json cambió después de que el humano lo aprobó: él lo "
                             "devuelve a como estaba o lo aprueba de nuevo con /plan-ok",
                     plan=CAMBIADO)
    if aprobacion == plan_aprobado.SIN_APROBAR:
        auditoria = auditoria_plan.situacion(carpeta, plan)
        if auditoria == auditoria_plan.SIN_AUDITAR:
            return queda(AGENTE, "valida el plan y pásalo por el auditor (skill ticket-loop, "
                                 "'Al abrir un ticket', pasos 5 y 6)", plan=SIN_AUDITAR)
        objetado = auditoria == auditoria_plan.CON_OBJECIONES
        if objetado and auditoria_plan.en_este_ciclo(carpeta) < ajustes.limite(
                raiz, "rondas_auditoria"):
            return queda(AGENTE, "corrige el plan según las objeciones del auditor y vuelve "
                                 "a auditarlo (references/auditar-plan.md)",
                         plan=CON_OBJECIONES)
        return queda(HUMANO, "muéstrale al humano la salida de 'resumen-plan' y espera: el "
                             "plan lo aprueba él con /plan-ok",
                     plan=CON_OBJECIONES if objetado else AUDITADO)
    d["plan"] = APROBADO

    por_id = {linea["id"]: linea for linea in d["fases"]}
    foco = por_id.get(actual.get("fase_id"))
    if foco and foco["estado"] == "aprobada":
        if _falta_el_reflector(raiz, ticket_id, foco["id"]):
            return queda(AGENTE, f"cierra {foco['id']}: invoca al reflector y registra su "
                                 f"propuesta con 'record-hallazgos' "
                                 f"(references/cerrar-fase.md)", fase_id=foco["id"])
        foco = None
    aprobadas = {linea["id"] for linea in d["fases"] if linea["estado"] == "aprobada"}
    if foco is None:
        dependencias = {f["id"]: [x for x in f.get("depende_de") or [] if isinstance(x, str)]
                        for f in del_plan}
        sin_aprobar = [linea for linea in d["fases"] if linea["estado"] != "aprobada"]
        foco = next((linea for linea in sin_aprobar
                     if all(x in aprobadas for x in dependencias[linea["id"]])),
                    sin_aprobar[0] if sin_aprobar else None)
    if foco is None:
        return queda(HUMANO, "todas las fases están aprobadas: el ticket está completo")

    fase_id, situacion_fase, estado = foco["id"], foco["estado"], estados[foco["id"]]
    d["fase_id"] = fase_id
    if situacion_fase in (SIN_ABRIR, "pendiente"):
        if not aprobadas:
            return queda(HUMANO, f"abre la primera fase con /fase {fase_id}")
        return queda(HUMANO, f"abre la fase siguiente con /fase {fase_id}, mejor en una "
                             f"sesión nueva (o tras /clear): lo que hace falta está en "
                             f"disco, y la conversación de la fase anterior solo estorba")
    if situacion_fase == ILEGIBLE:
        return queda(HUMANO, f"el fase_state.json de {fase_id} no se puede leer: no lo "
                             f"arregles a mano; muéstraselo al humano")
    if situacion_fase in contracts.ESTADOS_EN_CICLO:
        d["notas"] += _notas_del_intento(raiz, ticket_id, estado)
        duena = actual.get("sesion")
        if (sesion and isinstance(duena, str) and duena and duena != sesion
                and actual.get("fase_id") == fase_id):
            d["notas"].append("La conducía otra sesión. Si sigue abierta, no la retomes "
                              "desde aquí: dos sesiones sobre la misma fase se pisan.")
        return queda(AGENTE, f"{SIGUIENTE_PASO[situacion_fase]} (skill ticket-loop, 'El "
                             f"ciclo de una fase', paso {_PASO_DE_LA_SKILL[situacion_fase]})")
    if situacion_fase == "esperando_humano":
        guion = (harness.intento_dir(raiz, ticket_id, fase_id, estado["intento_actual"])
                 / "prueba_manual.md")
        if guion.is_file():
            d["notas"].append(f"Guion de prueba: {guion}")
        return queda(HUMANO, "el humano corre la prueba manual y responde /fase-ok o "
                             "/fase-fallo; hasta entonces nadie toca el código")
    if situacion_fase == "pausada":
        pausa = (estado.get("pausas") or [{}])[-1]
        d["notas"].append(f"Pausada el {pausa.get('fecha', '?')}: "
                          f"{_corto(pausa.get('motivo', ''))}")
        return queda(HUMANO, f"se retoma con /fase {fase_id}, en el mismo intento")
    # Solo queda 'escalado'.
    d["notas"] += _nota_del_ultimo_fallo(estado)
    if _falta_el_reflector(raiz, ticket_id, fase_id):
        d["notas"].append("Falta el cierre de la fase: reflector y 'record-hallazgos' "
                          "(references/cerrar-fase.md).")
    return queda(HUMANO, "decide el humano: /fase-reabrir \"<qué cambia en el intento>\", "
                         "cambiar el plan y aprobarlo con /plan-ok, o dejarla escalada")


def _linea_de_fase(fase: dict, es_el_foco: bool) -> str:
    if fase["estado"] == SIN_ABRIR:
        detalle = "sin abrir"
    elif fase["estado"] == ILEGIBLE:
        detalle = "fase_state.json ilegible"
    elif fase["estado"] == "aprobada":
        detalle = "aprobada"
    else:
        detalle = f"{fase['estado']}, intento {fase['intento']}/{fase['max']}"
    titulo = f" — {fase['titulo']}" if fase["titulo"] else ""
    return f"{'> ' if es_el_foco else '  '}{fase['id']}{titulo}: {detalle}"


def render(d: dict) -> str:
    """La hoja como texto: corta, porque un hook la mete al contexto del modelo."""
    if d["ticket_id"] is None:
        return ("HARNESS · No hay ticket activo en este proyecto.\n"
                f"Siguiente paso: {d['siguiente']}.\n")
    lineas = [f"HARNESS · ticket {d['ticket_id']}", f"Plan: {_PLAN[d['plan']]}"]
    lineas += [_linea_de_fase(f, f["id"] == d["fase_id"]) for f in d["fases"]]
    lineas += d["notas"]
    lineas.append(f"Le toca a: el {d['turno']}")
    lineas.append(f"Siguiente paso: {d['siguiente']}.")
    if d["hallazgos_pendientes"]:
        lineas.append(f"Hallazgos sin resolver: {d['hallazgos_pendientes']} (los lista "
                      f"'hallazgos-pendientes'; no bloquean)")
    return "\n".join(lineas) + "\n"
