#!/usr/bin/env python3
"""Único punto de mutación del estado del harness.

Todo lo que cambie un contador, un estado o un archivo de estado pasa por
aquí. El modelo invoca estos subcomandos; no escribe el estado a mano.
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime, timezone
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import consumo as lib_consumo, marcas as lib_marcas  # noqa: E402
from lib import (ajustes, anfitrion, biblioteca, checks, cierre as lib_cierre, contracts,
                 curacion as lib_curacion, doctor, ensayos, gitdiff,
                 hallazgos as lib_hallazgos,  # noqa: E402
                 harness, piezas as lib_piezas, plan_aprobado, plugins, prueba_asistida,
                 anclajes, auditoria_plan,
                 prueba_manual,
                 senales, situacion, state, verificacion)
import report  # noqa: E402

VALIDADORES = {
    "ticket_context": contracts.validate_ticket_context,
    "prueba_asistida": contracts.validate_prueba_asistida,
    "plan": contracts.validate_plan,
    "checks": contracts.validate_checks_result,
    "veredicto": contracts.validate_veredicto,
    "fase_state": contracts.validate_fase_state,
    "hallazgos": contracts.validate_hallazgos,
}


def _forzar_utf8_en_salidas() -> None:
    """Los mensajes del harness van en español y salen por tuberías.

    En Windows la tubería hereda cp1252 y un acento se vuelve ilegible —o
    indescifrable— para quien lea la salida. Esto reconfigura solo stdout y
    stderr del CLI; nunca la lectura de archivos del proyecto, que conserva
    su respaldo cp1252.
    """
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def _error(mensaje: str) -> int:
    sys.stderr.write(f"HARNESS · {mensaje}\n")
    return 1


def resolver_proyecto(valor: str | None) -> Path:
    """Raíz del proyecto: la indicada, o la deducida del directorio actual."""
    base = Path(valor) if valor else Path.cwd()
    raiz = harness.find_project_root(base)
    return raiz if raiz is not None else base.resolve()


def _leer_ticket_activo(raiz: Path) -> tuple[str, dict] | None:
    actual = harness.read_current(raiz)
    if not actual or not actual.get("ticket_id"):
        return None
    ruta = harness.ticket_dir(raiz, actual["ticket_id"]) / "ticket_context.json"
    if not ruta.is_file():
        return None
    return actual["ticket_id"], harness.read_json(ruta)


# Estados en que el ejecutor está trabajando la fase y los checks tienen sentido.
EN_CICLO = contracts.ESTADOS_EN_CICLO


def _fase_corriendo(raiz: Path) -> tuple[str, str, str] | None:
    """(ticket_id, fase_id, estado) de la fase de current.json si está en ciclo."""
    actual = harness.read_current(raiz)
    if not actual or not actual.get("ticket_id") or not actual.get("fase_id"):
        return None
    ticket_id, fase_id = actual["ticket_id"], actual["fase_id"]
    estado = state.leer_fase(raiz, ticket_id, fase_id)
    if estado is None or estado["estado"] not in EN_CICLO:
        return None
    return ticket_id, fase_id, estado["estado"]


def _reglas_o_nada(raiz: Path) -> dict | None:
    try:
        reglas = harness.load_rules(raiz)
    except (OSError, ValueError):
        return None
    return reglas if isinstance(reglas, dict) else None


def cmd_open_ticket(args) -> int:
    raiz = resolver_proyecto(args.project)
    if args.ticket_id is None:
        # El id lo arma el CLI con el prefijo del perfil: la skill no conoce la
        # convención de ningún proyecto.
        try:
            args.ticket_id = contracts.id_de_ticket(_reglas_o_nada(raiz), args.nroticket)
        except ValueError as error:
            return _error(str(error))
    if not RE_TICKET_ID.match(args.ticket_id):
        return _error(f"el id de ticket '{args.ticket_id}' no es válido: usa solo letras, "
                      f"dígitos, '-' o '_' (sin acentos ni puntos), empezando por letra o "
                      f"dígito; las referencias TICKET/fase_N/hN lo exigen")
    corriendo = _fase_corriendo(raiz)
    if corriendo:
        return _error(f"la fase '{corriendo[1]}' del ticket '{corriendo[0]}' está en estado "
                      f"'{corriendo[2]}': pausala con /fase-pausa o ciérrala antes de abrir "
                      f"un ticket")
    ctx = {
        "ticket_id": args.ticket_id,
        "nroticket": args.nroticket,
        "desarrollador": args.desarrollador,
        "fecha": args.fecha,
        "perfil": args.perfil,
    }
    errores = contracts.validate_ticket_context(ctx)
    if errores:
        return _error("ticket_context inválido: " + "; ".join(errores))

    carpeta = harness.ticket_dir(raiz, args.ticket_id)
    harness.write_json(carpeta / "ticket_context.json", ctx)
    if not (carpeta / "ticket_state.json").is_file():
        harness.write_json(carpeta / "ticket_state.json",
                           {"ticket_id": args.ticket_id, "fase_actual": None,
                            "fases_aprobadas": []})
    harness.write_current(raiz, args.ticket_id, None)
    print(f"Ticket {args.ticket_id} abierto en {carpeta}")
    _avisar_setup_de_prueba(raiz)
    # ZCode carga los agentes del perfil de otra carpeta: su copia sigue a la fuente.
    for mensaje in anfitrion.sincronizar_agentes(raiz):
        print(mensaje)
    return 0


def _avisar_setup_de_prueba(raiz: Path) -> None:
    """Aviso, nunca bloqueo: sin setup el guion funciona igual, todo para el humano."""
    config, errores = prueba_asistida.estado(raiz)
    if errores:
        print(f"Aviso: {prueba_asistida.ARCHIVO} inválido ({'; '.join(errores)}). "
              f"Corre /harness-setup para rehacerlo.")
    elif config is None:
        print("Aviso: la prueba asistida no está configurada en este proyecto. Corre "
              "/harness-setup una vez; sin eso, todos los pasos del guion son del humano.")
    else:
        # Un deploy pudo traer un probador genérico nuevo: el del proyecto se pone al día.
        _decir(prueba_asistida.sincronizar_agente(raiz, config))


def _decir(mensaje: str | None) -> None:
    if mensaje:
        print(mensaje)


def cmd_open_fase(args) -> int:
    raiz = resolver_proyecto(args.project)
    activo = _leer_ticket_activo(raiz)
    if activo is None:
        return _error("no hay ticket activo: corre primero 'open-ticket'")
    ticket_id, _ = activo

    corriendo = _fase_corriendo(raiz)
    if corriendo and corriendo[1] != args.fase:
        return _error(f"la fase '{corriendo[1]}' está en estado '{corriendo[2]}': pausala "
                      f"con /fase-pausa o ciérrala antes de abrir '{args.fase}'")

    ruta_plan = harness.ticket_dir(raiz, ticket_id) / "plan.json"
    plan, _, error = _plan_del_ticket(raiz, ticket_id)
    if plan is None:
        return _error(error)
    sin_aprobar = _plan_sin_aprobar(raiz, ticket_id, plan)
    if sin_aprobar:
        return _error(sin_aprobar)

    fase = next((f for f in plan["fases"] if f["id"] == args.fase), None)
    if fase is None:
        return _error(f"la fase '{args.fase}' no existe en plan.json")

    for dependencia in fase.get("depende_de") or []:
        previo = state.leer_fase(raiz, ticket_id, dependencia)
        if previo is None or previo["estado"] != "aprobada":
            actual = previo["estado"] if previo else "sin abrir"
            return _error(f"la fase '{args.fase}' depende de '{dependencia}', "
                          f"que está en estado '{actual}' y no 'aprobada'")

    existente = state.leer_fase(raiz, ticket_id, fase["id"])
    if existente is not None and existente["estado"] == "escalado":
        return _error(f"la fase '{fase['id']}' está escalada (agotó sus "
                      f"{existente['max_reintentos']} intentos): no corre otro intento "
                      f"hasta que el humano la reabra con /fase-reabrir <motivo>")
    if existente is not None and existente["estado"] == "pausada":
        estado = state.reanudar_fase(raiz, ticket_id, fase["id"])
        resumen = f"reanudada en estado '{estado['estado']}'"
    else:
        estado = state.abrir_fase(raiz, ticket_id, fase)
        resumen = f"en estado '{estado['estado']}'"
    harness.write_current(raiz, ticket_id, fase["id"])
    state.marcar_fase_actual(raiz, ticket_id, fase["id"])
    base = _guardar_base(raiz, harness.fase_dir(raiz, ticket_id, fase["id"]))
    print(f"Fase {fase['id']} {resumen}, "
          f"intento {estado['intento_actual']}/{estado['max_reintentos']}")
    reapertura = (estado.get("reaperturas") or [None])[-1]
    if reapertura and reapertura["intento"] == estado["intento_actual"]:
        print(f"Reabierta por el humano para este intento: {reapertura['motivo']}")
    if base.get("commit"):
        print(f"Base del cambio: {base['commit']} (el diff de la fase lo escribe "
              f"'run-checks' en {ARCHIVO_DIFF})")
    if base.get("sucios"):
        print(f"Aviso: al abrir la fase había {len(base['sucios'])} archivo(s) sin "
              f"commitear. No cuentan como cambio de esta fase mientras sigan igual; "
              f"si la fase los toca, solo cuenta lo que ella agregue.")
    print(f"Ejecutor: {fase.get('agente_ejecutor') or 'el agente del perfil'}")
    if (ruta_plan.parent / "ticket.md").is_file():
        print(f"Requerimiento: {ruta_plan.parent / 'ticket.md'} (se pasa la ruta, "
              f"no un resumen)")
    return 0


def _plan_del_ticket(raiz: Path, ticket_id: str) -> tuple[dict | None, dict | None, str]:
    """(plan, reglas, error): el plan.json del ticket, ya validado contra su contrato,
    el perfil y `ticket.md`. Con error, el plan es None."""
    ruta_plan = harness.ticket_dir(raiz, ticket_id) / "plan.json"
    if not ruta_plan.is_file():
        return None, None, (f"falta {ruta_plan}: el planner debe emitir plan.json "
                            f"antes de abrir una fase")
    plan = harness.read_json(ruta_plan)
    con_perfil = harness.find_project_root(raiz) is not None
    reglas = harness.load_rules(raiz) if con_perfil else None
    agentes = harness.list_agents(raiz) if con_perfil else None
    errores = contracts.validate_plan(plan, reglas, agentes, _requerimiento(ruta_plan))
    if errores:
        return None, reglas, "plan.json inválido: " + "; ".join(errores)
    return plan, reglas, ""


def _plan_sin_aprobar(raiz: Path, ticket_id: str, plan: dict | None = None) -> str:
    """"" si el plan vigente es el que aprobó el humano; si no, por qué no vale.

    El plan decide qué se verifica en cada fase y si lleva prueba manual: si pudiera
    cambiar a mitad del ticket, la verificación la fijaría quien es verificado."""
    carpeta = harness.ticket_dir(raiz, ticket_id)
    if plan is None:
        plan = harness.read_json(carpeta / "plan.json")
    situacion = plan_aprobado.estado(carpeta, plan)
    if situacion == plan_aprobado.SIN_APROBAR:
        return (f"el plan de '{ticket_id}' no está aprobado: ninguna fase se abre hasta "
                f"que el humano lo revise (plan.md y 'resumen-plan') y lo apruebe con "
                f"/plan-ok")
    if situacion == plan_aprobado.CAMBIADO:
        return ("plan.json cambió después de que el humano lo aprobó: lo que se "
                "ejecutaría ya no es lo que revisó. El humano lo revisa y lo aprueba de "
                "nuevo con /plan-ok, o plan.json vuelve a como estaba. No se gastó "
                "ningún intento")
    return ""


def _anclajes_rotos(raiz: Path, ticket_id: str, plan: dict) -> list[str]:
    """Los anclajes `verificado` que no existen, sin contar las fases ya abiertas."""
    abiertas = {f["id"] for f in plan["fases"]
                if state.leer_fase(raiz, ticket_id, f["id"]) is not None}
    return anclajes.rotos(plan, raiz, omitir=abiertas)


def _sin_anclaje(rotos: list[str]) -> str:
    return ("; ".join(rotos) + ". 'verificado' es lo que se leyó en el código: corrige "
            "la referencia (archivo:línea, desde la raíz del proyecto) o márcalo "
            "'por_confirmar'")


def _imprimir_resumen(raiz: Path, ticket_id: str, plan: dict, reglas: dict | None) -> None:
    carpeta = harness.ticket_dir(raiz, ticket_id)
    print(f"Plan de {ticket_id}: {len(plan['fases'])} fase(s)")
    print("\n".join(plan_aprobado.resumen(plan, reglas,
                                          _anclajes_rotos(raiz, ticket_id, plan))))
    print("\n".join(auditoria_plan.lineas(
        carpeta, plan, ajustes.limite(raiz, "rondas_auditoria"))))


def _plan_activo(args) -> tuple[Path, str, dict, dict | None] | str:
    """(raíz, ticket, plan, reglas) del ticket activo con su plan válido, o el error."""
    raiz = resolver_proyecto(args.project)
    activo = _leer_ticket_activo(raiz)
    if activo is None:
        return "no hay ticket activo: corre primero 'open-ticket'"
    plan, reglas, error = _plan_del_ticket(raiz, activo[0])
    return error if plan is None else (raiz, activo[0], plan, reglas)


def cmd_resumen_plan(args) -> int:
    """Solo lectura: lo que el plan decide en cada fase y si está aprobado."""
    activo = _plan_activo(args)
    if isinstance(activo, str):
        return _error(activo)
    raiz, ticket_id, plan, reglas = activo
    carpeta = harness.ticket_dir(raiz, ticket_id)
    _imprimir_resumen(raiz, ticket_id, plan, reglas)
    situacion = plan_aprobado.estado(carpeta, plan)
    fecha = plan_aprobado.fecha_de_la_ultima(carpeta)
    if situacion == plan_aprobado.APROBADO:
        print(f"Plan aprobado el {fecha}.")
    elif situacion == plan_aprobado.CAMBIADO:
        print(f"El plan cambió después de la aprobación del {fecha}: no vale hasta que "
              f"el humano lo apruebe de nuevo con /plan-ok.")
    else:
        print("Plan sin aprobar: el humano lo aprueba con /plan-ok.")
    return 0


def cmd_aprobar_plan(args) -> int:
    activo = _plan_activo(args)
    if isinstance(activo, str):
        return _error(activo)
    raiz, ticket_id, plan, reglas = activo
    carpeta = harness.ticket_dir(raiz, ticket_id)
    if plan_aprobado.estado(carpeta, plan) == plan_aprobado.APROBADO:
        _imprimir_resumen(raiz, ticket_id, plan, reglas)
        print(f"El plan de {ticket_id} ya estaba aprobado, sin cambios desde entonces.")
        return 0

    motivo = (args.sin_auditar or "").strip()
    if args.sin_auditar is not None and not motivo:
        return _error("--sin-auditar exige el motivo: queda anotado en la aprobación")
    rotos = _anclajes_rotos(raiz, ticket_id, plan)
    if rotos:
        return _error("el plan no se aprueba con anclajes inventados: " + _sin_anclaje(rotos))
    auditoria = auditoria_plan.situacion(carpeta, plan)
    if auditoria == auditoria_plan.SIN_AUDITAR and not motivo:
        return _error("este plan no pasó por el auditor: nadie más que quien lo escribió "
                      "lo revisó. Se audita con el subagente 'auditor' y 'record-auditoria'; "
                      "si el humano decide aprobarlo así, lo dice él: /plan-ok sin-auditar "
                      "<motivo>")

    anotado = {"auditoria": auditoria,
               "rondas_auditoria": len(auditoria_plan.rondas(carpeta))}
    if auditoria == auditoria_plan.SIN_AUDITAR:
        anotado["sin_auditar_motivo"] = motivo
    plan_aprobado.aprobar(carpeta, plan, _hoy(), **anotado)
    _imprimir_resumen(raiz, ticket_id, plan, reglas)
    print(f"Plan de {ticket_id} aprobado. Queda congelado: si plan.json cambia, hay "
          f"que aprobarlo de nuevo. Ya se puede abrir una fase con /fase fase_N.")
    return 0


def cmd_record_auditoria(args) -> int:
    """Registra lo que dijo el auditor del plan tal como está. El ir y venir con el
    planner tiene tope: al llegar, lo que quede sin resolver lo decide el humano."""
    activo = _plan_activo(args)
    if isinstance(activo, str):
        return _error(activo)
    raiz, ticket_id, plan, _ = activo
    carpeta = harness.ticket_dir(raiz, ticket_id)
    datos = harness.read_json(Path(args.archivo))
    errores = contracts.validate_auditoria_plan(datos, plan)
    if errores:
        return _error("auditoria_plan inválido: " + "; ".join(errores))
    if datos["ticket_id"] != ticket_id:
        return _error(f"la auditoría es del ticket '{datos['ticket_id']}' y el ticket "
                      f"activo es '{ticket_id}'")
    previa = auditoria_plan.de_este_plan(carpeta, plan)
    if previa is not None:
        return _error(f"este plan ya se auditó (ronda {previa.get('ronda', '?')}): el "
                      f"mismo plan no se audita dos veces. Si tiene objeciones, se "
                      f"corrige el plan o las decide el humano")
    tope = ajustes.limite(raiz, "rondas_auditoria")
    if auditoria_plan.en_este_ciclo(carpeta) >= tope:
        return _error(f"tope de {tope} rondas de auditoría alcanzado: el plan ya no "
                      f"vuelve al auditor. Lo decide el humano, con 'resumen-plan' "
                      f"delante")

    ronda = auditoria_plan.registrar(carpeta, plan, datos, _hoy())
    cabecera = f"Auditoría del plan, ronda {ronda['ronda']} de {tope}"
    if ronda["aprobado"]:
        print(f"{cabecera}: sin objeciones. Muéstrale el plan al humano con "
              f"'resumen-plan'; lo aprueba él.")
        return 0
    cuantas = len(ronda["objeciones"])
    print(f"{cabecera}: {cuantas} objeci{'ón' if cuantas == 1 else 'ones'}:")
    print("\n".join(auditoria_plan.lineas_de_objeciones(ronda)))
    faltan = tope - ronda["ronda"]
    if faltan:
        print(f"Corrige el plan solo en lo que señalan, valídalo y audítalo de nuevo "
              f"(quedan {faltan} ronda{'' if faltan == 1 else 's'}). Una objeción que no "
              f"compartes no se discute con el auditor: se la dejas al humano.")
    else:
        print("Tope de rondas alcanzado: no corrijas más ni vuelvas a auditar. Las "
              "objeciones van al humano tal cual, con 'resumen-plan'; decide él.")
    return 0


def cmd_doctor(args) -> int:
    """Solo lectura: no pasa por resolver_proyecto para no inventar un proyecto."""
    lineas = doctor.revisar(Path(args.project) if args.project else Path.cwd(),
                            Path(args.settings) if args.settings else None,
                            Path(args.fuente) if args.fuente else None)
    print(doctor.render(lineas))
    return 1 if any(nivel == doctor.FALLA for nivel, _, _ in lineas) else 0


def _requerimiento(ruta_plan: Path) -> str | None:
    """El texto de ticket.md, hermano de plan.json; None si no está."""
    archivo = Path(ruta_plan).resolve().parent / "ticket.md"
    return gitdiff.read_text(archivo) if archivo.is_file() else None


def cmd_validate(args) -> int:
    validador = VALIDADORES[args.contrato]
    datos = harness.read_json(Path(args.archivo))
    if args.contrato == "plan":
        raiz = resolver_proyecto(args.project)
        con_perfil = harness.find_project_root(raiz) is not None
        reglas = harness.load_rules(raiz) if con_perfil else None
        agentes = harness.list_agents(raiz) if con_perfil else None
        errores = validador(datos, reglas, agentes, _requerimiento(Path(args.archivo)))
        if not errores:
            rotos = _anclajes_rotos(raiz, datos["ticket_id"], datos)
            if rotos:
                errores = [_sin_anclaje(rotos)]
    else:
        errores = validador(datos)
    if errores:
        return _error(f"{args.contrato} inválido: " + "; ".join(errores))
    print(f"{args.contrato}: válido")
    return 0


def _fase_activa(raiz: Path) -> tuple[str, dict, dict, dict] | None:
    """(ticket_id, ctx, fase_del_plan, fase_state) de la fase activa."""
    actual = harness.read_current(raiz)
    if not actual or not actual.get("ticket_id") or not actual.get("fase_id"):
        return None
    ticket_id, fase_id = actual["ticket_id"], actual["fase_id"]
    carpeta = harness.ticket_dir(raiz, ticket_id)
    if not (carpeta / "ticket_context.json").is_file() or not (carpeta / "plan.json").is_file():
        return None
    ctx = harness.read_json(carpeta / "ticket_context.json")
    plan = harness.read_json(carpeta / "plan.json")
    fase = next((f for f in plan["fases"] if f["id"] == fase_id), None)
    estado = state.leer_fase(raiz, ticket_id, fase_id)
    if fase is None or estado is None:
        return None
    return ticket_id, ctx, fase, estado


def cmd_pausar_fase(args) -> int:
    raiz = resolver_proyecto(args.project)
    activa = _fase_activa(raiz)
    if activa is None:
        return _error("no hay fase activa que pausar: corre 'open-fase'")
    ticket_id, _, fase, _ = activa
    estado = state.pausar_fase(raiz, ticket_id, fase["id"],
                               motivo=args.motivo or "sin motivo", fecha=_hoy())
    print(f"Fase {fase['id']} pausada, intento {estado['intento_actual']}/"
          f"{estado['max_reintentos']}")
    print(f"Para retomarla: /fase {fase['id']} (ticket {ticket_id})")
    return 0


def cmd_reabrir_fase(args) -> int:
    raiz = resolver_proyecto(args.project)
    activo = _leer_ticket_activo(raiz)
    if activo is None:
        return _error("no hay ticket activo: corre primero 'open-ticket'")
    ticket_id, _ = activo
    fase_id = args.fase or (harness.read_current(raiz) or {}).get("fase_id")
    if not fase_id:
        return _error("no hay fase activa: di cuál reabrir con --fase fase_N")

    corriendo = _fase_corriendo(raiz)
    if corriendo and corriendo[1] != fase_id:
        return _error(f"la fase '{corriendo[1]}' está en estado '{corriendo[2]}': pausala "
                      f"con /fase-pausa o ciérrala antes de reabrir '{fase_id}'")
    plan, _, error = _plan_del_ticket(raiz, ticket_id)
    if plan is None:
        return _error(error)
    sin_aprobar = _plan_sin_aprobar(raiz, ticket_id, plan)
    if sin_aprobar:
        return _error(sin_aprobar)
    if not any(f["id"] == fase_id for f in plan["fases"]):
        return _error(f"la fase '{fase_id}' no existe en plan.json")

    estado = state.reabrir_fase(raiz, ticket_id, fase_id, args.motivo or "", _hoy(),
                                args.intentos)
    harness.write_current(raiz, ticket_id, fase_id)
    state.marcar_fase_actual(raiz, ticket_id, fase_id)
    _actualizar_cierre(raiz, ticket_id, fase_id, solo_cerrada=False)
    dados = estado["reaperturas"][-1]["intentos"]
    print(f"Fase {fase_id} reabierta en estado '{estado['estado']}', intento "
          f"{estado['intento_actual']}/{estado['max_reintentos']} "
          f"({dados} intento(s) más)")
    print(f"Motivo: {estado['reaperturas'][-1]['motivo']}")
    print(f"Para retomarla: /fase {fase_id} (ticket {ticket_id})")
    return 0


# Lo que el harness escribe en el proyecto mientras una fase está abierta: no es
# parte del cambio de la fase, así que no mueve la huella.
FUERA_DE_LA_HUELLA = (".harness/", ".claude/biblioteca/",
                      f".claude/{lib_piezas.ARCHIVO}",
                      f".claude/{prueba_asistida.ARCHIVO}",
                      f".claude/{ajustes.ARCHIVO}",
                      f".claude/agents/{prueba_asistida.AGENTE}")


def _fuera_de_la_huella() -> tuple[str, ...]:
    """Lo mismo, más lo que el anfitrión exija: en ZCode, `.zcode/agents/`, que son
    copias generadas de piezas que ya están en la huella por su fuente en `.claude/`."""
    if anfitrion.actual() == anfitrion.ZCODE:
        return FUERA_DE_LA_HUELLA + (anfitrion.agentes_del_proyecto(anfitrion.ZCODE) + "/",)
    return FUERA_DE_LA_HUELLA


def _actualizar_cierre(raiz: Path, ticket_id: str, fase_id: str,
                       solo_cerrada: bool = True) -> Path | None:
    """Rearma `cierre.md` de la fase. Es una hoja derivada: si no se puede escribir
    avisa y sigue, porque el estado que importa ya quedó guardado."""
    try:
        if solo_cerrada and not lib_cierre.datos(raiz, ticket_id, fase_id)["cerrada"]:
            return None
        return lib_cierre.escribir(raiz, ticket_id, fase_id)
    except (OSError, ValueError) as error:
        sys.stderr.write(f"HARNESS · no se pudo escribir el cierre de {ticket_id}/{fase_id}: "
                         f"{error}\n")
        return None


def _decir_cierre(raiz: Path, ticket_id: str, fase_id: str) -> None:
    """Para el momento en que la fase se cierra: rearma el cierre y dice dónde quedó."""
    archivo = _actualizar_cierre(raiz, ticket_id, fase_id)
    if archivo is not None:
        print(f"Cierre de la fase: {archivo}")


def _guardar_foto_de_piezas(raiz: Path, fase: dict, destino: Path) -> None:
    """Con qué versión del agente, de las reglas y de los checks corrió el intento."""
    try:
        harness.write_json(destino / lib_piezas.ARCHIVO,
                           lib_piezas.foto(raiz, fase.get("agente_ejecutor")))
    except OSError as error:
        sys.stderr.write(f"HARNESS · no se pudo guardar la foto de las piezas: {error}\n")


ARCHIVO_BASE = "base.json"
CARPETA_SUCIOS = "base_sucios"
ARCHIVO_DIFF = "cambio.diff"


def _guardar_base(raiz: Path, carpeta_fase: Path) -> dict:
    """Anota desde dónde se mide el cambio de la fase. Solo la primera vez: reabrir,
    reanudar o reintentar no mueven el punto de partida."""
    archivo = carpeta_fase / ARCHIVO_BASE
    if not archivo.is_file():
        harness.write_json(archivo, gitdiff.base_de_fase(
            raiz, _fuera_de_la_huella(), carpeta_fase / CARPETA_SUCIOS))
    return harness.read_json(archivo)


def _base(carpeta_fase: Path) -> dict | None:
    """La base de la fase, con la carpeta de las copias de lo que ya estaba sin
    commitear; None en una fase abierta antes de que existiera (se mide contra
    HEAD, como antes)."""
    archivo = carpeta_fase / ARCHIVO_BASE
    try:
        datos = harness.read_json(archivo) if archivo.is_file() else None
    except (OSError, ValueError):
        return None
    if not isinstance(datos, dict):
        return None
    return {**datos, "instantaneas": str(carpeta_fase / CARPETA_SUCIOS)}


def _huella(raiz: Path, base: dict | None) -> dict[str, str] | None:
    return gitdiff.huella_cambio(raiz, _fuera_de_la_huella(), base)


def _cambio_desde_los_checks(raiz: Path, carpeta: Path) -> str:
    """Los archivos que ya no son los que vio `run-checks` en este intento; "" si ninguno.

    Sin git, o con un checks.json anterior a la huella, no hay con qué comparar.
    """
    archivo = carpeta / "checks.json"
    if not archivo.is_file():
        return ""
    guardada = harness.read_json(archivo).get("huella_cambio")
    actual = _huella(raiz, _base(carpeta.parent))
    if not isinstance(guardada, dict) or actual is None:
        return ""
    cambios = gitdiff.diferencias_de_huella(guardada, actual)
    return ", ".join(cambios[:8]) + (f" y {len(cambios) - 8} más" if len(cambios) > 8 else "")


# Cuántas veces puede el ejecutor correr los checks sin entregar, por intento. Con tope:
# sin él, un fallo de check nunca costaría nada y el ciclo no tendría dónde parar. El
# tope es `ensayos` en los ajustes del proyecto; sin ajustes, contracts.MAX_ENSAYOS.
ARCHIVO_ENSAYO = contracts.ARCHIVO_ENSAYO


def _bloqueantes_de(archivo: Path) -> set[str]:
    """Los ids de los checks que fallaron con severidad 'error' en ese checks.json."""
    try:
        datos = harness.read_json(archivo) if archivo.is_file() else {}
    except (OSError, ValueError):
        return set()
    checks_previos = datos.get("checks") if isinstance(datos, dict) else None
    return {str(c.get("id")) for c in checks_previos or []
            if isinstance(c, dict) and c.get("resultado") == "fallo"
            and c.get("severidad") == "error"}


def _fallaron_en_la_entrega_anterior(raiz: Path, ticket_id: str, estado: dict) -> set[str]:
    """Los checks que hicieron fallar la entrega del intento anterior.

    Es con lo que se compara la regla de parada. Una reapertura corta la cuenta: el
    intento que abrió el humano no repite nada."""
    intento = estado["intento_actual"]
    reapertura = (estado.get("reaperturas") or [None])[-1]
    if intento < 2 or (reapertura and reapertura.get("intento") == intento):
        return set()
    return _bloqueantes_de(
        harness.intento_dir(raiz, ticket_id, estado["fase_id"], intento - 1) / "checks.json")


def _ensayos_hechos(destino: Path) -> int:
    try:
        numero = harness.read_json(destino / ARCHIVO_ENSAYO).get("numero")
    except (OSError, ValueError, AttributeError):
        return 0
    return numero if isinstance(numero, int) and not isinstance(numero, bool) else 0


def _cerrar_ensayo(destino: Path, resultado: dict, numero: int, tope: int,
                   bloqueantes: list[dict], sin_correr: list[dict],
                   ya_fallaron: set[str]) -> int:
    """Un ensayo dice lo mismo que diría la entrega y no mueve nada: ni el intento, ni
    el estado de la fase, ni el `checks.json` que juzga el escéptico."""
    harness.write_json(destino / ARCHIVO_ENSAYO, {**resultado, "numero": numero})
    # El último es para el ejecutor; el historial, para el reflector y el cierre.
    ensayos.agregar(destino, resultado, numero)
    print(f"ENSAYO {numero}/{tope}: {resultado['resultado']} — {len(bloqueantes)} "
          f"error(es) bloqueante(s); no se gastó intento ni se entregó la fase → "
          f"{destino / ARCHIVO_ENSAYO}")
    for h in (bloqueantes + sin_correr)[:20]:
        detalle = (str(h.get("detalle") or "").strip().splitlines() or ["?"])[-1]
        marca = " (no pudo correr)" if h.get("resultado") == "error_check" else ""
        print(f"  - {h['id']}{marca}: {detalle}")
    repetidos = sorted(ya_fallaron & {h["id"] for h in bloqueantes})
    if repetidos:
        print(f"Aviso: {', '.join(repetidos)} ya falló en el intento anterior. Si vuelve a "
              f"fallar al entregar, la fase escala aunque queden intentos.")
    quedan = tope - numero
    if bloqueantes:
        print(f"Corrige y vuelve a ensayar ({quedan} ensayo(s) más en este intento), o "
              f"entrega con 'run-checks'.")
        return 1
    if sin_correr:
        print("Hay checks que no pudieron correr: al entregar con 'run-checks' la fase "
              "no avanza hasta que corran o el humano acepte seguir sin ellos.")
        return 3
    print("Limpio. Entrega con 'run-checks'.")
    return 0


def _anotar_correccion(raiz: Path, ticket_id: str, fase_id: str, estado: dict,
                       huella: dict | None) -> None:
    """Al entregar un intento que sigue a un fallo, deja en ese fallo qué archivos
    cambiaron respecto a la entrega que falló. Lo deriva el CLI de las dos huellas: no
    depende de que alguien se acuerde de escribirlo."""
    anterior = estado["intento_actual"] - 1
    if huella is None or not any(
            f.get("intento") == anterior and not f.get("correccion_aplicada")
            for f in estado["historial_fallos"]):
        return
    previo = harness.intento_dir(raiz, ticket_id, fase_id, anterior) / "checks.json"
    antes = harness.read_json(previo).get("huella_cambio") if previo.is_file() else None
    if isinstance(antes, dict):
        state.anotar_correccion(raiz, ticket_id, fase_id, anterior,
                                lib_cierre.texto_de_cambios(antes, huella))


def cmd_run_checks(args) -> int:
    raiz = resolver_proyecto(args.project)
    activa = _fase_activa(raiz)
    if activa is None:
        return _error("no hay fase activa con plan y contexto: corre 'open-fase'")
    ticket_id, ctx, fase, estado = activa
    if estado["estado"] not in EN_CICLO:
        return _error(f"la fase '{fase['id']}' está en estado '{estado['estado']}': los "
                      f"checks se corren mientras la fase está en ejecución o en corrección")
    ensayo = bool(getattr(args, "ensayo", False))
    destino = harness.intento_dir(raiz, ticket_id, fase["id"], estado["intento_actual"])
    if ensayo:
        if (args.aceptar_sin_verificar or "").strip():
            return _error("--ensayo no entrega la fase: --aceptar-sin-verificar solo vale "
                          "al entregar con 'run-checks'")
        if estado["estado"] == "en_verificacion":
            return _error(f"la fase '{fase['id']}' está en estado 'en_verificacion': ya se "
                          f"entregó; se ensaya mientras se ejecuta o se corrige")
        if _ensayos_hechos(destino) >= ajustes.limite(raiz, "ensayos"):
            return _error(f"ya van {_ensayos_hechos(destino)} ensayos en el intento "
                          f"{estado['intento_actual']}: el siguiente paso es entregar con "
                          f"'run-checks', que sí cuenta")
    sin_aprobar = _plan_sin_aprobar(raiz, ticket_id)
    if sin_aprobar:
        return _error(sin_aprobar)
    harness.marcar_sesion(raiz)
    reglas = harness.load_rules(raiz)

    resueltos, sin_obligatorio, desconocidos = contracts.checks_de_la_fase(fase, reglas)
    hallazgos: list[dict] = []
    for nombre in sin_obligatorio:
        hallazgos.append({"id": nombre, "resultado": "error_check", "severidad": "error",
                          "detalle": f"'{nombre}' está en checks_obligatorios de rules.json "
                                     f"pero no existe como check ni como grupo: no se "
                                     f"verificó"})
    for nombre in desconocidos:
        hallazgos.append({"id": nombre, "resultado": "error_check", "severidad": "error",
                          "detalle": f"'{nombre}' no existe como check ni como grupo "
                                     f"en rules.json"})

    base = _base(harness.fase_dir(raiz, ticket_id, fase["id"]))
    commit_base = base.get("commit") if base else None
    if commit_base and not gitdiff.existe_commit(raiz, commit_base):
        hallazgos.append({"id": "base_de_fase", "resultado": "error_check",
                          "severidad": "error",
                          "detalle": f"el commit en que se abrió la fase ({commit_base[:10]}) "
                                     f"ya no existe en el repo: el cambio se midió contra "
                                     f"HEAD, y lo commiteado desde entonces quedó sin revisar"})

    archivos = gitdiff.archivos_modificados(raiz, base)
    declarativos = [c for c in resueltos if c not in (reglas.get("checks_estructurales") or [])]
    de_reglas: list[dict] = []
    for archivo in archivos:
        de_reglas += checks.run_file_checks(raiz, archivo, reglas, ctx, solo=declarativos,
                                            base=base)
    hallazgos += de_reglas + checks.reglas_limpias(declarativos, de_reglas, len(archivos),
                                                   reglas)

    hallazgos += verificacion.hallazgos(raiz, archivos, fase, reglas)

    estructurales = plugins.cargar_checks_estructurales(raiz)
    for nombre in resueltos:
        if nombre in estructurales:
            hallazgos += plugins.ejecutar(nombre, estructurales[nombre], raiz, archivos, ctx)
        elif nombre in (reglas.get("checks_estructurales") or []):
            hallazgos.append({"id": nombre, "resultado": "error_check", "severidad": "error",
                              "detalle": f"rules.json declara el check estructural "
                                         f"'{nombre}' pero no existe .claude/checks/"
                                         f"{nombre}.py: no se verificó"})

    bloqueantes = [h for h in hallazgos
                   if h.get("resultado") == "fallo" and h.get("severidad") == "error"]
    sin_correr = [h for h in hallazgos if h.get("resultado") == "error_check"]
    resultado = {
        "fase_id": fase["id"],
        "intento": estado["intento_actual"],
        "resultado": contracts.resultado_de_checks(hallazgos),
        "base_commit": commit_base,
        "huella_cambio": _huella(raiz, base),
        "checks": hallazgos if hallazgos else [{"id": "sin_hallazgos", "resultado": "ok"}],
    }
    # Seguir sin un check que no corrió lo decide el humano, con su motivo. No tapa un
    # fallo: con errores bloqueantes la fase falla igual.
    motivo = (args.aceptar_sin_verificar or "").strip()
    aceptado = resultado["resultado"] == "no_verificado" and bool(motivo)
    if aceptado:
        resultado["sin_verificar_aceptado"] = {
            "motivo": motivo, "checks": sorted({h["id"] for h in sin_correr})}
    errores_contrato = contracts.validate_checks_result(resultado)
    if errores_contrato:
        return _error("checks.json generado es inválido (bug del harness): "
                      + "; ".join(errores_contrato))

    ya_fallaron = _fallaron_en_la_entrega_anterior(raiz, ticket_id, estado)
    if ensayo:
        return _cerrar_ensayo(destino, resultado, _ensayos_hechos(destino) + 1,
                              ajustes.limite(raiz, "ensayos"),
                              bloqueantes, sin_correr, ya_fallaron)

    harness.write_json(destino / "checks.json", resultado)
    _guardar_foto_de_piezas(raiz, fase, destino)
    _anotar_correccion(raiz, ticket_id, fase["id"], estado, resultado["huella_cambio"])
    print(f"checks: {resultado['resultado']} — {len(bloqueantes)} error(es) bloqueante(s), "
          f"{len([h for h in hallazgos if h.get('resultado') != 'ok']) - len(bloqueantes)} "
          f"no bloqueante(s) → {destino / 'checks.json'}")
    if resultado["huella_cambio"] is not None:
        # El diff que juzga el escéptico lo escribe el CLI, con la misma medida que la
        # huella: no depende de cómo lo arme el agente.
        (destino / ARCHIVO_DIFF).write_text(
            gitdiff.diff_de_fase(raiz, list(resultado["huella_cambio"]), base),
            encoding="utf-8")
        print(f"Diff de la fase: {destino / ARCHIVO_DIFF}")

    # Un check que no pudo correr no es un fallo del código (no gasta intento) ni una
    # verificación (la fase no avanza): se arregla lo que le impidió correr, o el
    # humano acepta seguir sin él.
    if resultado["resultado"] == "no_verificado" and not aceptado:
        # De un traceback basta la última línea, que es la excepción.
        detalle = "; ".join(
            f"{h['id']}: {(str(h.get('detalle') or '').strip().splitlines() or ['?'])[-1]}"
            for h in sin_correr)
        sys.stderr.write(
            f"HARNESS · {len(sin_correr)} check(s) no pudieron correr: {detalle}.\n"
            f"Lo que debían comprobar quedó sin comprobar. La fase sigue en "
            f"'{estado['estado']}' y no se gastó ningún intento.\n"
            f"Arregla lo que les impidió correr (el entorno, el perfil, la base de la "
            f"fase) y vuelve a correr 'run-checks'. No toques el check para que pase.\n"
            f"Si no se puede arreglar, el humano decide si se sigue sin esa "
            f"verificación: run-checks --aceptar-sin-verificar \"<motivo>\" (queda "
            f"registrado en checks.json y el escéptico lo ve).\n")
        return 3
    if aceptado:
        print(f"Aviso: la fase sigue sin {len(sin_correr)} check(s) que no corrieron, "
              f"aceptado por el humano: {motivo}")

    # Un fallo de checks es un intento perdido, igual que un rechazo del escéptico:
    # el contador lo lleva el CLI, no la memoria del modelo.
    if not bloqueantes:
        state.set_estado(raiz, ticket_id, fase["id"], "en_verificacion")
        return 0
    razon = "; ".join(f"{h['id']}: {h.get('detalle', '')}" for h in bloqueantes)
    # Regla de parada: el mismo check en dos entregas seguidas dice que insistir no lo
    # arregla. Lo decide una comparación de ids, no la memoria del modelo.
    repetidos = sorted(ya_fallaron & {h["id"] for h in bloqueantes})
    if repetidos:
        razon += f" — repite el fallo del intento anterior en: {', '.join(repetidos)}"
    nuevo = state.registrar_fallo(raiz, ticket_id, fase["id"], "check", razon,
                                  escalar=bool(repetidos))
    print(f"Fallo registrado. Estado: {nuevo['estado']}, "
          f"intento {nuevo['intento_actual']}/{nuevo['max_reintentos']}")
    if repetidos:
        print(f"Regla de parada: {', '.join(repetidos)} falló en dos entregas seguidas. "
              f"La fase escala sin gastar los intentos que quedaban: el humano decide "
              f"si la reabre con /fase-reabrir y qué cambia.")
    _decir_cierre(raiz, ticket_id, fase["id"])
    return 1


def cmd_record_veredicto(args) -> int:
    raiz = resolver_proyecto(args.project)
    activa = _fase_activa(raiz)
    if activa is None:
        return _error("no hay fase activa: corre 'open-fase'")
    ticket_id, _, fase, estado = activa
    if estado["estado"] == "pausada":
        return _error(f"la fase '{fase['id']}' está pausada: reanúdala con "
                      f"/fase {fase['id']}")
    sin_aprobar = _plan_sin_aprobar(raiz, ticket_id)
    if sin_aprobar:
        return _error(sin_aprobar)
    # El veredicto juzga lo que pasó los checks: sin checks de este intento, o con
    # el código cambiado después, no hay sobre qué juzgar.
    if estado["estado"] != "en_verificacion":
        return _error(f"la fase '{fase['id']}' está en estado '{estado['estado']}': el "
                      f"veredicto se registra en 'en_verificacion', después de un "
                      f"'run-checks' sin errores en este intento")
    destino = harness.intento_dir(raiz, ticket_id, fase["id"], estado["intento_actual"])
    if not (destino / "checks.json").is_file():
        return _error(f"falta {destino / 'checks.json'}: corre 'run-checks' antes del "
                      f"escéptico")
    cambio = _cambio_desde_los_checks(raiz, destino)
    if cambio:
        return _error(f"el código cambió después de 'run-checks': {cambio}. El escéptico "
                      f"juzgó un cambio que ya no es el actual. Vuelve a correr "
                      f"'run-checks' y al escéptico; no se gastó ningún intento. (Los "
                      f"archivos de trabajo del ciclo van dentro de .harness/)")

    veredicto = harness.read_json(Path(args.archivo))
    errores = contracts.validate_veredicto(veredicto)
    if errores:
        return _error("veredicto inválido: " + "; ".join(errores))
    if veredicto["fase_id"] != fase["id"]:
        return _error(f"el veredicto dice fase '{veredicto['fase_id']}' pero la fase "
                      f"activa es '{fase['id']}'")

    if (args.modelo_esceptico or "").strip():  # en blanco se ignora: dejaría un veredicto inválido
        veredicto["juicio_esceptico"]["modelo"] = args.modelo_esceptico.strip()
    harness.write_json(destino / "veredicto.json", veredicto)

    if not veredicto["juicio_esceptico"]["aprobado"]:
        razon = "; ".join(veredicto["juicio_esceptico"]["razones_rechazo"])
        nuevo = state.registrar_fallo(raiz, ticket_id, fase["id"], "esceptico", razon)
        print(f"Escéptico rechazó. Estado: {nuevo['estado']}, "
              f"intento {nuevo['intento_actual']}/{nuevo['max_reintentos']}")
        _decir_cierre(raiz, ticket_id, fase["id"])
        return 0

    if (fase.get("prueba_manual") or {}).get("requerida"):
        state.set_estado(raiz, ticket_id, fase["id"], "esperando_humano")
        print("Escéptico aprobó. Falta la prueba manual: responde con "
              "/fase-ok o /fase-fallo <paso> \"<observación>\".")
        return 0

    state.aprobar_fase(raiz, ticket_id, fase["id"])
    print("Escéptico aprobó y la fase no requería prueba manual: fase aprobada.")
    _decir_cierre(raiz, ticket_id, fase["id"])
    return 0


# Alias de modelo que acepta el subagente de Claude Code (parámetro `model`).
MODELOS_CLAUDE = anfitrion.ALIAS_CLAUDE
# Lo que imprime `modelo-esceptico` en ZCode cuando el escéptico no fija modelo.
HEREDA_LA_SESION = "hereda la sesión"


def cmd_modelo_esceptico(args) -> int:
    """Modelo con el que juzga el escéptico: quien juzga no debe compartir los puntos
    ciegos de quien hizo el trabajo.

    manda el que fija el perfil. Si no lo fija: en Claude Code juzga Sonnet (u Opus si
    el ejecutor ya es Sonnet) y el modelo se pasa al invocar al subagente; en ZCode la
    invocación no admite modelo, así que dice con cuál juzga el `skeptic` instalado.
    """
    raiz = resolver_proyecto(args.project)
    reglas = harness.load_rules(raiz) if (raiz / ".claude" / "rules.json").is_file() else {}
    config = reglas.get("esceptico") if isinstance(reglas, dict) else None
    if config is not None and not isinstance(config, dict):
        return _error('rules.json: "esceptico" debe ser un objeto, por ejemplo '
                      '{"modelo": "opus"}')
    fijado = (config or {}).get("modelo")
    if fijado is not None and not anfitrion.modelo_valido(fijado):
        return _error(f"rules.json: esceptico.modelo '{fijado}' no es un alias de Claude "
                      f"({', '.join(MODELOS_CLAUDE)}) ni proveedor/modelo")
    # Lo que el humano fijó para este proyecto manda sobre lo que trae el perfil.
    del_proyecto = ajustes.modelo(raiz, "esceptico")
    origen = "rules.json fija esceptico.modelo"
    if del_proyecto is not None:
        fijado, origen = del_proyecto, f"{ajustes.ARCHIVO} fija el modelo del escéptico en"

    en_zcode = anfitrion.actual() == anfitrion.ZCODE
    instalado = anfitrion.modelo_del_esceptico_instalado() if en_zcode else None
    if fijado is not None:
        if en_zcode and instalado != fijado:
            # Ignorarlo haría creer que juzga un modelo que no es.
            return _error(f"{origen} '{fijado}', pero el escéptico "
                          f"instalado juzga con "
                          f"'{instalado or HEREDA_LA_SESION}': en ZCode el modelo sale de la "
                          f"definición del agente. Vuelve a desplegar con "
                          f"-ModeloEsceptico {fijado}")
        modelo = fijado
    elif not en_zcode:
        modelo = "opus" if anfitrion.familia(args.ejecutor) == "sonnet" else "sonnet"
    else:
        # Sin agente instalado no se sabe; afirmar un alias de Claude sería falso.
        modelo = ("desconocido" if instalado is None else
                  HEREDA_LA_SESION if anfitrion.hereda_en_zcode(instalado) else instalado)
    print(modelo)

    if not en_zcode:
        if fijado is not None and anfitrion.familia(modelo) == anfitrion.familia(args.ejecutor):
            # Fijarlo es decisión del proyecto; que coincida con quien ejecutó se dice.
            sys.stderr.write(
                f"Aviso: el escéptico tiene fijado el mismo modelo que ejecutó la fase "
                f"({anfitrion.familia(modelo)}): quien juzga comparte sus puntos ciegos.\n")
        return 0
    sys.stderr.write(
        f"En ZCode el subagente `skeptic` toma el modelo de su definición: invócalo sin "
        f"pasarle `model`, y registra ese valor: record-veredicto --archivo <ruta> "
        f"--modelo-esceptico {modelo}.\n")
    if modelo == "desconocido":
        sys.stderr.write("Aviso: no se encontró el agente `skeptic` instalado junto al CLI, "
                         "así que no se puede decir con qué modelo juzga. Vuelve a correr "
                         "el despliegue del harness.\n")
    elif modelo == HEREDA_LA_SESION:
        sys.stderr.write(
            "Aviso: el escéptico hereda el modelo de la sesión, así que puede juzgar con "
            "el mismo modelo que ejecutó. Para fijar otro, vuelve a desplegar con "
            "-ModeloEsceptico <proveedor/modelo>.\n")
    elif anfitrion.familia(modelo) == anfitrion.familia(args.ejecutor):
        sys.stderr.write(
            f"Aviso: el escéptico juzga con el mismo modelo que ejecutó la fase "
            f"({anfitrion.familia(modelo)}): quien juzga no debe compartir sus puntos "
            f"ciegos.\n")
    return 0


def cmd_modelo_agente(args) -> int:
    """Con qué modelo invocar a un subagente del harness: el que fijan los ajustes del
    proyecto, o nada si vale el de su definición. Solo el modelo va a stdout."""
    raiz = resolver_proyecto(args.project)
    if args.rol == "esceptico":
        return _error("el modelo del escéptico depende de quién ejecutó la fase: "
                      "pregúntalo con 'modelo-esceptico --ejecutor <modelo>'")
    _, errores = ajustes.estado(raiz)
    if errores:
        sys.stderr.write(f"Aviso: {'; '.join(errores)}. No vale ningún ajuste: invoca a "
                         f"`{ajustes.AGENTE[args.rol]}` sin `model` y díselo al humano.\n")
        return 0
    fijado = ajustes.modelo(raiz, args.rol)
    if anfitrion.actual() == anfitrion.ZCODE:
        sys.stderr.write(
            f"En ZCode el subagente `{ajustes.AGENTE[args.rol]}` toma el modelo de su "
            f"definición: invócalo sin pasarle `model`."
            + (f" Los ajustes del proyecto piden '{fijado}' y aquí no se aplican: díselo "
               f"al humano." if fijado else "") + "\n")
        return 0
    if fijado is None:
        sys.stderr.write(f"Sin modelo fijado para `{ajustes.AGENTE[args.rol]}`: invócalo "
                         f"sin `model`, con el de su definición.\n")
        return 0
    print(fijado)
    return 0


def cmd_ajustes(args) -> int:
    """Muestra los ajustes del proyecto o, con `clave=valor`, los cambia. Cambiarlos es
    del humano: la guardia solo deja pasar los valores que él tecleó."""
    raiz = resolver_proyecto(args.project)
    if not (raiz / ".claude" / harness.PROFILE_MARKER).is_file():
        return _error(f"no hay .claude/{harness.PROFILE_MARKER} en {raiz}: despliega el "
                      f"perfil del proyecto antes de ajustarlo")
    archivo = ajustes.ruta(raiz)
    config, errores = ajustes.estado(raiz)
    if args.restablecer:
        if args.pares:
            return _error("--restablecer va solo: quita todos los ajustes del proyecto")
        archivo.unlink(missing_ok=True)
        print(f"Ajustes del proyecto restablecidos: se quitó {archivo}.")
        print(ajustes.resumen(None))
        return 0
    if errores:
        return _error("; ".join(errores) + ". Así no vale ningún ajuste del proyecto. "
                      "Vuelve a lo de siempre con /harness-ajustes --restablecer")
    if not args.pares:
        print(ajustes.resumen(config))
        print("Se cambian con /harness-ajustes clave=valor (o clave=defecto), que "
              "escribe el humano.")
        return 0
    nuevo, errores = ajustes.aplicar(config or {}, args.pares)
    if errores:
        return _error("; ".join(errores))
    if nuevo:
        harness.write_json(archivo, nuevo)
        print(f"Ajustes guardados en {archivo}")
    else:
        archivo.unlink(missing_ok=True)
        print("Sin ajustes propios: el proyecto vuelve a lo de siempre.")
    print(ajustes.resumen(nuevo))
    if nuevo.get("modelos") and anfitrion.actual() == anfitrion.ZCODE:
        print("Aviso: en ZCode cada subagente toma el modelo de su definición y estos no "
              "se aplican desde aquí. Para cambiarlo hay que volver a desplegar "
              "(-ModeloEsceptico para el escéptico).")
    return 0


def cmd_generar_prueba(args) -> int:
    raiz = resolver_proyecto(args.project)
    activa = _fase_activa(raiz)
    if activa is None:
        return _error("no hay fase activa: corre 'open-fase'")
    ticket_id, _, fase, estado = activa
    if estado["estado"] == "pausada":
        return _error(f"la fase '{fase['id']}' está pausada: reanúdala con "
                      f"/fase {fase['id']}")
    pasos = harness.read_json(Path(args.pasos_json))
    errores = prueba_manual.validar_pasos(pasos)
    if errores:
        return _error("; ".join(errores))
    n_agente, n_humano = prueba_manual.contar(pasos)
    config, errores_config = prueba_asistida.estado(raiz)
    destino = harness.intento_dir(raiz, ticket_id, fase["id"], estado["intento_actual"])
    destino.mkdir(parents=True, exist_ok=True)
    archivo = destino / "prueba_manual.md"
    archivo.write_text(
        prueba_manual.render(fase, estado["intento_actual"], pasos,
                             ajustes.limite(raiz, "devoluciones_probador")),
        encoding="utf-8")
    # Copia estructurada para el probador: los pasos con su 'quien', sin el markdown.
    harness.write_json(destino / "prueba_pasos.json", pasos)
    print(f"Guion de prueba escrito en {archivo}")
    print(f"Pasos: {n_agente} del probador, {n_humano} del humano.")
    if n_agente and errores_config:
        print(f"Aviso: {prueba_asistida.ARCHIVO} inválido ({'; '.join(errores_config)}). "
              f"Corre /harness-setup para rehacerlo: el probador no sabe qué base usar "
              f"ni qué herramientas tiene prohibidas.")
    elif n_agente and config is None:
        print("Aviso: la prueba asistida no está configurada (/harness-setup): el "
              "probador no sabe qué base usar ni qué herramientas tiene prohibidas.")
    elif n_agente and config.get("navegador") is None:
        print("Aviso: proyecto sin navegador: el probador corre solo los pasos de "
              "consulta o de API y marca 'no ejecutado' los que necesiten navegador.")
    if n_agente:
        print(f"Siguiente: invoca al subagente 'probador' con {destino} y "
              f"{prueba_asistida.ruta(raiz)}, y registra lo que entregue con "
              f"'record-probador'")
    return 0


def _una_linea(valor) -> str:
    return " ".join(str(valor or "").split())


def cmd_record_probador(args) -> int:
    """Lo que el probador vio en cada paso. Una falla devuelve la fase a corrección sin
    esperar al humano; aprobar sigue siendo solo del humano."""
    raiz = resolver_proyecto(args.project)
    activa = _fase_activa(raiz)
    if activa is None:
        return _error("no hay fase activa: corre 'open-fase'")
    ticket_id, _, fase, estado = activa
    if estado["estado"] != "esperando_humano":
        return _error(f"la fase '{fase['id']}' está en estado '{estado['estado']}': lo que "
                      f"vio el probador se registra en 'esperando_humano', después de "
                      f"'generar-prueba'")
    carpeta = harness.intento_dir(raiz, ticket_id, fase["id"], estado["intento_actual"])
    ruta_guion = carpeta / "prueba_pasos.json"
    if not ruta_guion.is_file():
        return _error(f"falta {ruta_guion}: corre 'generar-prueba' antes del probador")
    guion = harness.read_json(ruta_guion)
    if not prueba_manual.contar([p for p in guion if isinstance(p, dict)])[0]:
        return _error("el guion de este intento no tiene pasos del probador: no hay nada "
                      "que registrar")
    entrada = harness.read_json(Path(args.archivo))
    errores = contracts.validate_resultado_probador(entrada, guion)
    if errores:
        return _error("resultado del probador inválido: " + "; ".join(errores))

    pasos = [{"numero": p["numero"], "resultado": p["resultado"],
              "visto": _una_linea(p.get("visto"))}
             for p in sorted(entrada["pasos"], key=lambda p: p["numero"])]
    archivo = carpeta / contracts.ARCHIVO_PROBADOR
    harness.write_json(archivo, {"fase_id": fase["id"], "intento": estado["intento_actual"],
                                 "pasos": pasos})
    conteo = {r: sum(1 for p in pasos if p["resultado"] == r)
              for r in sorted({p["resultado"] for p in pasos})}
    print("Probador: " + ", ".join(f"{n} {r}" for r, n in conteo.items()) + f" → {archivo}")

    fallas = [p for p in pasos if p["resultado"] == "falla"]
    sin_probar = [p for p in pasos if p["resultado"] not in ("pasa", "falla")]
    if sin_probar:
        print("Le quedan al humano, además de sus pasos: "
              + ", ".join(f"paso {p['numero']} ({p['resultado']})" for p in sin_probar) + ".")
    if not fallas:
        print("Sin fallas del probador. El veredicto es del humano: /fase-ok o "
              "/fase-fallo <paso> \"<observación>\".")
        return 0

    detalle = "; ".join(
        f"paso {p['numero']} ({_una_linea(guion[p['numero'] - 1].get('paso'))}) — esperado: "
        f"{_una_linea(guion[p['numero'] - 1].get('esperado'))}; visto: {p['visto']}"
        for p in fallas)
    tope = ajustes.limite(raiz, "devoluciones_probador")
    usadas = sum(1 for f in estado["historial_fallos"] if f.get("origen") == "probador")
    if usadas >= tope:
        print(f"El probador vio fallar: {detalle}.")
        porque = (f"Ya devolvió esta fase {usadas} veces, que es su tope" if tope else
                  "En este proyecto el probador no devuelve la fase (devoluciones_probador=0)")
        print(f"{porque}: esta falla no se "
              f"registra sola. Decide el humano con la evidencia: /fase-fallo <paso> "
              f"\"<observación>\" o /fase-ok.")
        return 0
    nuevo = state.registrar_fallo(raiz, ticket_id, fase["id"], "probador",
                                  f"probador: falló el {detalle}", sin_gastar=True)
    print(f"El probador vio fallar: {detalle}.")
    print(f"La fase vuelve a corrección sin esperar al humano, y no gasta un intento del "
          f"plan (devolución {usadas + 1}/{tope} del probador). Estado: {nuevo['estado']}, "
          f"intento {nuevo['intento_actual']}/{nuevo['max_reintentos']}")
    return 0


def cmd_setup_prueba(args) -> int:
    raiz = resolver_proyecto(args.project)
    if not (raiz / ".claude" / harness.PROFILE_MARKER).is_file():
        return _error(f"no hay .claude/{harness.PROFILE_MARKER} en {raiz}: despliega el "
                      f"perfil del proyecto antes del setup")
    decide_navegador = args.navegador is not None or args.sin_navegador
    decide_base = args.base is not None or args.sin_base
    if not decide_navegador and not decide_base:
        config, errores = prueba_asistida.estado(raiz)
        if errores:
            return _error("; ".join(errores))
        print(prueba_asistida.resumen(config) if config else
              "Prueba asistida sin configurar.")
        return 0
    if not (decide_navegador and decide_base):
        return _error("el setup decide las dos cosas: --navegador o --sin-navegador, "
                      "y --base o --sin-base")
    if args.base is None and (args.ambiente or args.prohibida):
        return _error("--ambiente y --prohibida van con --base")
    base = None
    if args.base is not None:
        base = {"servidor": args.base}
        if args.ambiente:
            base["ambiente"] = args.ambiente
        base["prohibidas"] = list(args.prohibida or [])
    config = {"navegador": args.navegador, "base": base}
    errores = contracts.validate_prueba_asistida(config)
    if errores:
        return _error("; ".join(errores))
    harness.write_json(prueba_asistida.ruta(raiz), config)
    print(f"Prueba asistida guardada en {prueba_asistida.ruta(raiz)}")
    print(prueba_asistida.resumen(config))
    _decir(prueba_asistida.sincronizar_agente(raiz, config))
    return 0


def cmd_record_manual(args) -> int:
    raiz = resolver_proyecto(args.project)
    activa = _fase_activa(raiz)
    if activa is None:
        return _error("no hay fase activa: corre 'open-fase'")
    ticket_id, _, fase, estado = activa

    if estado["estado"] != "esperando_humano":
        return _error(f"la fase está en estado '{estado['estado']}': solo se registra la "
                      f"prueba manual cuando está en 'esperando_humano'")
    if args.resultado == "fallo" and (args.paso is None or not args.observacion):
        return _error("un fallo exige --paso y --observacion: sin eso el intento "
                      "siguiente no sabe qué corregir")

    sin_aprobar = _plan_sin_aprobar(raiz, ticket_id) if args.resultado == "ok" else ""
    if sin_aprobar:
        return _error(sin_aprobar)

    carpeta = harness.intento_dir(raiz, ticket_id, fase["id"], estado["intento_actual"])
    ruta_veredicto = carpeta / "veredicto.json"
    if not ruta_veredicto.is_file():
        return _error(f"falta {ruta_veredicto}: el escéptico debe emitir su veredicto antes "
                      f"de la prueba manual")
    veredicto = harness.read_json(ruta_veredicto)

    motivo_cambio = (args.aceptar_cambio or "").strip()
    cambio = _cambio_desde_los_checks(raiz, carpeta) if args.resultado == "ok" else ""
    if cambio and not motivo_cambio:
        return _error(f"el código cambió después de la verificación: {cambio}. Lo que "
                      "probaste no "
                      "es lo que revisaron los checks y el escéptico. Si el cambio no "
                      "importa, el humano lo acepta con --aceptar-cambio \"<motivo>\" "
                      "(queda registrado); si importa, es /fase-fallo")

    veredicto["prueba_manual"].update({
        "requerida": True, "ejecutada": True, "resultado": args.resultado})
    veredicto["prueba_manual"].pop("cambio_posterior", None)
    if cambio:
        veredicto["prueba_manual"]["cambio_posterior"] = {"archivos": cambio,
                                                          "motivo": motivo_cambio}
    if args.resultado == "fallo":
        veredicto["prueba_manual"]["fallo_en_paso"] = args.paso
        veredicto["prueba_manual"]["observacion"] = args.observacion
        veredicto["aprobado"] = False
    else:
        veredicto["prueba_manual"].pop("fallo_en_paso", None)
        veredicto["prueba_manual"].pop("observacion", None)
        veredicto["aprobado"] = bool(veredicto["juicio_esceptico"]["aprobado"])

    errores = contracts.validate_veredicto(veredicto)
    if errores:
        return _error("el veredicto resultante es inválido: " + "; ".join(errores))
    harness.write_json(ruta_veredicto, veredicto)

    if args.resultado == "ok":
        _decir(prueba_manual.aviso_del_probador(carpeta))
        state.aprobar_fase(raiz, ticket_id, fase["id"])
        print(f"Prueba manual OK. Fase {fase['id']} aprobada.")
        _decir_cierre(raiz, ticket_id, fase["id"])
        return 0

    razon = f"prueba manual: falló en el paso {args.paso} — {args.observacion}"
    nuevo = state.registrar_fallo(raiz, ticket_id, fase["id"], "humano", razon)
    print(f"Prueba manual falló. Estado: {nuevo['estado']}, "
          f"intento {nuevo['intento_actual']}/{nuevo['max_reintentos']}")
    _decir_cierre(raiz, ticket_id, fase["id"])
    return 0


# Referencia completa de un hallazgo, tal como la imprime 'hallazgos-pendientes'.
RE_REF_HALLAZGO = re.compile(rf"^({contracts.TICKET_ID})/(fase_\d+)/(h\d+)\Z")
RE_TICKET_ID = contracts.RE_TICKET_ID


def _validar_ticket_y_fase(ticket: str | None, fase: str | None) -> str | None:
    """Mensaje de error si --ticket/--fase vienen mal formados; None si están bien."""
    if ticket is not None and not RE_TICKET_ID.match(ticket):
        return f"--ticket '{ticket}' no es un id de ticket válido"
    if fase is not None and not contracts.RE_FASE_ID.match(fase):
        return f"--fase '{fase}' no tiene el formato esperado fase_N"
    return None


def _fase_objetivo(raiz: Path, ref: str, ticket: str | None,
                   fase: str | None) -> tuple[str, str, str] | str:
    """(ticket_id, fase_id, hallazgo_id) del hallazgo pedido, o el mensaje de error.

    La referencia completa TICKET/fase_N/hN manda sobre --ticket y --fase. Con un id
    suelto, --ticket exige --fase, y --fase sin --ticket solo vale para la fase de
    current.json: si no, el mismo hN de otro ticket se resolvería sin aviso.
    """
    completa = RE_REF_HALLAZGO.match(ref)
    if completa:
        return completa.group(1), completa.group(2), completa.group(3)
    if not contracts.RE_HALLAZGO_ID.match(ref):
        return (f"'{ref}' no es un hallazgo: usa el id (h1) o la referencia completa "
                f"TICKET/fase_N/hN que imprime 'hallazgos-pendientes'")
    error = _validar_ticket_y_fase(ticket, fase)
    if error:
        return error
    if ticket and not fase:
        return "--ticket exige --fase, o usa la referencia completa TICKET/fase_N/hN"
    if ticket:
        return ticket, fase, ref

    actual = harness.read_current(raiz) or {}
    ticket_activo, fase_activa = actual.get("ticket_id"), actual.get("fase_id")
    if fase and (not ticket_activo or fase != fase_activa):
        ejemplo = f"{ticket_activo or 'TICKET'}/{fase}/{ref}"
        return (f"--fase {fase} no es la fase activa ({fase_activa or 'ninguna'}): usa la "
                f"referencia completa, por ejemplo {ejemplo}, o indica también --ticket")
    if not ticket_activo or not fase_activa:
        return ("no se sabe qué fase resolver: usa la referencia completa TICKET/fase_N/hN "
                "que imprime 'hallazgos-pendientes'")
    return ticket_activo, fase_activa, ref


def _hoy() -> str:
    return date.today().strftime("%d-%m-%Y")


def cmd_record_hallazgos(args) -> int:
    raiz = resolver_proyecto(args.project)
    if bool(args.ticket) != bool(args.fase):
        return _error("--ticket y --fase van juntos: indica los dos o ninguno")
    if args.ticket:
        error = _validar_ticket_y_fase(args.ticket, args.fase)
        if error:
            return _error(error)
        ticket_id, fase_id = args.ticket, args.fase
        estado = state.leer_fase(raiz, ticket_id, fase_id)
        if estado is None:
            return _error(f"la fase '{fase_id}' del ticket '{ticket_id}' no se ha abierto")
    else:
        activa = _fase_activa(raiz)
        if activa is None:
            return _error("no hay fase activa: corre 'open-fase'")
        ticket_id, _, fase, estado = activa
        fase_id = fase["id"]
    if estado["estado"] not in ("aprobada", "escalado"):
        return _error(f"la fase '{fase_id}' está en estado '{estado['estado']}': los "
                      f"hallazgos se proponen cuando está 'aprobada' o 'escalado'")

    propuesta = harness.read_json(Path(args.archivo))
    errores = contracts.validate_propuesta_hallazgos(propuesta)
    if errores:
        return _error("propuesta de hallazgos inválida: " + "; ".join(errores))
    if propuesta["fase_id"] != fase_id:
        return _error(f"la propuesta dice fase '{propuesta['fase_id']}' pero se registra "
                      f"en '{fase_id}'")

    for i, h in enumerate(propuesta["hallazgos"]):
        ref = h.get("reincide")
        if ref and biblioteca.leer_entrada(raiz, ref) is None:
            return _error(f"la propuesta dice que hallazgos[{i}] reincide en "
                          f"{_fuera_de_entradas(raiz, ref)}")

    # Cada reapertura abre una ronda: la fase vuelve a cerrarse y el reflector vuelve
    # a proponer, sin tocar lo que el humano ya resolvió en las rondas anteriores.
    ronda = len(estado.get("reaperturas") or [])
    previo = lib_hallazgos.leer(raiz, ticket_id, fase_id)
    existentes = (previo or {}).get("hallazgos", [])
    if any(h.get("origen") != "humano" and h.get("estado") != "propuesto"
           and h.get("ronda", 0) == ronda for h in existentes):
        return _error(f"la fase '{fase_id}' ya tiene hallazgos resueltos: no se "
                      f"reescriben para no pisar tus decisiones")

    # Los del humano y los ya resueltos se conservan; los del reflector aún propuestos
    # se reemplazan. La numeración sigue al id más alto que hubo, incluso de los
    # reemplazados: un hN que el humano ya vio nunca pasa a nombrar otra lección.
    items = [h for h in existentes
             if h.get("origen") == "humano" or h.get("estado") != "propuesto"]
    siguiente = max((int(h["id"][1:]) for h in existentes), default=0) + 1
    nuevos = propuesta["hallazgos"]
    for numero, h in enumerate(nuevos, start=siguiente):
        item = {"id": f"h{numero}", "origen": "reflector", "estado": "propuesto"}
        for campo in ("senal", "leccion", "evidencia", "confianza", "dimension", "componente"):
            item[campo] = h[campo]
        if h.get("reincide"):
            item["reincide"] = h["reincide"]
        if ronda:
            item["ronda"] = ronda
        items.append(item)
    datos = {"ticket_id": ticket_id, "fase_id": fase_id, "hallazgos": items}
    md = lib_hallazgos.guardar(raiz, datos)
    _actualizar_cierre(raiz, ticket_id, fase_id)
    if not nuevos:
        print("Sin hallazgos nuevos del reflector en esta fase.")
    else:
        print(f"{len(nuevos)} hallazgo(s) propuesto(s) en {md}")
    # La fase quedó cerrada del todo: qué sigue lo dice el disco, no la conversación.
    if (harness.read_current(raiz) or {}).get("ticket_id") == ticket_id:
        print(f"Siguiente paso: {situacion.datos(raiz)['siguiente']}.")
    return 0


def cmd_resolver_hallazgo(args) -> int:
    raiz = resolver_proyecto(args.project)
    objetivo = _fase_objetivo(raiz, args.id, args.ticket, args.fase)
    if isinstance(objetivo, str):
        return _error(objetivo)
    ticket_id, fase_id, hallazgo_id = objetivo
    ref = lib_hallazgos.referencia(ticket_id, fase_id, hallazgo_id)

    if args.decision == "no" and not args.motivo:
        return _error("rechazar un hallazgo exige --motivo: el reflector lo lee para no "
                      "volver a proponerlo")
    if args.decision == "editar" and not (args.texto or "").strip():
        return _error("editar un hallazgo exige --texto con la lección corregida")

    if args.decision == "no" and (args.nueva or args.reincide):
        return _error("--nueva y --reincide solo valen al aprobar (--decision ok|editar)")
    if args.nueva and args.reincide:
        return _error("--nueva y --reincide se excluyen: elige una")
    if args.reincide and not contracts.RE_REFERENCIA.fullmatch(args.reincide):
        return _error(f"--reincide '{args.reincide}' no tiene la forma TICKET/fase_N/hN")

    datos = lib_hallazgos.leer(raiz, ticket_id, fase_id)
    if datos is None:
        return _error(f"la fase '{fase_id}' del ticket '{ticket_id}' no tiene hallazgos")
    hallazgo = next((h for h in datos["hallazgos"] if h["id"] == hallazgo_id), None)
    if hallazgo is None:
        validos = ", ".join(h["id"] for h in datos["hallazgos"]) or "ninguno"
        return _error(f"el hallazgo '{ref}' no existe; ids válidos en "
                      f"{ticket_id}/{fase_id}: {validos}")
    if hallazgo["estado"] != "propuesto":
        return _error(f"el hallazgo {ref} ya está '{hallazgo['estado']}'")

    ref_efectiva = None
    if args.decision != "no" and not args.nueva:
        ref_efectiva = args.reincide or hallazgo.get("reincide")
        if ref_efectiva and biblioteca.leer_entrada(raiz, ref_efectiva) is None:
            return _error(f"el hallazgo {ref} reincide en {_fuera_de_entradas(raiz, ref_efectiva)}: "
                          "usa --nueva si no es reincidencia, o --reincide <ref> con "
                          "otra lección")

    if args.decision == "no":
        hallazgo["estado"] = "rechazado"
        hallazgo["motivo"] = args.motivo
    else:
        if args.decision == "editar":
            hallazgo["leccion_original"] = hallazgo.get("leccion", "")
            hallazgo["leccion"] = args.texto
        hallazgo["estado"] = "aprobado"
        if ref_efectiva:
            hallazgo["reincide"] = ref_efectiva
        else:
            hallazgo.pop("reincide", None)

    # La biblioteca se escribe antes que el hallazgo: si falla, el hallazgo sigue
    # 'propuesto' y se puede reintentar, en vez de quedar aprobado sin su entrada.
    if ref_efectiva:
        entrada = biblioteca.registrar_falla(raiz, ref_efectiva, ref,
                                             hallazgo.get("leccion", ""), _hoy())
        lib_hallazgos.guardar(raiz, datos)
        _actualizar_cierre(raiz, ticket_id, fase_id)
        print(f"Hallazgo {ref} aprobado como reincidencia de {ref_efectiva}: {entrada}")
        return 0
    entrada = biblioteca.escribir_entrada(raiz, ticket_id, fase_id, hallazgo, fecha=_hoy())
    lib_hallazgos.guardar(raiz, datos)
    _actualizar_cierre(raiz, ticket_id, fase_id)
    print(f"Hallazgo {ref} {hallazgo['estado']}: {entrada}")
    return 0


def cmd_hallazgo(args) -> int:
    raiz = resolver_proyecto(args.project)
    if bool(args.ticket) != bool(args.fase):
        return _error("--ticket y --fase van juntos: indica los dos o ninguno")
    if args.ticket:
        # Entre tickets no hay fase activa: la lección se cuelga de una fase que ya existió.
        error = _validar_ticket_y_fase(args.ticket, args.fase)
        if error:
            return _error(error)
        if state.leer_fase(raiz, args.ticket, args.fase) is None:
            return _error(f"la fase '{args.fase}' del ticket '{args.ticket}' no se ha abierto")
        ticket_id, fase_id = args.ticket, args.fase
    else:
        activa = _fase_activa(raiz)
        if activa is None:
            return _error("no hay fase activa: corre 'open-fase', o indica de qué fase es "
                          "la lección con --ticket <id> --fase fase_N")
        ticket_id, _, fase, _ = activa
        fase_id = fase["id"]
    if not args.texto.strip():
        return _error("--texto no puede estar vacío")

    datos = lib_hallazgos.leer(raiz, ticket_id, fase_id) or {
        "ticket_id": ticket_id, "fase_id": fase_id, "hallazgos": []}
    numeros = [int(h["id"][1:]) for h in datos["hallazgos"]]
    nuevo = {"id": f"h{max(numeros, default=0) + 1}", "origen": "humano",
             "estado": "aprobado", "leccion": args.texto}
    if args.dimension:
        nuevo["dimension"] = args.dimension
    if args.componente:
        nuevo["componente"] = args.componente
    datos["hallazgos"].append(nuevo)

    entrada = biblioteca.escribir_entrada(raiz, ticket_id, fase_id, nuevo, fecha=_hoy())
    lib_hallazgos.guardar(raiz, datos)
    _actualizar_cierre(raiz, ticket_id, fase_id)
    ref = lib_hallazgos.referencia(ticket_id, fase_id, nuevo["id"])
    print(f"Hallazgo {ref} aprobado: {entrada}")
    return 0


def _decir_version(cambio: dict) -> str:
    """`.claude/agents/x.md v3` y si la versión es nueva o ya estaba registrada."""
    texto = f"{cambio['ruta']} v{cambio['version']} (huella {cambio['huella']})"
    return texto if cambio["nueva"] else f"{texto}, sin cambios desde esa versión"


def cmd_hallazgo_hecho(args) -> int:
    raiz = resolver_proyecto(args.project)
    if not contracts.RE_REFERENCIA.fullmatch(args.id):
        return _error(f"--id '{args.id}' no tiene la forma TICKET/fase_N/hN: "
                      "este comando solo acepta la referencia completa")
    if not args.nota.strip():
        return _error("--nota no puede estar vacía: di qué pieza se hizo (commit, archivo)")
    if biblioteca.leer_entrada(raiz, args.id) is None:
        return _error(f"no se puede marcar {_fuera_de_entradas(raiz, args.id)}")
    fecha = _hoy()
    # Las piezas se validan y se registran antes de marcar la lección: si una ruta
    # está mal, la lección no queda como implementada por una pieza que no existe.
    try:
        rutas = [lib_piezas.normalizar(raiz, pieza) for pieza in args.pieza or []]
        cambios = [lib_piezas.registrar(raiz, relativa, args.nota, fecha, leccion=args.id)
                   for relativa in dict.fromkeys(rutas)]
    except ValueError as error:
        return _error(f"{error}. --pieza es la ruta del archivo que se cambió, por "
                      f"ejemplo .claude/agents/<agente>.md o .claude/rules.json")
    nota = " ".join(args.nota.split())
    if cambios:
        nota += " · " + ", ".join(f"{c['ruta']} v{c['version']}" for c in cambios)
    anterior = biblioteca.marcar_implementada(raiz, args.id, nota, fecha)
    print(f"Lección {args.id} implementada: {fecha} · {nota}")
    for cambio in cambios:
        print(f"Pieza registrada: {_decir_version(cambio)}")
    if anterior:
        print(f"Reemplaza la marca anterior: {anterior}")
    ticket_id, fase_id, _ = args.id.split("/")
    if state.leer_fase(raiz, ticket_id, fase_id) is not None:
        _actualizar_cierre(raiz, ticket_id, fase_id)
    return 0


def cmd_registrar_pieza(args) -> int:
    raiz = resolver_proyecto(args.project)
    if not args.nota.strip():
        return _error("--nota no puede estar vacía: di qué cambió en la pieza")
    if args.leccion and not contracts.RE_REFERENCIA.fullmatch(args.leccion):
        return _error(f"--leccion '{args.leccion}' no tiene la forma TICKET/fase_N/hN")
    try:
        cambio = lib_piezas.registrar(raiz, args.pieza, args.nota, _hoy(),
                                      leccion=args.leccion)
    except ValueError as error:
        return _error(str(error))
    print(f"Pieza registrada: {_decir_version(cambio)}")
    return 0


def cmd_cierre(args) -> int:
    raiz = resolver_proyecto(args.project)
    if bool(args.ticket) != bool(args.fase):
        return _error("--ticket y --fase van juntos: indica los dos o ninguno")
    if args.ticket:
        error = _validar_ticket_y_fase(args.ticket, args.fase)
        if error:
            return _error(error)
        ticket_id, fase_id = args.ticket, args.fase
    else:
        actual = harness.read_current(raiz) or {}
        ticket_id, fase_id = actual.get("ticket_id"), actual.get("fase_id")
        if not ticket_id or not fase_id:
            return _error("no hay fase activa: indica cuál con --ticket <id> --fase fase_N")
    try:
        archivo = lib_cierre.escribir(raiz, ticket_id, fase_id)
    except ValueError as error:
        return _error(str(error))
    sys.stdout.write(archivo.read_text(encoding="utf-8"))
    print(f"\nCierre escrito en {archivo}")
    return 0


def cmd_reconstruir_biblioteca(args) -> int:
    raiz = resolver_proyecto(args.project)
    print(f"Índice reconstruido en {biblioteca.reconstruir_indice(raiz)}")
    return 0


def cmd_senales_biblioteca(args) -> int:
    raiz = resolver_proyecto(args.project)
    datos = senales.senales(raiz)
    if args.json:
        print(json.dumps(datos, ensure_ascii=False, indent=2))
        return 0
    if not datos["lecciones"]:
        print("La biblioteca no tiene lecciones aprobadas.")
    for leccion in datos["lecciones"]:
        ultimo = f" (último {leccion['ultimo_uso']})" if leccion["ultimo_uso"] else ""
        rutas = leccion["rutas_ausentes"]
        texto_rutas = ("desconocido" if rutas is None else ", ".join(rutas) or "ninguna")
        print(f"{leccion['ref']} — usos {leccion['usos']}{ultimo} — rutas ausentes: "
              f"{texto_rutas}")
    return 0


def _fuera_de_entradas(raiz: Path, ref: str) -> str:
    """Por qué una ref no es una lección aprobada; si se retiró, adónde fue."""
    donde, motivo = biblioteca.ubicacion(raiz, ref)
    if donde != "retiradas":
        return f"'{ref}', que no es una lección aprobada de la biblioteca"
    texto = f"'{ref}', que se retiró de la biblioteca ({motivo})"
    if motivo.startswith("fusionada en "):
        texto += f": usa {motivo[len('fusionada en '):]}"
    return texto


def cmd_record_curacion(args) -> int:
    raiz = resolver_proyecto(args.project)
    propuesta = harness.read_json(Path(args.archivo))
    errores = contracts.validate_propuesta_curacion(propuesta)
    if errores:
        return _error("propuesta de curación inválida: " + "; ".join(errores))

    vistas: set[str] = set()
    for i, accion in enumerate(propuesta["acciones"]):
        refs = lib_curacion.refs_de(accion)
        for ref in refs:
            if biblioteca.leer_entrada(raiz, ref) is None:
                return _error(f"acciones[{i}] nombra {_fuera_de_entradas(raiz, ref)}")
            if ref in vistas:
                return _error(f"acciones[{i}]: '{ref}' ya está en otra acción de esta "
                              f"propuesta; una lección va en una sola acción")
            vistas.add(ref)
        if accion["tipo"] == "fusionar":
            estados = {bool(biblioteca.leer_entrada(raiz, r)["implementada"]) for r in refs}
            if len(estados) > 1:
                return _error(f"acciones[{i}] fusiona lecciones implementadas con no "
                              f"implementadas: sus fallas quedarían fuera del reporte")

    previo = lib_curacion.leer(raiz) or {"acciones": []}
    # Las pendientes se reemplazan; las resueltas quedan como historia. Los ids siguen
    # al mayor que hubo: un cN que el humano ya vio nunca nombra otra acción.
    resueltas = [a for a in previo["acciones"] if a["estado"] != "propuesto"]
    siguiente = max((int(a["id"][1:]) for a in previo["acciones"]), default=0) + 1
    # Solo los campos del contrato: la propuesta la escribe un modelo, y un campo de
    # más (una fecha_resuelta inventada) falsearía el estado y el reporte.
    campos = {"retirar": ("tipo", "ref", "motivo"),
              "fusionar": ("tipo", "refs", "destino", "leccion", "senal", "motivo")}
    nuevas = [{**{c: accion[c] for c in campos[accion["tipo"]] if c in accion},
               "id": f"c{n}", "estado": "propuesto", "fecha_propuesta": _hoy()}
              for n, accion in enumerate(propuesta["acciones"], start=siguiente)]
    md = lib_curacion.guardar(raiz, {"acciones": resueltas + nuevas})
    if nuevas:
        print(f"{len(nuevas)} acción(es) propuesta(s) en {md}")
    else:
        print("El curador no propuso acciones.")
    return 0


def _anclada_por_el_ticket_abierto(raiz: Path, refs: list[str]) -> tuple[str, str] | None:
    """(ref, ticket) si el plan del ticket de current.json ancla alguna de las refs y
    ese ticket sigue abierto: alguna de sus fases no está aprobada. current.json no se
    limpia al terminar, así que un ticket con todo aprobado ya no cuenta."""
    actual = harness.read_current(raiz) or {}
    ticket = actual.get("ticket_id")
    plan = harness.ticket_dir(raiz, ticket) / "plan.json" if ticket else None
    if plan is None or not plan.is_file():
        return None
    datos = harness.read_json(plan)
    fases = [f for f in (datos.get("fases") if isinstance(datos, dict) else None) or []
             if isinstance(f, dict)]
    abierto = any(((state.leer_fase(raiz, ticket, str(f.get("id"))) or {}).get("estado")
                   != "aprobada") for f in fases if f.get("id"))
    if not abierto:
        return None
    nombres = set()
    for fase in fases:
        anclajes = fase.get("anclajes")
        for ancla in anclajes if isinstance(anclajes, list) else []:
            if isinstance(ancla, dict):
                nombres.add(str(ancla.get("ref", "")).replace("\\", "/").rsplit("/", 1)[-1])
    for ref in refs:
        if biblioteca.entrada_path(raiz, ref).name in nombres:
            return ref, ticket
    return None


def cmd_resolver_curacion(args) -> int:
    raiz = resolver_proyecto(args.project)
    datos = lib_curacion.leer(raiz)
    acciones = (datos or {}).get("acciones", [])
    accion = next((a for a in acciones if a["id"] == args.id), None)
    if accion is None:
        validos = ", ".join(a["id"] for a in acciones) or "ninguno"
        return _error(f"la acción '{args.id}' no existe; ids válidos: {validos}")
    if accion["estado"] != "propuesto":
        return _error(f"la acción {args.id} ya está '{accion['estado']}'")

    de_fusion = args.texto or args.senal or args.quitar
    if args.decision != "editar" and (de_fusion or (args.motivo and args.decision == "ok")):
        return _error("--texto, --senal, --quitar y --motivo solo valen al editar "
                      "(y --motivo también al rechazar)")
    if args.decision == "no":
        if not (args.motivo or "").strip():
            return _error("rechazar una acción exige --motivo: el curador lo lee para no "
                          "volver a proponerla")
        accion.update(estado="rechazado", motivo_rechazo=args.motivo, fecha_resuelta=_hoy())
        rechazos = lib_curacion.registrar_rechazo(raiz, accion, _hoy())
        lib_curacion.guardar(raiz, datos)
        print(f"Acción {args.id} rechazada: {rechazos}")
        return 0

    if args.decision == "editar":
        if accion["tipo"] == "retirar":
            if de_fusion:
                return _error("--texto, --senal y --quitar solo valen al editar una fusión")
            if not (args.motivo or "").strip():
                return _error("editar una retirada exige --motivo con el motivo corregido")
            accion["motivo"] = args.motivo
        else:
            if not de_fusion:
                return _error("editar una fusión exige --texto, --senal o --quitar")
            for ref in args.quitar or []:
                if ref == accion["destino"]:
                    return _error(f"no se puede quitar el destino {ref}: rechaza la acción "
                                  f"si no es esa la lección que queda")
                if ref not in accion["refs"]:
                    return _error(f"'{ref}' no está en la fusión {args.id}")
            refs = [r for r in accion["refs"] if r not in (args.quitar or [])]
            if len(refs) < 2:
                return _error("quitando esas refs queda una sola lección: no hay fusión; "
                              "rechaza la acción")
            accion["refs"] = refs
            if args.texto:
                accion["leccion"] = args.texto
            if args.senal:
                accion["senal"] = args.senal

    errores = contracts.validate_propuesta_curacion({"acciones": [accion]})
    if errores:  # lo editado se valida antes de tocar la biblioteca
        return _error(f"la acción {args.id} editada no es válida: " + "; ".join(errores))
    refs = lib_curacion.refs_de(accion)
    # Un intento anterior que falló a mitad pudo dejar absorbidas ya retiradas como
    # "fusionada en <destino>": esas ya están hechas, el reintento sigue con el resto.
    hechas = [r for r in refs if accion["tipo"] == "fusionar" and r != accion["destino"]
              and biblioteca.ubicacion(raiz, r) == ("retiradas",
                                                    f"fusionada en {accion['destino']}")]
    refs = [r for r in refs if r not in hechas]
    for ref in refs:
        if biblioteca.leer_entrada(raiz, ref) is None:
            return _error(f"la acción {args.id} nombra {_fuera_de_entradas(raiz, ref)}")
    anclada = _anclada_por_el_ticket_abierto(raiz, refs)
    if anclada:
        return _error(f"la lección {anclada[0]} la ancla el ticket abierto {anclada[1]}: "
                      f"resuélvela cuando todas sus fases estén aprobadas")

    # La biblioteca se escribe antes que curacion.json: si falla, la acción sigue
    # 'propuesto' y se puede reintentar.
    if accion["tipo"] == "retirar":
        ruta = biblioteca.retirar(raiz, accion["ref"], accion["motivo"], _hoy())
    else:
        otras = [r for r in refs if r != accion["destino"]]
        if otras:
            ruta = biblioteca.fusionar(raiz, accion["destino"], otras, accion["leccion"],
                                       accion.get("senal"), _hoy())
        else:  # todas quedaron absorbidas en el intento anterior
            biblioteca.reconstruir_indice(raiz)
            ruta = biblioteca.entrada_path(raiz, accion["destino"])
    accion.update(estado="aprobado", fecha_resuelta=_hoy())
    lib_curacion.guardar(raiz, datos)
    print(f"Acción {args.id} aplicada: {ruta}")
    return 0


def cmd_hallazgos_pendientes(args) -> int:
    raiz = resolver_proyecto(args.project)
    lineas = []
    for archivo in sorted(harness.tickets_dir(raiz).glob("*/fase_*/hallazgos.json")):
        try:
            datos = harness.read_json(archivo)
            if contracts.validate_hallazgos(datos):
                raise ValueError("contrato inválido")
        except (OSError, ValueError):
            sys.stderr.write(f"HARNESS · se omite {archivo}: ilegible o inválido\n")
            continue
        for h in datos.get("hallazgos", []):
            if h.get("estado") == "propuesto":
                lineas.append(f"{archivo.parent.parent.name}/{archivo.parent.name}/"
                              f"{h['id']} — {h.get('senal', h.get('leccion', ''))}")
    print("\n".join(lineas) if lineas else "Sin hallazgos pendientes.")
    return 0


def cmd_estado(args) -> int:
    """Solo lee: una sesión nueva lo corre para saber dónde quedó el ticket."""
    datos = situacion.datos(resolver_proyecto(args.project), harness.sesion_actual())
    if args.json:
        print(json.dumps(datos, ensure_ascii=False, indent=2))
    else:
        sys.stdout.write(situacion.render(datos))
    return 0


def cmd_report(args) -> int:
    raiz = resolver_proyecto(args.project)
    datos = report.agregar(raiz)
    if args.json:
        print(json.dumps(datos, ensure_ascii=False, indent=2))
    else:
        sys.stdout.write(report.render(datos))
    return 0


def cmd_consumo(args) -> int:
    raiz = resolver_proyecto(args.project)
    if args.ticket and not RE_TICKET_ID.match(args.ticket):
        return _error(f"--ticket '{args.ticket}' no es un id de ticket")
    fechas = []
    for nombre, texto in (("--desde", args.desde), ("--hasta", args.hasta)):
        try:
            fechas.append(datetime.strptime(texto, "%d-%m-%Y").date() if texto else None)
        except ValueError:
            return _error(f"{nombre} '{texto}': se escribe DD-MM-YYYY")
    desde, hasta = fechas
    if desde and hasta and desde > hasta:
        return _error("--desde es posterior a --hasta")
    datos = lib_consumo.resumen(raiz, args.ticket, desde, hasta)
    if args.json:
        print(json.dumps(datos, ensure_ascii=False, indent=2))
    else:
        sys.stdout.write(lib_consumo.render(datos))
    return 0


# --- Consumo: cada paso del ciclo deja una marca --------------------------------
# Pasos tras los que el tramo abierto es la fase (o su reflexión, si ya cerró).
PASOS_DE_FASE = frozenset({"open-fase", "reabrir-fase", "run-checks", "record-veredicto",
                           "generar-prueba", "record-probador", "record-manual"})
PASOS_DE_PLAN = frozenset({"record-auditoria", "resumen-plan"})
PASOS_MARCADOS = PASOS_DE_FASE | PASOS_DE_PLAN | {
    "open-ticket", "aprobar-plan", "pausar-fase", "record-hallazgos"}
FASE_CERRADA = state.TERMINALES


def _donde(args) -> tuple[Path, str | None, str | None, dict | None]:
    """(raíz, ticket, fase, estado de la fase) sobre los que actúa el paso."""
    raiz = resolver_proyecto(args.project)
    actual = harness.read_current(raiz) or {}
    ticket = getattr(args, "ticket", None) or actual.get("ticket_id")
    fase = getattr(args, "fase", None) or actual.get("fase_id")
    estado = state.leer_fase(raiz, ticket, fase) if ticket and fase else None
    return raiz, ticket, fase, estado


def _tramo_tras(args, raiz: Path, ticket: str, fase: str | None, estado: dict | None,
                previas: list[dict]) -> tuple[bool, str | None]:
    """(si el paso marca, qué tramo deja abierto)."""
    suyas = [m for m in previas if m["ticket"] == ticket]
    del_ticket = [m["tramo"] for m in suyas if m["tramo"]]
    paso = args.comando
    if paso == "open-ticket":
        # Se reanuda lo que quedó a medias: un tramo cerrado no se reabre.
        if suyas:
            return True, suyas[-1]["tramo"]
        abiertas = any(harness.ticket_dir(raiz, ticket).glob("fase_*/fase_state.json"))
        return True, None if abiertas else "plan"
    if paso in PASOS_DE_PLAN:
        return True, "plan"
    if paso == "aprobar-plan":
        antes = next((t for t in reversed(del_ticket) if t != "plan"), None)
        if antes and antes.startswith("fase_"):
            previo = state.leer_fase(raiz, ticket, antes)
            if previo and previo["estado"] not in (*FASE_CERRADA, "pausada"):
                return True, antes
        return True, None
    if paso == "pausar-fase":
        return True, None
    if paso == "record-hallazgos":
        return True, None
    if not estado:
        return False, None
    if estado["estado"] in FASE_CERRADA:
        return True, lib_consumo.reflexion(fase)
    return True, fase


def _sesion_de_la_reflexion(previas: list[dict], ticket: str, fase: str | None,
                            sesion: str | None) -> tuple[bool, str | None]:
    """Registrar los hallazgos cierra su reflexión sin cortar lo que la sesión tenga
    abierto de otro tramo: (si se marca, con qué sesión)."""
    abiertos = [i for i in lib_marcas.intervalos(previas, datetime.now(timezone.utc))
                if i["abierto"]]
    reflexion = next((i for i in abiertos if (i["ticket"], i["tramo"]) == (
        ticket, lib_consumo.reflexion(fase))), None)
    ocupada = any(i["sesion"] == sesion and i is not reflexion for i in abiertos)
    if reflexion is None:
        return not ocupada, sesion
    return True, reflexion["sesion"] if ocupada else sesion


def _tras_el_paso(args, codigo: int, antes: dict | None) -> None:
    """Marca el paso, recalcula el consumo y muestra el gasto si la fase se cerró."""
    raiz, ticket, fase, estado = _donde(args)
    if not ticket:
        return
    fallido = codigo != 0
    if fallido and (args.comando != "run-checks" or codigo not in (1, 3)
                    or (codigo == 1 and estado == antes)):
        return
    previas = lib_marcas.leer(raiz)
    marca, tramo = _tramo_tras(args, raiz, ticket, fase, estado, previas)
    sesion = harness.sesion_actual()
    if args.comando == "record-hallazgos":
        marca, sesion = _sesion_de_la_reflexion(previas, ticket, fase, sesion)
    if marca:
        anterior = next((m for m in reversed(previas) if m["sesion"] == sesion), None)
        lib_marcas.anotar(raiz, ticket, args.comando, tramo, sesion, anfitrion.actual())
        if anterior and anterior["ticket"] != ticket:
            lib_consumo.guardar(raiz, anterior["ticket"])
    datos = lib_consumo.guardar(raiz, ticket)

    cerro = bool(estado and estado["estado"] in FASE_CERRADA
                 and (not antes or antes["estado"] not in FASE_CERRADA))
    if fase and estado and (cerro or args.comando == "record-hallazgos"):
        _actualizar_cierre(raiz, ticket, fase, solo_cerrada=False)
    if not cerro:
        return
    precios, problema = lib_consumo.leer_precios(raiz)
    if problema:
        print(f"\n{problema}")
    print(f"\nConsumo de {ticket} / {fase}\n\n"
          f"{lib_consumo.texto_de_fase(datos, fase, precios)}")
    plan = harness.read_json(harness.ticket_dir(raiz, ticket) / "plan.json")
    estados = [state.leer_fase(raiz, ticket, f["id"]) for f in plan.get("fases") or []]
    if estados and all(e and e["estado"] == "aprobada" for e in estados):
        print(f"\n{lib_consumo.texto_de_ticket(datos, precios)}")


def _consumo_sin_frenar(funcion, *args):
    """El consumo es un registro aparte: si falla se avisa y el ciclo sigue igual."""
    try:
        return funcion(*args)
    except Exception as error:  # noqa: BLE001
        sys.stderr.write(f"HARNESS · no se pudo registrar el consumo: "
                         f"{type(error).__name__}: {error}\n")
        return None


def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="harness-cli", description=__doc__)
    sub = parser.add_subparsers(dest="comando", required=True)

    p = sub.add_parser("open-ticket", help="Abre un ticket y fija el contexto")
    p.add_argument("--project")
    p.add_argument("--ticket-id", help="Por omisión, <prefijo_ticket del perfil>-<nroticket>")
    p.add_argument("--nroticket", required=True)
    p.add_argument("--desarrollador", required=True)
    p.add_argument("--fecha", required=True, help="DD-MM-YYYY")
    p.add_argument("--perfil", required=True)
    p.set_defaults(func=cmd_open_ticket)

    p = sub.add_parser("open-fase", help="Abre una fase del plan activo")
    p.add_argument("--project")
    p.add_argument("--fase", required=True)
    p.set_defaults(func=cmd_open_fase)

    p = sub.add_parser("resumen-plan",
                       help="Muestra qué decide el plan en cada fase y si está aprobado")
    p.add_argument("--project")
    p.set_defaults(func=cmd_resumen_plan)

    p = sub.add_parser("aprobar-plan",
                       help="El humano aprueba el plan del ticket activo; queda congelado")
    p.add_argument("--project")
    p.add_argument("--sin-auditar", metavar="MOTIVO",
                   help="El humano aprueba un plan que el auditor no revisó")
    p.set_defaults(func=cmd_aprobar_plan)

    p = sub.add_parser("record-auditoria",
                       help="Registra la auditoría del plan del ticket activo")
    p.add_argument("--project")
    p.add_argument("--archivo", required=True)
    p.set_defaults(func=cmd_record_auditoria)

    p = sub.add_parser("validate", help="Valida un archivo contra su contrato")
    p.add_argument("--project")
    p.add_argument("--contrato", required=True, choices=sorted(VALIDADORES))
    p.add_argument("--archivo", required=True)
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("pausar-fase", help="Pausa la fase activa; se retoma con open-fase")
    p.add_argument("--project")
    p.add_argument("--motivo")
    p.set_defaults(func=cmd_pausar_fase)

    p = sub.add_parser("reabrir-fase",
                       help="El humano devuelve al ciclo una fase escalada")
    p.add_argument("--project")
    p.add_argument("--fase", help="la fase a reabrir; por defecto, la activa")
    p.add_argument("--motivo", help="qué cambia en el intento que sigue")
    p.add_argument("--intentos", type=int, default=1,
                   help="cuántos intentos más se le dan (por defecto, 1)")
    p.set_defaults(func=cmd_reabrir_fase)

    p = sub.add_parser("run-checks", help="Corre los checks de la fase activa")
    p.add_argument("--project")
    p.add_argument("--aceptar-sin-verificar", metavar="MOTIVO",
                   help="el humano acepta seguir aunque algún check no pudo correr")
    p.add_argument("--ensayo", action="store_true",
                   help="corre los checks sin entregar: no gasta intento ni mueve la fase")
    p.set_defaults(func=cmd_run_checks)

    p = sub.add_parser("record-veredicto", help="Registra el veredicto del escéptico")
    p.add_argument("--project")
    p.add_argument("--archivo", required=True)
    p.add_argument("--modelo-esceptico", help="el modelo que juzgó (de modelo-esceptico)")
    p.set_defaults(func=cmd_record_veredicto)

    p = sub.add_parser("modelo-esceptico",
                       help="Con qué modelo debe juzgar el escéptico")
    p.add_argument("--project")
    p.add_argument("--ejecutor", required=True,
                   help="modelo del que ejecutó la fase, o 'desconocido'")
    p.set_defaults(func=cmd_modelo_esceptico)

    p = sub.add_parser("modelo-agente",
                       help="Con qué modelo invocar a un subagente, según los ajustes "
                            "del proyecto")
    p.add_argument("--project")
    p.add_argument("rol", choices=ajustes.ROLES)
    p.set_defaults(func=cmd_modelo_agente)

    p = sub.add_parser("ajustes",
                       help="Muestra o cambia los topes del ciclo y el modelo de cada "
                            "subagente en este proyecto")
    p.add_argument("--project")
    p.add_argument("pares", nargs="*", metavar="clave=valor",
                   help="ajuste a cambiar; 'clave=defecto' lo quita")
    p.add_argument("--restablecer", action="store_true",
                   help="quita todos los ajustes del proyecto")
    p.set_defaults(func=cmd_ajustes)

    p = sub.add_parser("generar-prueba", help="Escribe el guion de prueba manual")
    p.add_argument("--project")
    p.add_argument("--pasos-json", required=True)
    p.set_defaults(func=cmd_generar_prueba)

    p = sub.add_parser("record-probador",
                       help="Registra lo que el probador vio en cada paso del guion")
    p.add_argument("--project")
    p.add_argument("--archivo", required=True, help="JSON con el resultado por paso")
    p.set_defaults(func=cmd_record_probador)

    p = sub.add_parser("setup-prueba",
                       help="Muestra o guarda qué navegador y qué base usa el probador")
    p.add_argument("--project")
    navegador = p.add_mutually_exclusive_group()
    navegador.add_argument("--navegador", help="nombre del servidor del navegador automatizado")
    navegador.add_argument("--sin-navegador", action="store_true")
    base = p.add_mutually_exclusive_group()
    base.add_argument("--base", help="nombre del servidor de la base (solo lectura)")
    base.add_argument("--sin-base", action="store_true")
    p.add_argument("--ambiente", help="con --base: el único ambiente en que consulta")
    p.add_argument("--prohibida", action="append",
                   help="con --base: herramienta que el probador no usa (repetible)")
    p.set_defaults(func=cmd_setup_prueba)

    p = sub.add_parser("doctor", help="Diagnóstico de solo lectura de la instalación "
                                      "y del proyecto")
    p.add_argument("--project")
    p.add_argument("--settings",
                   help="configuración de hooks a revisar (por defecto, la global del anfitrión)")
    p.add_argument("--fuente", help="carpeta del harness: compara lo instalado con ella")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("record-manual", help="Registra el resultado de la prueba manual")
    p.add_argument("--project")
    p.add_argument("--resultado", required=True, choices=["ok", "fallo"])
    p.add_argument("--paso", type=int)
    p.add_argument("--observacion")
    p.add_argument("--aceptar-cambio", metavar="MOTIVO",
                   help="con ok: el humano acepta que el código cambió tras la verificación")
    p.set_defaults(func=cmd_record_manual)

    p = sub.add_parser("record-hallazgos", help="Registra los hallazgos del reflector")
    p.add_argument("--project")
    p.add_argument("--archivo", required=True)
    p.add_argument("--ticket", help="Con --fase: registra en esa fase aunque no sea la activa")
    p.add_argument("--fase", help="Con --ticket: la fase cerrada a la que va la propuesta")
    p.set_defaults(func=cmd_record_hallazgos)

    p = sub.add_parser("resolver-hallazgo", help="Aprueba, edita o rechaza un hallazgo")
    p.add_argument("--project")
    p.add_argument("--id", required=True,
                   help="hN de la fase activa, o la referencia completa TICKET/fase_N/hN")
    p.add_argument("--decision", required=True, choices=["ok", "no", "editar"])
    p.add_argument("--texto")
    p.add_argument("--motivo")
    p.add_argument("--nueva", action="store_true",
                   help="No es reincidencia: ignora el reincide del hallazgo")
    p.add_argument("--reincide", metavar="REF",
                   help="Es reincidencia de esta lección aprobada (TICKET/fase_N/hN)")
    p.add_argument("--ticket")
    p.add_argument("--fase")
    p.set_defaults(func=cmd_resolver_hallazgo)

    p = sub.add_parser("hallazgo", help="El humano propone un hallazgo, que entra aprobado")
    p.add_argument("--project")
    p.add_argument("--texto", required=True)
    p.add_argument("--dimension", choices=sorted(contracts.DIMENSIONES))
    p.add_argument("--componente", choices=sorted(contracts.COMPONENTES))
    p.add_argument("--ticket", help="con --fase: la fase a la que pertenece, sin fase activa")
    p.add_argument("--fase")
    p.set_defaults(func=cmd_hallazgo)

    p = sub.add_parser("hallazgo-hecho", help="Marca una lección como implementada")
    p.add_argument("--project")
    p.add_argument("--id", required=True, help="Referencia completa TICKET/fase_N/hN")
    p.add_argument("--nota", required=True, help="Qué pieza se hizo (commit, archivo)")
    p.add_argument("--pieza", action="append", metavar="RUTA",
                   help="Archivo del perfil que se cambió (agente, rules.json, check): "
                        "registra su versión nueva (repetible)")
    p.set_defaults(func=cmd_hallazgo_hecho)

    p = sub.add_parser("registrar-pieza",
                       help="Registra el estado actual de una pieza como versión nueva")
    p.add_argument("--project")
    p.add_argument("--pieza", required=True, metavar="RUTA",
                   help="El archivo: .claude/agents/<agente>.md, .claude/rules.json, un check")
    p.add_argument("--nota", required=True, help="Qué cambió")
    p.add_argument("--leccion", metavar="REF",
                   help="La lección que motivó el cambio (TICKET/fase_N/hN), si la hay")
    p.set_defaults(func=cmd_registrar_pieza)

    p = sub.add_parser("cierre", help="Rearma y muestra el cierre de una fase")
    p.add_argument("--project")
    p.add_argument("--ticket", help="con --fase: una fase que no es la activa")
    p.add_argument("--fase")
    p.set_defaults(func=cmd_cierre)

    p = sub.add_parser("reconstruir-biblioteca", help="Regenera INDEX.md desde las entradas")
    p.add_argument("--project")
    p.set_defaults(func=cmd_reconstruir_biblioteca)

    p = sub.add_parser("senales-biblioteca",
                       help="Usos, último uso y rutas ausentes de cada lección")
    p.add_argument("--project")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_senales_biblioteca)

    p = sub.add_parser("record-curacion", help="Registra la propuesta del curador")
    p.add_argument("--project")
    p.add_argument("--archivo", required=True)
    p.set_defaults(func=cmd_record_curacion)

    p = sub.add_parser("resolver-curacion", help="Aplica, edita o rechaza una acción de curación")
    p.add_argument("--project")
    p.add_argument("--id", required=True, help="cN")
    p.add_argument("--decision", required=True, choices=["ok", "no", "editar"])
    p.add_argument("--texto", help="editar una fusión: la lección corregida")
    p.add_argument("--senal", help="editar una fusión: la señal corregida")
    p.add_argument("--quitar", action="append", help="editar una fusión: ref a sacar")
    p.add_argument("--motivo", help="rechazar, o editar una retirada")
    p.set_defaults(func=cmd_resolver_curacion)

    p = sub.add_parser("hallazgos-pendientes", help="Lista los hallazgos sin resolver")
    p.add_argument("--project")
    p.set_defaults(func=cmd_hallazgos_pendientes)

    p = sub.add_parser("estado",
                       help="Dónde quedó el ticket activo y qué sigue, leído del disco")
    p.add_argument("--project")
    p.add_argument("--json", action="store_true", help="Imprime los datos en JSON")
    p.set_defaults(func=cmd_estado)

    p = sub.add_parser("report", help="Reporte de solo lectura de lecciones, hallazgos y fases")
    p.add_argument("--project")
    p.add_argument("--json", action="store_true", help="Imprime los datos en JSON")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("consumo", help="Tiempo y tokens gastados hasta ahora; solo lectura")
    p.add_argument("--project")
    p.add_argument("--ticket")
    p.add_argument("--desde", help="DD-MM-YYYY")
    p.add_argument("--hasta", help="DD-MM-YYYY")
    p.add_argument("--json", action="store_true", help="Imprime los datos en JSON")
    p.set_defaults(func=cmd_consumo)

    return parser


def main(argv: list[str] | None = None) -> int:
    _forzar_utf8_en_salidas()
    args = construir_parser().parse_args(argv)
    antes = None
    if args.comando in PASOS_MARCADOS:
        donde = _consumo_sin_frenar(_donde, args)
        antes = donde[3] if donde else None
    try:
        codigo = args.func(args)
        if args.comando in PASOS_MARCADOS:
            sys.stdout.flush()
            _consumo_sin_frenar(_tras_el_paso, args, codigo, antes)
        return codigo
    except state.TransicionInvalida as error:
        return _error(str(error))
    except (OSError, ValueError) as error:
        return _error(f"{type(error).__name__}: {error}")


if __name__ == "__main__":
    sys.exit(main())
