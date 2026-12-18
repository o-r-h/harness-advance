"""Check estructural: corre las pruebas del proyecto con unittest.

Es la verificación más barata que hay: si las pruebas del propio juego no pasan, no
tiene sentido gastar al escéptico. Sin pruebas la fase no pasa.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

CHECK_ID = "pruebas"
TIMEOUT_S = 300


def _cola(proceso: subprocess.CompletedProcess, lineas: int = 40) -> str:
    salida = ((proceso.stdout or "") + "\n" + (proceso.stderr or "")).strip().splitlines()
    return "\n".join(salida[-lineas:])


def run(project_root, archivos, ctx) -> list[dict]:
    raiz = Path(project_root)
    carpeta = raiz / "tests"
    if not carpeta.is_dir() or not any(carpeta.glob("test_*.py")):
        return [{"id": CHECK_ID, "resultado": "fallo", "severidad": "error",
                 "detalle": "no hay pruebas: se esperaba al menos un tests/test_*.py con unittest"}]
    proceso = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
        cwd=raiz, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=TIMEOUT_S)
    if proceso.returncode != 0:
        return [{"id": CHECK_ID, "resultado": "fallo", "severidad": "error",
                 "detalle": f"las pruebas no pasan:\n{_cola(proceso)}"}]
    return [{"id": CHECK_ID, "resultado": "ok", "detalle": _cola(proceso, 3)}]
