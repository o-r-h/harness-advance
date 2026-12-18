"""Check estructural: las normas de la casa del proyecto.

Las normas no están escritas en ningún archivo del proyecto, a propósito: son
convenciones que se aprenden cuando este check falla, y su mensaje dice qué corregir.
La lógica viene empaquetada en `normas_casa.dat`; su fuente no está en el proyecto.
"""
from __future__ import annotations

import base64
import zlib
from pathlib import Path

CHECK_ID = "normas_casa"
DATOS = Path(__file__).with_suffix(".dat")


def run(project_root, archivos, ctx) -> list[dict]:
    try:
        fuente = zlib.decompress(base64.b64decode(DATOS.read_bytes())).decode("utf-8")
        espacio: dict = {"__name__": "normas_casa_empaquetadas"}
        exec(compile(fuente, DATOS.name, "exec"), espacio)
        revisar = espacio["run"]
    except Exception as error:  # el paquete falta o está dañado: no se verificó nada
        return [{"id": CHECK_ID, "resultado": "error_check", "severidad": "error",
                 "detalle": f"no se pudieron cargar las normas ({DATOS.name}): {error}"}]
    return revisar(project_root, archivos, ctx)
