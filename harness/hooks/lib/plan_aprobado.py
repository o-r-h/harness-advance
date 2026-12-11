"""El plan lo aprueba el humano, y desde ahí queda congelado.

Quien escribe `plan.json` decide qué checks corre cada fase, si lleva prueba manual y
cuántos reintentos tiene: son las perillas de la verificación. Por eso el plan no se
ejecuta hasta que el humano lo aprueba, y la aprobación guarda su huella: si el plan
cambia después (un criterio de éxito más fácil tras un rechazo, una prueba manual que
desaparece), deja de valer hasta que el humano lo apruebe de nuevo.

La huella se calcula sobre el contenido, no sobre los bytes: reescribir el JSON con
otro orden de claves u otra sangría no es un cambio.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from . import contracts, harness

ARCHIVO = "plan_aprobado.json"
SIN_APROBAR, CAMBIADO, APROBADO = "sin_aprobar", "cambiado", "aprobado"


def huella(plan: dict) -> str:
    canonico = json.dumps(plan, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def _aprobaciones(carpeta_ticket: Path) -> list[dict]:
    """La historia de aprobaciones; vacía si no hay archivo o no se puede leer (un
    archivo ilegible no aprueba nada)."""
    archivo = Path(carpeta_ticket) / ARCHIVO
    try:
        datos = harness.read_json(archivo) if archivo.is_file() else {}
    except (OSError, ValueError):
        return []
    lista = datos.get("aprobaciones") if isinstance(datos, dict) else None
    return [a for a in lista or [] if isinstance(a, dict) and isinstance(a.get("sha256"), str)]


def ultima(carpeta_ticket: Path) -> dict | None:
    aprobaciones = _aprobaciones(carpeta_ticket)
    return aprobaciones[-1] if aprobaciones else None


def fecha_de_la_ultima(carpeta_ticket: Path) -> str | None:
    return (ultima(carpeta_ticket) or {}).get("fecha")


def estado(carpeta_ticket: Path, plan: dict) -> str:
    """Vale la última aprobación: `aprobado` solo si es la del plan tal como está."""
    aprobaciones = _aprobaciones(carpeta_ticket)
    if not aprobaciones:
        return SIN_APROBAR
    return APROBADO if aprobaciones[-1]["sha256"] == huella(plan) else CAMBIADO


def aprobar(carpeta_ticket: Path, plan: dict, fecha: str, **anotado) -> bool:
    """Anota la aprobación del plan tal como está. False si ya era la vigente.

    `anotado` es lo que el humano tenía delante al aprobar: qué dijo la auditoría."""
    if estado(carpeta_ticket, plan) == APROBADO:
        return False
    aprobaciones = _aprobaciones(carpeta_ticket)
    aprobaciones.append({"sha256": huella(plan), "fecha": fecha, **anotado})
    harness.write_json(Path(carpeta_ticket) / ARCHIVO, {"aprobaciones": aprobaciones})
    return True


def resumen(plan: dict, reglas: dict | None, otros_avisos: list[str] | None = None) -> list[str]:
    """Lo que el plan decide en cada fase, para que el humano lo apruebe sin abrir el
    JSON: checks (con los obligatorios del perfil), prueba manual y reintentos. Al
    final, lo que conviene mirar dos veces."""
    lineas: list[str] = []
    avisos: list[str] = []
    for fase in plan.get("fases") or []:
        if not isinstance(fase, dict):
            continue
        fase_id = fase.get("id", "?")
        checks, sin_obligatorio, sin_pedido = contracts.checks_de_la_fase(fase, reglas or {})
        con_prueba = bool((fase.get("prueba_manual") or {}).get("requerida"))
        depende = ", ".join(fase.get("depende_de") or [])
        lineas.append(
            f"  {fase_id} — {fase.get('titulo', '')}: "
            f"checks: {', '.join(checks) if checks else 'ninguno'} · "
            f"prueba manual: {'sí' if con_prueba else 'NO'} · "
            f"reintentos: {fase.get('max_reintentos', '?')}"
            + (f" · depende de: {depende}" if depende else ""))
        if not con_prueba:
            avisos.append(f"{fase_id} se cierra sin prueba manual: la aprueba solo el "
                          f"escéptico")
        if not checks:
            avisos.append(f"{fase_id} no corre ningún check")
        for nombre in sin_obligatorio + sin_pedido:
            avisos.append(f"{fase_id} pide el check '{nombre}', que no existe en rules.json")
    avisos += otros_avisos or []
    if avisos:
        lineas.append("Atención:")
        lineas += [f"  - {aviso}" for aviso in avisos]
    return lineas
