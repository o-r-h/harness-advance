"""Check estructural: partidas de aceptación en modo guion.

Juega con `python -m lonja --semilla N --jugadas ...` las partidas del ticket en curso
y compara la salida con la esperada. Las partidas vienen en `aceptacion.casos`, que se
genera fuera del proyecto desde una implementación de referencia; cada ticket tiene su
batería, con los oficios implementados hasta ese ticket y ninguno más.

Qué ticket es lo dice el contexto (`nroticket`, de 1 a 6).
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CHECK_ID = "aceptacion"
CASOS = Path(__file__).with_suffix(".casos")
ENTRADA = "lonja/__main__.py"
TIMEOUT_S = 30
MAX_DETALLES = 3


def _error(detalle: str) -> list[dict]:
    return [{"id": CHECK_ID, "resultado": "error_check", "severidad": "error",
             "detalle": detalle}]


def _fallo(detalle: str) -> dict:
    return {"id": CHECK_ID, "resultado": "fallo", "severidad": "error", "detalle": detalle}


def _lineas(texto: str) -> list[str]:
    lineas = [linea.rstrip() for linea in (texto or "").splitlines()]
    while lineas and not lineas[-1]:
        lineas.pop()
    return lineas


def _comando(caso: dict) -> str:
    return f"python -m lonja --semilla {caso['semilla']} --jugadas {caso['jugadas']}"


def _jugar(raiz: Path, caso: dict) -> str | None:
    """None si la partida salió como se esperaba; si no, qué difiere, en una línea."""
    entorno = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    try:
        proceso = subprocess.run(
            [sys.executable, "-m", "lonja", "--semilla", str(caso["semilla"]),
             "--jugadas", caso["jugadas"]],
            cwd=raiz, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=TIMEOUT_S, env=entorno, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return f"no terminó en {TIMEOUT_S} s (¿quedó esperando una jugada por teclado?)"
    errores = _lineas(proceso.stderr)
    if proceso.returncode != caso["codigo"]:
        cola = f" y por la salida de error escribió '{errores[-1]}'" if errores else ""
        return (f"se esperaba el código de salida {caso['codigo']} y salió "
                f"{proceso.returncode}{cola}")
    if caso["codigo"]:
        salio = errores[-1] if errores else ""
        if salio != caso["error"]:
            return (f"por la salida de error se esperaba '{caso['error']}' y salió "
                    f"'{salio}'")
        return None
    salida = _lineas(proceso.stdout)
    for numero, esperada in enumerate(caso["salida"], 1):
        obtenida = salida[numero - 1] if numero <= len(salida) else "(nada)"
        if obtenida != esperada:
            return f"línea {numero}: se esperaba '{esperada}' y salió '{obtenida}'"
    if len(salida) > len(caso["salida"]):
        return (f"sobran líneas: tras la {len(caso['salida'])} se esperaba el final y salió "
                f"'{salida[len(caso['salida'])]}'")
    return None


def run(project_root, archivos, ctx) -> list[dict]:
    raiz = Path(project_root)
    try:
        baterias = json.loads(zlib.decompress(base64.b64decode(CASOS.read_bytes())))
    except (OSError, ValueError, zlib.error) as error:
        return _error(f"no se pudieron leer las partidas de aceptación ({CASOS.name}): {error}")
    etapa = str((ctx or {}).get("nroticket", "")).strip()
    if etapa not in baterias:
        return _error("el número de ticket no es de 1 a 6: no se sabe qué partidas jugar")
    casos = baterias[etapa]

    if not (raiz / ENTRADA).is_file():
        if etapa == "1":
            return [{"id": CHECK_ID, "resultado": "ok",
                     "detalle": f"todavía no existe {ENTRADA}: aceptación omitida. Corre "
                                f"completa desde la fase que lo cree"}]
        return [_fallo(f"no existe {ENTRADA}: el juego tiene que correr con 'python -m lonja'")]

    with ThreadPoolExecutor(max_workers=8) as grupo:
        diferencias = list(grupo.map(lambda caso: _jugar(raiz, caso), casos))
    malos = [(caso, que) for caso, que in zip(casos, diferencias) if que]
    if not malos:
        return [{"id": CHECK_ID, "resultado": "ok",
                 "detalle": f"{len(casos)} partidas de aceptación del ticket {etapa}: iguales "
                            f"a las esperadas"}]
    resto = len(malos) - MAX_DETALLES
    hallazgos = [_fallo(f"partida '{caso['nombre']}' · {_comando(caso)} · {que}")
                 for caso, que in malos[:MAX_DETALLES]]
    hallazgos[-1]["detalle"] += (f" · fallan {len(malos)} de {len(casos)} partidas"
                                 + (f" ({resto} más sin detallar)" if resto > 0 else ""))
    return hallazgos
