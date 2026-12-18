"""Máquina de estados de fase: transiciones, contador y memoria de fallos.

Decisión D5 del spec: los contadores son aritmética, no juicio. Este módulo
es el único lugar del harness que escribe intento_actual.
"""
from __future__ import annotations

from pathlib import Path

from . import contracts, harness


class TransicionInvalida(Exception):
    """Se intentó una transición que el contrato no permite."""


TERMINALES = frozenset({"aprobada", "escalado"})


def _ruta_estado(project_root: Path, ticket_id: str, fase_id: str) -> Path:
    return harness.fase_dir(project_root, ticket_id, fase_id) / "fase_state.json"


def leer_fase(project_root: Path, ticket_id: str, fase_id: str) -> dict | None:
    ruta = _ruta_estado(project_root, ticket_id, fase_id)
    return harness.read_json(ruta) if ruta.is_file() else None


def _guardar(project_root: Path, ticket_id: str, estado: dict) -> dict:
    errores = contracts.validate_fase_state(estado)
    if errores:
        raise TransicionInvalida("estado de fase inválido: " + "; ".join(errores))
    harness.write_json(_ruta_estado(project_root, ticket_id, estado["fase_id"]), estado)
    return estado


def abrir_fase(project_root: Path, ticket_id: str, fase: dict) -> dict:
    """Crea el estado inicial de la fase. Idempotente."""
    existente = leer_fase(project_root, ticket_id, fase["id"])
    if existente is not None:
        return existente
    estado = {
        "fase_id": fase["id"],
        "estado": "en_ejecucion",
        "intento_actual": 1,
        "max_reintentos": int(fase.get("max_reintentos", 3)),
        "historial_fallos": [],
    }
    return _guardar(project_root, ticket_id, estado)


def set_estado(project_root: Path, ticket_id: str, fase_id: str, nuevo: str) -> dict:
    estado = leer_fase(project_root, ticket_id, fase_id)
    if estado is None:
        raise TransicionInvalida(f"la fase {fase_id} no está abierta")
    if nuevo not in contracts.ESTADOS_FASE:
        raise TransicionInvalida(f"estado desconocido: {nuevo}")
    estado["estado"] = nuevo
    return _guardar(project_root, ticket_id, estado)


def registrar_fallo(project_root: Path, ticket_id: str, fase_id: str, origen: str,
                    razon: str, correccion: str = "", escalar: bool = False,
                    sin_gastar: bool = False) -> dict:
    """Suma el fallo al historial, incrementa el intento y escala si se agotó.

    Con `escalar`, la fase escala aunque queden intentos: es la regla de parada, que
    decide quien registra el fallo. Con `sin_gastar`, el fallo abre otro intento sin
    consumir los del plan (la fase recibe uno más) y por eso nunca escala: es para
    quien tiene presupuesto propio, como el probador."""
    if origen not in contracts.ORIGENES:
        raise TransicionInvalida(f"origen de fallo desconocido: {origen}")
    estado = leer_fase(project_root, ticket_id, fase_id)
    if estado is None:
        raise TransicionInvalida(f"la fase {fase_id} no está abierta")
    if estado["estado"] == "pausada":
        raise TransicionInvalida(
            f"la fase {fase_id} está pausada: reanúdala antes de registrar un fallo")
    if estado["estado"] in TERMINALES:
        raise TransicionInvalida(
            f"la fase {fase_id} ya está en estado terminal '{estado['estado']}'")

    estado["historial_fallos"].append({
        "intento": estado["intento_actual"],
        "origen": origen,
        "razon": razon,
        "correccion_aplicada": correccion,
    })
    if sin_gastar:
        estado["max_reintentos"] += 1
    if escalar or estado["intento_actual"] >= estado["max_reintentos"]:
        estado["estado"] = "escalado"
    else:
        estado["intento_actual"] += 1
        estado["estado"] = "en_correccion"
    return _guardar(project_root, ticket_id, estado)


def anotar_correccion(project_root: Path, ticket_id: str, fase_id: str, intento: int,
                      correccion: str) -> dict:
    """Deja dicho, en el fallo del `intento` dado, qué cambió el intento que le siguió.

    No mueve el contador ni el estado, y no pisa una corrección ya anotada: vale la de
    la primera entrega que siguió al fallo."""
    estado = leer_fase(project_root, ticket_id, fase_id)
    if estado is None:
        raise TransicionInvalida(f"la fase {fase_id} no está abierta")
    pendientes = [f for f in estado["historial_fallos"]
                  if f.get("intento") == intento and not f.get("correccion_aplicada")]
    if not pendientes or not correccion:
        return estado
    for fallo in pendientes:
        fallo["correccion_aplicada"] = correccion
    return _guardar(project_root, ticket_id, estado)


def aprobar_fase(project_root: Path, ticket_id: str, fase_id: str) -> dict:
    estado = leer_fase(project_root, ticket_id, fase_id)
    if estado is None:
        raise TransicionInvalida(f"la fase {fase_id} no está abierta")
    if estado["estado"] == "pausada":
        raise TransicionInvalida(
            f"la fase {fase_id} está pausada: reanúdala antes de aprobarla")
    if estado["estado"] == "escalado":
        raise TransicionInvalida(
            f"la fase {fase_id} está escalada: no se aprueba hasta que el humano la "
            "reabra con /fase-reabrir y un intento nuevo pase la verificación")
    estado["estado"] = "aprobada"
    guardado = _guardar(project_root, ticket_id, estado)
    _anotar_ticket(project_root, ticket_id, fase_actual=None, aprobada=fase_id)
    return guardado


def reabrir_fase(project_root: Path, ticket_id: str, fase_id: str, motivo: str,
                 fecha: str, intentos: int = 1) -> dict:
    """Devuelve al ciclo una fase escalada, con `intentos` más.

    Es la única salida de 'escalado' y la decide el humano. El historial de fallos no
    se toca, y el motivo queda anotado: es lo que cambia en el intento que sigue.
    """
    estado = leer_fase(project_root, ticket_id, fase_id)
    if estado is None:
        raise TransicionInvalida(f"la fase {fase_id} no está abierta")
    if estado["estado"] != "escalado":
        raise TransicionInvalida(
            f"la fase {fase_id} está en estado '{estado['estado']}': solo se reabre una "
            "fase escalada")
    if not isinstance(motivo, str) or not motivo.strip():
        raise TransicionInvalida(
            f"reabrir la fase {fase_id} exige un motivo: qué cambia en el intento que "
            "sigue para que no repita los fallos del historial")
    if not isinstance(intentos, int) or isinstance(intentos, bool) or intentos < 1:
        raise TransicionInvalida("al reabrir una fase se le da al menos un intento más")
    estado["max_reintentos"] += intentos
    estado["intento_actual"] += 1
    estado["estado"] = "en_correccion"
    estado.setdefault("reaperturas", []).append(
        {"fecha": fecha, "motivo": motivo.strip(), "intentos": intentos,
         "intento": estado["intento_actual"]})
    return _guardar(project_root, ticket_id, estado)


def marcar_fase_actual(project_root: Path, ticket_id: str, fase_id: str) -> None:
    """Deja en ticket_state.json qué fase está abierta."""
    _anotar_ticket(project_root, ticket_id, fase_actual=fase_id)


def _anotar_ticket(project_root: Path, ticket_id: str, fase_actual: str | None,
                   aprobada: str | None = None) -> None:
    """Mantiene el progreso global del ticket. Es un resumen: la verdad de cada
    fase sigue en su fase_state.json, así que un archivo ilegible se rehace."""
    ruta = harness.ticket_dir(project_root, ticket_id) / "ticket_state.json"
    try:
        datos = harness.read_json(ruta) if ruta.is_file() else {}
    except (OSError, ValueError):
        datos = {}
    if not isinstance(datos, dict):
        datos = {}
    aprobadas = [f for f in datos.get("fases_aprobadas") or [] if isinstance(f, str)]
    if aprobada and aprobada not in aprobadas:
        aprobadas.append(aprobada)
    datos.update({"ticket_id": ticket_id, "fase_actual": fase_actual,
                  "fases_aprobadas": aprobadas})
    harness.write_json(ruta, datos)


def pausar_fase(project_root: Path, ticket_id: str, fase_id: str, motivo: str,
                fecha: str) -> dict:
    """Pausa la fase sin tocar intento_actual ni historial_fallos."""
    estado = leer_fase(project_root, ticket_id, fase_id)
    if estado is None:
        raise TransicionInvalida(f"la fase {fase_id} no está abierta")
    actual = estado["estado"]
    if actual not in contracts.ESTADOS_EN_CICLO:
        detalle = (" (esperando_humano ya no bloquea: la pausa no aplica)"
                   if actual == "esperando_humano" else "")
        raise TransicionInvalida(
            f"la fase {fase_id} está en estado '{actual}': solo se pausa una fase "
            f"en ciclo{detalle}")
    estado.setdefault("pausas", []).append(
        {"desde": actual, "fecha": fecha, "motivo": motivo})
    estado["estado"] = "pausada"
    return _guardar(project_root, ticket_id, estado)


def reanudar_fase(project_root: Path, ticket_id: str, fase_id: str) -> dict:
    """Devuelve la fase al estado desde el que se pausó por última vez."""
    estado = leer_fase(project_root, ticket_id, fase_id)
    if estado is None:
        raise TransicionInvalida(f"la fase {fase_id} no está abierta")
    if estado["estado"] != "pausada":
        raise TransicionInvalida(
            f"la fase {fase_id} está en estado '{estado['estado']}': solo se reanuda "
            "una fase pausada")
    estado["estado"] = estado["pausas"][-1]["desde"]
    return _guardar(project_root, ticket_id, estado)
