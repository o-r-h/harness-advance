#!/usr/bin/env python3
"""Hook UserPromptSubmit: anota qué comando tecleó el humano en este turno.

Cada mensaje del humano reescribe `.harness/humano.json` con la sesión y, si el
mensaje es un comando con barra (`/plan-ok`, `/fase-ok`…), su nombre y sus argumentos.
Un mensaje que no es un comando deja la marca vacía: una aprobación no sobrevive al
mensaje siguiente. `guard_state.py` la lee antes de dejar correr un subcomando que es
una decisión del humano.

No escribe nada por stdout —lo que este hook imprime entra al contexto del modelo— y
nunca bloquea el mensaje. Fuera de un proyecto con `.harness/` no hace nada.

Solo se registra en Claude Code. Antes de modificar este archivo, revisar
docs/hook-payloads.md.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import guardia  # noqa: E402


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            return 0
        prompt, cwd = payload.get("prompt"), payload.get("cwd")
        if not isinstance(prompt, str) or not isinstance(cwd, str):
            return 0
        raiz = guardia.raiz_desde(cwd)
        if raiz is None:
            return 0
        sesion = payload.get("session_id")
        guardia.escribir_marca(raiz, sesion if isinstance(sesion, str) else None, prompt)
    except Exception:  # noqa: BLE001 — este hook nunca estorba al humano
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
