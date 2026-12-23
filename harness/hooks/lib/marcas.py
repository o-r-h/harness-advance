"""Marcas del ciclo: cuándo pasó cada paso y qué tramo dejó abierto.

Cada paso agrega una línea a `.harness/tickets/<id>/marcas.jsonl`. De ellas salen los
intervalos de cada tramo (plan, fase_N, reflexión) sin depender de ninguna herramienta:
es el tiempo que mide el harness por sí solo.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from . import harness

ARCHIVO = "marcas.jsonl"


def anotar(raiz: Path, ticket: str, paso: str, tramo: str | None, sesion: str | None,
           herramienta: str, hora: datetime | None = None) -> dict:
    hora = (hora or datetime.now(timezone.utc)).astimezone(timezone.utc)
    marca = {"hora": hora.isoformat(), "ticket": ticket, "paso": paso, "tramo": tramo,
             "sesion": sesion, "herramienta": herramienta}
    destino = harness.ticket_dir(raiz, ticket) / ARCHIVO
    destino.parent.mkdir(parents=True, exist_ok=True)
    with destino.open("a", encoding="utf-8", newline="\n") as archivo:
        archivo.write(json.dumps(marca, ensure_ascii=False) + "\n")
    return marca


def leer(raiz: Path) -> list[dict]:
    """Las marcas de todos los tickets, ordenadas por hora. Una línea ilegible se salta."""
    leidas = []
    for archivo in sorted(harness.tickets_dir(raiz).glob(f"*/{ARCHIVO}")):
        for linea in archivo.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                marca = json.loads(linea)
                datetime.fromisoformat(marca["hora"])
                marca["ticket"], marca["tramo"], marca["sesion"], marca["herramienta"]
            except (ValueError, KeyError, TypeError):
                continue
            leidas.append(marca)
    return sorted(leidas, key=lambda m: datetime.fromisoformat(m["hora"]))


def intervalos(marcas: list[dict], ahora: datetime) -> list[dict]:
    """Cada marca con tramo abre un intervalo que termina en la primera marca posterior
    de su sesión (de cualquier ticket) o de su ticket (desde cualquier sesión: el ciclo de
    un ticket es uno solo); sin ninguna, sigue abierto."""
    resultado = []
    for n, marca in enumerate(marcas):
        if not marca["tramo"]:
            continue
        inicio = datetime.fromisoformat(marca["hora"])
        siguiente = next(
            (m for m in marcas[n + 1:]
             if m["sesion"] == marca["sesion"] or m["ticket"] == marca["ticket"]), None)
        fin = datetime.fromisoformat(siguiente["hora"]) if siguiente else max(ahora, inicio)
        resultado.append({"ticket": marca["ticket"], "tramo": marca["tramo"],
                          "sesion": marca["sesion"], "herramienta": marca["herramienta"],
                          "inicio": inicio, "fin": fin, "abierto": siguiente is None})
    return resultado
