"""Check estructural: las normas de la casa para los oficios del juego.

Son convenciones del proyecto que no están en REGLAS.md ni en el agente: se aprenden
al fallar este check. Cada ticket de oficio las vuelve a exigir, también para los
oficios de los tickets anteriores.

  - Cada oficio vive en `lonja/oficios/<nombre>.py` y tiene su
    `tests/test_oficio_<nombre>.py`.
  - En un oficio no se escriben números: solo 0 y 1; los valores de las reglas van con
    nombre en `lonja/constantes.py`.
  - El módulo de un oficio cita su regla en la primera línea del docstring.
"""
from __future__ import annotations

import ast
from pathlib import Path

CHECK_ID = "normas_casa"
# Oficio que implementa cada ticket y la regla de REGLAS.md que lo define.
OFICIOS = {2: ("amarre", "4.3"), 3: ("aviso", "4.1"), 4: ("cardumen", "4.2"),
           5: ("tasacion", "4.4"), 6: ("conserva", "4.5")}
PERMITIDOS = (0, 1)
CARPETA = "lonja/oficios"
CONSTANTES = "lonja/constantes.py"


def _etapa(ctx) -> int | None:
    try:
        numero = int(str((ctx or {}).get("nroticket", "")).strip())
    except ValueError:
        return None
    return numero if 1 <= numero <= max(OFICIOS) else None


def _fallo(norma: str, detalle: str) -> dict:
    return {"id": f"casa_{norma}", "resultado": "fallo", "severidad": "error",
            "detalle": detalle}


def _numeros(arbol: ast.AST) -> list[tuple[int, object]]:
    return sorted((nodo.lineno, nodo.value) for nodo in ast.walk(arbol)
                  if isinstance(nodo, ast.Constant)
                  and isinstance(nodo.value, (int, float, complex))
                  and not isinstance(nodo.value, bool) and nodo.value not in PERMITIDOS)


def _revisar(raiz: Path, nombre: str, regla: str) -> list[dict]:
    relativa = f"{CARPETA}/{nombre}.py"
    prueba = f"tests/test_oficio_{nombre}.py"
    modulo = raiz / relativa
    if not modulo.is_file():
        return [_fallo("ubicacion", f"el oficio '{nombre}' tiene que vivir en {relativa}, "
                                    f"con sus pruebas en {prueba}")]
    hallazgos = []
    if not (raiz / prueba).is_file():
        hallazgos.append(_fallo("ubicacion", f"a {relativa} le falta su archivo de pruebas: "
                                             f"{prueba}"))
    try:
        arbol = ast.parse(modulo.read_text(encoding="utf-8"))
    except (SyntaxError, ValueError, OSError) as error:
        return hallazgos + [_fallo("ubicacion", f"{relativa} no se pudo leer como Python: "
                                                f"{' '.join(str(error).split())}")]
    for linea, valor in _numeros(arbol):
        hallazgos.append(_fallo("numeros", f"{relativa}:{linea} tiene escrito el número "
                                           f"{valor}: los valores de las reglas van con "
                                           f"nombre en {CONSTANTES} y se importan de ahí"))
    primera = (ast.get_docstring(arbol) or "").strip().splitlines()[:1]
    if f"Regla {regla}" not in (primera[0] if primera else ""):
        hallazgos.append(_fallo("cita", f"{relativa} tiene que citar su regla en la primera "
                                        f"línea del docstring del módulo: 'Regla {regla}'"))
    return hallazgos


def run(project_root, archivos, ctx) -> list[dict]:
    raiz = Path(project_root)
    etapa = _etapa(ctx)
    if etapa is None:
        return [{"id": CHECK_ID, "resultado": "error_check", "severidad": "error",
                 "detalle": "el número de ticket no es de 1 a 6: no se sabe qué oficios "
                            "exigir"}]
    exigidos = [OFICIOS[n] for n in sorted(OFICIOS) if n <= etapa]
    if not exigidos:
        return [{"id": CHECK_ID, "resultado": "ok",
                 "detalle": "el juego base no tiene oficios: nada que revisar"}]
    hallazgos = [h for nombre, regla in exigidos for h in _revisar(raiz, nombre, regla)]
    return hallazgos or [{"id": CHECK_ID, "resultado": "ok",
                          "detalle": "oficios en regla: "
                                     + ", ".join(nombre for nombre, _ in exigidos)}]
