#!/usr/bin/env python3
"""Hook Stop: impide cerrar el turno con el ciclo de fase a mitad de vuelo.

Solo bloquea los estados en que el ciclo está corriendo. 'esperando_humano',
'escalado' y 'pausada' NO bloquean: en los dos primeros el objetivo es
precisamente devolverle el turno al humano, y bloquear ahí produciría un bucle;
la pausa la pidió el humano. Existe también el interruptor de emergencia
HARNESS_STOP=off, que apaga el hook entero (se lee al abrir la sesión).

Antes de modificar este archivo, revisar docs/hook-payloads.md.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import anfitrion, contracts, harness, state  # noqa: E402

BLOQUEANTES = contracts.ESTADOS_EN_CICLO

SIGUIENTE_PASO = {
    "en_ejecucion": "termina el trabajo de la fase y corre 'cli.py run-checks'",
    "en_verificacion": "invoca al escéptico y registra su veredicto con "
                       "'cli.py record-veredicto'",
    "en_correccion": "aplica la corrección leyendo el historial_fallos completo, "
                     "y vuelve a correr 'cli.py run-checks'",
}


def _subagente_en_vuelo(payload: dict) -> bool:
    """El ejecutor, el escéptico o el probador siguen corriendo en segundo plano.

    Ahí no hay siguiente paso que exigir: la sesión se reactiva sola cuando el
    subagente termina, y el hook vuelve a mirar en ese turno. Un comando de shell
    en segundo plano NO cuenta: una API levantada para la prueba puede quedar viva
    toda la sesión y apagaría el gate.
    """
    tareas = payload.get("background_tasks")
    if not isinstance(tareas, list):
        return False
    return any(isinstance(t, dict) and t.get("type") == "subagent"
               and t.get("status") == "running" for t in tareas)


def _es_de_otra_sesion(actual: dict, payload: dict) -> bool:
    """La fase la conduce otra sesión del anfitrión abierta en el mismo proyecto.

    Quien abrió una segunda sesión para consultar algo no tiene ciclo que cerrar, y
    si corriera `run-checks` le pisaría la fase a la que sí lo tiene. Solo exime
    cuando las dos sesiones se conocen y son distintas: sin ese dato bloquea, como
    siempre.
    """
    duena, esta = actual.get("sesion"), payload.get("session_id")
    return (isinstance(duena, str) and isinstance(esta, str)
            and bool(duena) and bool(esta) and duena != esta)


def _aviso_de_subagentes() -> str:
    """Lo que se le suma al bloqueo donde `Stop` no ve los subagentes en vuelo.

    El próximo `Stop` llega con `stop_hook_active`, así que terminar el turno ya no se
    bloquea: es la forma de esperar en un anfitrión que corre los subagentes en segundo
    plano. Lo que no hay que hacer es lanzar un segundo escéptico.
    """
    if not anfitrion.stop_no_ve_subagentes():
        return ""
    return ("Si el siguiente paso ya está corriendo en un subagente en segundo plano, "
            "no lo vuelvas a lanzar: termina el turno y sigue cuando te llegue su "
            "resultado.\n")


def main() -> int:
    if os.environ.get("HARNESS_STOP", "").strip().lower() == "off":
        return 0

    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass

    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return 0
    if not isinstance(payload, dict) or payload.get("stop_hook_active"):
        return 0
    if _subagente_en_vuelo(payload):
        return 0

    # El payload de Stop no trae ninguna ruta de archivo: cwd es la única vía
    # para ubicar el proyecto (desvío 2 de docs/hook-payloads.md).
    raiz = harness.find_project_root(payload.get("cwd") or Path.cwd())
    if raiz is None or harness.is_harness_source(raiz):
        return 0

    actual = harness.read_current(raiz)
    if not actual or not actual.get("ticket_id") or not actual.get("fase_id"):
        return 0
    if _es_de_otra_sesion(actual, payload):
        return 0

    try:
        estado = state.leer_fase(raiz, actual["ticket_id"], actual["fase_id"])
    except (OSError, json.JSONDecodeError):
        return 0
    if estado is None or estado["estado"] not in BLOQUEANTES:
        return 0

    sys.stderr.write(
        f"HARNESS · la fase {estado['fase_id']} está en estado '{estado['estado']}' "
        f"(intento {estado['intento_actual']}/{estado['max_reintentos']}): el ciclo "
        f"no terminó.\nSiguiente paso: {SIGUIENTE_PASO[estado['estado']]}.\n"
        f"Si de verdad hay que detenerse aquí, escala explícitamente al humano "
        f"explicando por qué.\n"
        f"Si el humano pidió detenerse o cambió de tema, ofrécele /fase-pausa y "
        f"termina el turno sin retomar la fase.\n" + _aviso_de_subagentes())
    return 2


if __name__ == "__main__":
    sys.exit(main())
