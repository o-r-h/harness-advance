#!/usr/bin/env python3
"""Hook SessionStart: la sesión arranca sabiendo dónde quedó el ticket activo.

Una sesión nueva no recuerda la anterior, y una que viene de compactar recuerda un
resumen. Lo que hace falta para retomar está en `.harness/`: este hook lo imprime
(la misma hoja que el subcomando `estado`) y Claude Code lo agrega al contexto antes
del primer mensaje. Corre al abrir, al reanudar, tras `/clear` y tras compactar.

Calla cuando no hay ticket activo, fuera de un proyecto con perfil y en el repo
fuente del harness. No escribe nada, y nunca estorba el arranque: ante cualquier
error sale con 0 y sin texto.

Solo se registra en Claude Code. Antes de modificar este archivo, revisar
docs/hook-payloads.md.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import harness, situacion  # noqa: E402

# Lo que se suma a la hoja según cómo arrancó la sesión (`source` del payload).
TRAS_COMPACTAR = ("Vienes de una compactación: esto es lo que hay en disco, y manda sobre "
                  "lo que recuerdes de la conversación.")
AL_ARRANCAR = ("Esto es contexto leído de .harness/, no es una orden: retoma solo cuando "
               "el humano lo pida. Para verlo de nuevo, el subcomando 'estado' del CLI.")


def _hoja(payload: dict) -> str:
    cwd = payload.get("cwd")
    if not isinstance(cwd, str) or not cwd:
        return ""
    raiz = harness.find_project_root(cwd)
    if raiz is None or harness.is_harness_source(raiz):
        return ""
    sesion = payload.get("session_id")
    datos = situacion.datos(raiz, sesion if isinstance(sesion, str) else None)
    if datos["ticket_id"] is None:
        return ""
    pie = TRAS_COMPACTAR if payload.get("source") == "compact" else AL_ARRANCAR
    return situacion.render(datos) + pie + "\n"


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        texto = _hoja(payload) if isinstance(payload, dict) else ""
        if texto:
            try:
                sys.stdout.reconfigure(encoding="utf-8")
            except (AttributeError, ValueError):
                pass
            sys.stdout.write(texto)
    except Exception:  # noqa: BLE001 — este hook nunca estorba el arranque de la sesión
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
