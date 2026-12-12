"""Ajustes del proyecto: con qué modelo corre cada subagente del harness y los topes del ciclo.

Viven en <proyecto>/.claude/ajustes.json y los escribe `ajustes`, con los valores que
tecleó el humano en /harness-ajustes. Ningún perfil los trae: el despliegue copia el
perfil sin borrar y los pisaría. Sin archivo vale lo de siempre: cada agente con el
`model:` de su definición y los topes que trae el código.

No se preguntan al abrir la sesión. Son perillas de la verificación —con qué modelo
se juzga, cuántas veces se reintenta—, y lo que se compara entre fases tiene que
quedar escrito y cambiar solo cuando el humano lo decide.

El ejecutor no está aquí: es un agente del perfil, vive en el proyecto y su modelo se
cambia en el `model:` de su `.md`.
"""
from __future__ import annotations

from pathlib import Path

from . import anfitrion, auditoria_plan, contracts, harness

ARCHIVO = "ajustes.json"
DEFECTO = "defecto"

# rol → archivo del agente en harness/agents/ (sin extensión).
AGENTE = {"auditor": "auditor", "esceptico": "skeptic", "probador": "probador",
          "reflector": "reflector", "curador": "curador"}
ROLES = tuple(AGENTE)

# tope → (valor por defecto, mínimo, máximo, qué limita).
LIMITES = {
    "ensayos": (contracts.MAX_ENSAYOS, 1, 10,
                "ensayos de checks sin entregar, por intento"),
    "devoluciones_probador": (contracts.MAX_DEVOLUCIONES_PROBADOR, 0, 5,
                              "veces que el probador devuelve una fase a corrección"),
    "rondas_auditoria": (auditoria_plan.MAX_RONDAS, 1, 5,
                         "rondas entre el auditor y el planner antes de ir al humano"),
}
SECCIONES = ("limites", "modelos")


def ruta(raiz: Path) -> Path:
    return Path(raiz) / ".claude" / ARCHIVO


def _error_de_limite(nombre: str, valor) -> str | None:
    if nombre not in LIMITES:
        return f"limites.{nombre} no existe (hay: {', '.join(LIMITES)})"
    _, minimo, maximo, _ = LIMITES[nombre]
    if not isinstance(valor, int) or isinstance(valor, bool) or not minimo <= valor <= maximo:
        return f"{nombre} debe ser un entero entre {minimo} y {maximo}"
    return None


def _error_de_modelo(rol: str, valor) -> str | None:
    if rol not in ROLES:
        return f"modelos.{rol} no existe (hay: {', '.join(ROLES)})"
    if not isinstance(valor, str) or not anfitrion.modelo_valido(valor):
        return (f"{rol}: '{valor}' no es un alias de Claude "
                f"({', '.join(anfitrion.ALIAS_CLAUDE)}) ni proveedor/modelo")
    return None


def validar(config) -> list[str]:
    """Errores de un ajustes.json; lista vacía si está bien."""
    if not isinstance(config, dict):
        return [f"{ARCHIVO} debe ser un objeto JSON"]
    errores = [f"'{clave}' no es una sección de {ARCHIVO} (hay: {', '.join(SECCIONES)})"
               for clave in config if clave not in SECCIONES]
    for seccion, revisar in (("limites", _error_de_limite), ("modelos", _error_de_modelo)):
        valores = config.get(seccion, {})
        if not isinstance(valores, dict):
            errores.append(f"'{seccion}' debe ser un objeto")
            continue
        errores += [e for e in (revisar(clave, valor) for clave, valor in valores.items()) if e]
    return errores


def estado(raiz: Path) -> tuple[dict | None, list[str]]:
    """(ajustes válidos o None, errores). Sin archivo no hay ajustes ni errores."""
    archivo = ruta(raiz)
    if not archivo.is_file():
        return None, []
    try:
        config = harness.read_json(archivo)
    except (OSError, ValueError) as error:
        return None, [f"{ARCHIVO} no es JSON válido: {error}"]
    errores = validar(config)
    return (None, errores) if errores else (config, [])


def limite(raiz: Path, nombre: str) -> int:
    """El tope vigente. Unos ajustes rotos no valen: rige el del código, y el doctor y
    `ajustes` dicen que están rotos."""
    defecto = LIMITES[nombre][0]
    config, _ = estado(raiz)
    return (config or {}).get("limites", {}).get(nombre, defecto)


def modelo(raiz: Path, rol: str) -> str | None:
    """El modelo que el proyecto fija para ese rol; None si vale el de su definición."""
    config, _ = estado(raiz)
    return (config or {}).get("modelos", {}).get(rol)


def aplicar(config: dict, pares: list[str]) -> tuple[dict, list[str]]:
    """Los ajustes con cada `clave=valor` aplicado. Con un error no cambia nada."""
    nuevo = {seccion: dict(config.get(seccion) or {}) for seccion in SECCIONES}
    errores = []
    for par in pares:
        clave, igual, valor = par.partition("=")
        clave, valor = clave.strip(), valor.strip()
        if not igual or not clave or not valor:
            errores.append(f"'{par}' no es clave=valor")
            continue
        if clave == "ejecutor":
            errores.append("el ejecutor es un agente del perfil: su modelo se cambia en el "
                           "`model:` de su .md, en la carpeta de agentes del proyecto")
            continue
        seccion = "limites" if clave in LIMITES else "modelos" if clave in ROLES else None
        if seccion is None:
            errores.append(f"'{clave}' no es un ajuste. Topes: {', '.join(LIMITES)}. "
                           f"Modelo por rol: {', '.join(ROLES)}")
            continue
        if valor == DEFECTO:
            nuevo[seccion].pop(clave, None)
            continue
        if seccion == "limites":
            try:
                valor = int(valor)
            except ValueError:
                pass
            error = _error_de_limite(clave, valor)
        else:
            error = _error_de_modelo(clave, valor)
        if error:
            errores.append(error)
        else:
            nuevo[seccion][clave] = valor
    if errores:
        return config, errores
    return {seccion: valores for seccion, valores in nuevo.items() if valores}, []


def cambiados(config: dict | None) -> list[str]:
    """`clave=valor` de cada ajuste que el proyecto fijó, en orden estable."""
    config = config or {}
    return [f"{clave}={config[seccion][clave]}"
            for seccion, claves in (("limites", LIMITES), ("modelos", ROLES))
            for clave in claves if clave in config.get(seccion, {})]


def resumen(config: dict | None) -> str:
    """Cada ajuste con su valor vigente, y cuáles son los de siempre."""
    config = config or {}
    lineas = ["Topes del ciclo:"]
    for nombre, (defecto, minimo, maximo, que) in LIMITES.items():
        valor = config.get("limites", {}).get(nombre)
        vigente = f"{defecto} (por defecto)" if valor is None else f"{valor} (por defecto {defecto})"
        lineas.append(f"  {nombre}: {vigente} — {que}; de {minimo} a {maximo}")
    lineas.append("Modelo de cada subagente:")
    for rol in ROLES:
        valor = config.get("modelos", {}).get(rol)
        de_fabrica = ("otro modelo que el que ejecutó la fase (por defecto)"
                      if rol == "esceptico" else "el de su definición (por defecto)")
        lineas.append(f"  {rol}: " + (valor or de_fabrica))
    return "\n".join(lineas)
