"""La auditoría del plan: un revisor sin el historial del planner, con tope de rondas.

Quien escribió el plan no es quien mejor lo revisa: ya se convenció de que está bien.
El auditor recibe solo los archivos —el requerimiento, el plan, las reglas— y objeta
con evidencia. Cada ronda queda atada a la huella del plan que juzgó:

- un plan que cambia después de auditado vuelve a estar sin auditar;
- el mismo plan no se audita dos veces (repetir hasta que apruebe no es auditar);
- el ir y venir entre planner y auditor tiene tope: al llegar, las objeciones que
  queden van al humano, que es quien aprueba el plan.

Las rondas se cuentan desde la última aprobación del humano: un cambio de plan a mitad
del ticket empieza su propia cuenta.
"""
from __future__ import annotations

from pathlib import Path

from . import harness, plan_aprobado

ARCHIVO = "auditoria_plan.json"
MAX_RONDAS = 3
SIN_AUDITAR, APROBADA, CON_OBJECIONES = "sin_auditar", "aprobada", "con_objeciones"


def rondas(carpeta_ticket: Path) -> list[dict]:
    """Todas las rondas del ticket; vacía si no hay archivo o no se puede leer."""
    archivo = Path(carpeta_ticket) / ARCHIVO
    try:
        datos = harness.read_json(archivo) if archivo.is_file() else {}
    except (OSError, ValueError):
        return []
    lista = datos.get("rondas") if isinstance(datos, dict) else None
    return [r for r in lista or [] if isinstance(r, dict)]


def de_este_plan(carpeta_ticket: Path, plan: dict) -> dict | None:
    """La ronda que juzgó el plan tal como está, si la hay."""
    huella = plan_aprobado.huella(plan)
    return next((r for r in reversed(rondas(carpeta_ticket))
                 if r.get("plan_sha256") == huella), None)


def en_este_ciclo(carpeta_ticket: Path) -> int:
    """Rondas gastadas desde la última aprobación del humano."""
    ultima = plan_aprobado.ultima(carpeta_ticket) or {}
    previas = ultima.get("rondas_auditoria")
    return max(0, len(rondas(carpeta_ticket)) - (previas if isinstance(previas, int) else 0))


def situacion(carpeta_ticket: Path, plan: dict) -> str:
    ronda = de_este_plan(carpeta_ticket, plan)
    if ronda is None:
        return SIN_AUDITAR
    return APROBADA if ronda.get("aprobado") is True else CON_OBJECIONES


def registrar(carpeta_ticket: Path, plan: dict, auditoria: dict, fecha: str) -> dict:
    """Agrega la ronda. Quien llama ya comprobó el tope y que el plan no esté auditado."""
    todas = rondas(carpeta_ticket)
    ronda = {"ronda": en_este_ciclo(carpeta_ticket) + 1,
             "plan_sha256": plan_aprobado.huella(plan), "fecha": fecha,
             "aprobado": auditoria["aprobado"], "objeciones": auditoria["objeciones"]}
    harness.write_json(Path(carpeta_ticket) / ARCHIVO, {"rondas": todas + [ronda]})
    return ronda


def _cuantas(objeciones: list) -> str:
    return f"{len(objeciones)} objeci{'ón' if len(objeciones) == 1 else 'ones'}"


def lineas_de_objeciones(ronda: dict) -> list[str]:
    return [f"  - [{o.get('fase_id', '?')} · {o.get('tipo', '?')}] {o.get('detalle', '')} "
            f"— {o.get('evidencia', '')}"
            for o in ronda.get("objeciones") or [] if isinstance(o, dict)]


def lineas(carpeta_ticket: Path, plan: dict, tope: int = MAX_RONDAS) -> list[str]:
    """Qué dijo el auditor del plan tal como está, para el resumen que ve el humano.
    `tope` es el de rondas del proyecto, si sus ajustes fijan otro."""
    ronda = de_este_plan(carpeta_ticket, plan)
    if ronda is None:
        todas = rondas(carpeta_ticket)
        if todas:
            return [f"Auditoría: SIN AUDITAR — el plan cambió después de la ronda "
                    f"{todas[-1].get('ronda', '?')}; lo que ves no lo revisó el auditor."]
        return ["Auditoría: SIN AUDITAR — ningún auditor revisó este plan."]
    cabecera = f"Auditoría (ronda {ronda.get('ronda', '?')} de {tope})"
    if ronda.get("aprobado") is True:
        return [f"{cabecera}: sin objeciones."]
    return [f"{cabecera}: {_cuantas(ronda.get('objeciones') or [])} sin resolver:",
            *lineas_de_objeciones(ronda)]
