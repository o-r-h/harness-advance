#!/usr/bin/env python3
"""Hook PreToolUse: el estado lo escribe solo el CLI, y las decisiones del humano las
toma el humano.

Antes de que corra `Edit`, `Write`, `MultiEdit`, `NotebookEdit`, `Bash` o `PowerShell`:

- no deja editar a mano ni pisar desde la terminal el estado del harness;
- no deja correr un subcomando que es una decisión del humano si él no tecleó en este
  turno el comando que la pide (lo anota `human_mark.py`);
- no deja modificar archivos del proyecto en una fase de solo lectura.

Bloquea saliendo con 2 y el motivo por stderr, que es lo que Claude Code le muestra
al modelo. Ante cualquier entrada que no entiende, o un error propio, deja pasar: un
hook roto no puede dejar la sesión sin herramientas. Las reglas viven en
`lib/guardia.py`.

Solo se registra en Claude Code. Antes de modificar este archivo, revisar
docs/hook-payloads.md.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import guardia  # noqa: E402

EDITAN = ("Edit", "Write", "MultiEdit", "NotebookEdit")
TERMINALES = ("Bash", "PowerShell")


def _motivo(payload: dict) -> str:
    herramienta = payload.get("tool_name")
    entrada = payload.get("tool_input")
    if not isinstance(entrada, dict):
        return ""
    if herramienta in EDITAN:
        ruta = entrada.get("file_path") or entrada.get("notebook_path")
        if not isinstance(ruta, str) or not ruta:
            return ""
        return guardia.motivo_archivo(ruta) or guardia.motivo_solo_lectura(ruta)
    if herramienta in TERMINALES:
        comando = entrada.get("command")
        if not isinstance(comando, str) or not comando:
            return ""
        cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else None
        sesion = payload.get("session_id") if isinstance(payload.get("session_id"), str) else None
        decision = guardia.motivo_decision(comando, cwd, sesion)
        if decision:
            return decision
        if cwd and guardia.raiz_desde(cwd) is not None:
            return guardia.motivo_escritura(comando)
    return ""


def main() -> int:
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    try:
        payload = json.load(sys.stdin)
        motivo = _motivo(payload) if isinstance(payload, dict) else ""
    except Exception:  # noqa: BLE001 — un hook roto no deja la sesión sin herramientas
        return 0
    if not motivo:
        return 0
    sys.stderr.write(f"HARNESS · {motivo}.\n")
    return 2


if __name__ == "__main__":
    sys.exit(main())
