"""Un anclaje `verificado` tiene que existir.

El planner marca `verificado` lo que dice haber leído en el código. Que el archivo y
la línea existan no prueba que digan lo que el plan supone —eso lo juzga el auditor—,
pero un anclaje que ni siquiera existe es una afirmación inventada, y eso lo detecta
un script antes de que nadie apruebe el plan.
"""
from __future__ import annotations

import re
from pathlib import Path

RE_REF = re.compile(r"^(?P<ruta>.+?)(?::(?P<desde>\d+)(?:-(?P<hasta>\d+))?)?$")


def _lineas(archivo: Path) -> int:
    return len(archivo.read_text(encoding="utf-8", errors="replace").splitlines())


def _problema(ref: str, raiz: Path) -> str:
    """"" si la referencia `archivo[:línea[-línea]]` existe bajo la raíz del proyecto."""
    partes = RE_REF.match(ref.strip())
    if not partes:
        return "no tiene la forma archivo:línea"
    ruta = Path(raiz) / partes["ruta"]
    if partes["desde"] is None:
        return "" if ruta.exists() else "el archivo no existe"
    if not ruta.is_file():
        return "el archivo no existe"
    try:
        total = _lineas(ruta)
    except OSError:
        return "el archivo no se puede leer"
    ultima = int(partes["hasta"] or partes["desde"])
    if int(partes["desde"]) < 1 or ultima > total:
        return f"'{partes['ruta']}' tiene {total} línea{'' if total == 1 else 's'}"
    return ""


def rotos(plan: dict, raiz: Path, omitir: frozenset[str] | set[str] = frozenset()) -> list[str]:
    """Los anclajes `verificado` que no existen, uno por línea de texto.

    `omitir` son las fases que ya se abrieron: su código ya cambió y sus anclajes no
    tienen por qué seguir en su sitio."""
    problemas: list[str] = []
    for fase in plan.get("fases") or []:
        if not isinstance(fase, dict) or fase.get("id") in omitir:
            continue
        for ancla in fase.get("anclajes") or []:
            if not isinstance(ancla, dict) or ancla.get("confianza") != "verificado":
                continue
            ref = ancla.get("ref")
            if not isinstance(ref, str) or not ref.strip():
                continue
            problema = _problema(ref, raiz)
            if problema:
                problemas.append(f"{fase.get('id', '?')}: el anclaje '{ref}' está marcado "
                                 f"'verificado' pero {problema}")
    return problemas
