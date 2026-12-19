"""Versión de las piezas del perfil: el agente ejecutor, rules.json y los checks.

Una lección se implementa cambiando una pieza. Para saber si el cambio sirvió hay
que poder decir con qué versión de la pieza corrió cada intento. Dos cosas:

- El **registro** (`<proyecto>/.claude/piezas.json`, versionado con el proyecto):
  por cada pieza, la lista de sus versiones, cada una con la huella del archivo en
  ese momento, la fecha, una nota y la lección que la motivó.
  La huella de un check cubre también sus datos: los archivos vecinos con su mismo
  nombre y otra extensión.
- La **foto** (`intento_N/piezas.json`): con qué versión de cada pieza corrió ese
  intento. La escribe `run-checks`.

La versión no vive en el archivo de la pieza: un agente carga su `.md` entero, y un
historial de cambios ahí dentro gastaría su contexto. Una pieza editada sin
registrar no pierde la versión: queda como `vN + cambios sin registrar`.
"""
from __future__ import annotations

import glob
import hashlib
from pathlib import Path

from . import harness

ARCHIVO = "piezas.json"
CARPETA_CHECKS = ".claude/checks/"
LARGO_HUELLA = 12


def ruta(project_root: Path) -> Path:
    return Path(project_root) / ".claude" / ARCHIVO


def huella(archivo: Path) -> str | None:
    """Huella corta del contenido, igual con LF que con CRLF; None si no se puede leer."""
    try:
        contenido = Path(archivo).read_bytes()
    except OSError:
        return None
    return hashlib.sha256(contenido.replace(b"\r\n", b"\n")).hexdigest()[:LARGO_HUELLA]


def datos_de(project_root: Path, relativa: str) -> list[Path]:
    """Los archivos de datos de un check: sus vecinos en `.claude/checks/` con el mismo
    nombre y otra extensión (`normas.py` lee `normas.dat`). Solo los checks los tienen."""
    ruta = Path(relativa)
    if not relativa.startswith(CARPETA_CHECKS) or ruta.suffix != ".py":
        return []
    carpeta = Path(project_root) / ruta.parent
    return sorted(a for a in carpeta.glob(glob.escape(ruta.stem) + ".*")
                  if a.is_file() and a.suffix not in (".py", ".pyc"))


def huella_de_pieza(project_root: Path, relativa: str) -> str | None:
    """La huella de una pieza. La de un check con datos cubre también sus datos: si
    cambian, el check se comporta distinto aunque su `.py` siga igual. Sin datos es la
    huella del archivo, así que las versiones ya registradas siguen valiendo."""
    propia = huella(Path(project_root) / relativa)
    datos = datos_de(project_root, relativa)
    if propia is None or not datos:
        return propia
    resumen = hashlib.sha256(propia.encode("ascii"))
    for archivo in datos:
        resumen.update(f"\0{archivo.name}\0{huella(archivo)}".encode("utf-8"))
    return resumen.hexdigest()[:LARGO_HUELLA]


def normalizar(project_root: Path, pieza: str) -> str:
    """La ruta de la pieza relativa al proyecto, con `/`. ValueError si no es un
    archivo del proyecto."""
    raiz = Path(project_root).resolve()
    candidata = Path(pieza)
    absoluta = (candidata if candidata.is_absolute() else raiz / candidata).resolve()
    try:
        relativa = absoluta.relative_to(raiz)
    except ValueError:
        raise ValueError(f"la pieza '{pieza}' está fuera del proyecto") from None
    if not absoluta.is_file():
        raise ValueError(f"la pieza '{pieza}' no existe en el proyecto")
    return relativa.as_posix()


def _cambios_validos(valor) -> list[dict]:
    if not isinstance(valor, dict) or not isinstance(valor.get("cambios"), list):
        return []
    return [c for c in valor["cambios"]
            if isinstance(c, dict) and isinstance(c.get("version"), int)
            and isinstance(c.get("huella"), str)]


def leer(project_root: Path) -> dict:
    """El registro, `{"piezas": {ruta: {"cambios": [...]}}}`. Sin archivo, vacío.
    ValueError si el archivo existe y no se puede interpretar."""
    archivo = ruta(project_root)
    if not archivo.is_file():
        return {"piezas": {}}
    try:
        datos = harness.read_json(archivo)
    except (OSError, ValueError) as error:
        raise ValueError(f"{archivo} no se puede leer: {error}") from None
    if not isinstance(datos, dict) or not isinstance(datos.get("piezas"), dict):
        raise ValueError(f"{archivo} no tiene la forma {{\"piezas\": {{...}}}}")
    return {"piezas": {str(k): {"cambios": _cambios_validos(v)}
                       for k, v in datos["piezas"].items()}}


def leer_tolerante(project_root: Path) -> dict:
    """Como `leer`, pero un registro roto vale como vacío: quien solo consulta
    (la foto, el cierre, el reporte) no debe caerse por eso."""
    try:
        return leer(project_root)
    except ValueError:
        return {"piezas": {}}


def registrar(project_root: Path, pieza: str, nota: str, fecha: str,
              leccion: str | None = None) -> dict:
    """Anota el estado actual de la pieza como versión nueva y la devuelve, con
    `nueva: True`. Si el archivo no cambió desde la última versión no sube el
    número: devuelve esa versión con `nueva: False`, y si viene una lección que
    no tenía, se la suma."""
    relativa = normalizar(project_root, pieza)
    registro = leer(project_root)
    cambios = registro["piezas"].setdefault(relativa, {"cambios": []})["cambios"]
    actual = huella_de_pieza(project_root, relativa)
    ultimo = cambios[-1] if cambios else None

    if ultimo is not None and ultimo["huella"] == actual:
        lecciones = [l for l in ultimo.get("lecciones") or [] if isinstance(l, str)]
        if leccion and leccion not in lecciones:
            ultimo["lecciones"] = lecciones + [leccion]
            harness.write_json(ruta(project_root), registro)
        return {**ultimo, "ruta": relativa, "nueva": False}

    cambio = {"version": (ultimo["version"] + 1) if ultimo else 1, "fecha": fecha,
              "huella": actual, "nota": " ".join(nota.split()),
              "lecciones": [leccion] if leccion else []}
    cambios.append(cambio)
    harness.write_json(ruta(project_root), registro)
    return {**cambio, "ruta": relativa, "nueva": True}


def estado(project_root: Path, relativa: str, registro: dict | None = None) -> dict:
    """`{ruta, version, huella, registrada}` de una pieza tal como está en disco.
    `version` es la última registrada (None si nunca se registró) y `registrada`
    dice si el archivo sigue igual que en esa versión."""
    registro = registro if registro is not None else leer_tolerante(project_root)
    cambios = (registro["piezas"].get(relativa) or {}).get("cambios") or []
    actual = huella_de_pieza(project_root, relativa)
    ultimo = cambios[-1] if cambios else None
    resultado = {"ruta": relativa,
                 "version": ultimo["version"] if ultimo else None,
                 "huella": actual,
                 "registrada": bool(ultimo) and ultimo["huella"] == actual}
    datos = [a.name for a in datos_de(project_root, relativa)]
    if datos:
        resultado["datos"] = datos  # lo que entró en la huella además del .py
    return resultado


def etiqueta(pieza: dict | None) -> str:
    """`v3`, `v3 + cambios sin registrar` o `sin versión`."""
    if not isinstance(pieza, dict) or not isinstance(pieza.get("version"), int):
        return "sin versión"
    texto = f"v{pieza['version']}"
    return texto if pieza.get("registrada") else f"{texto} + cambios sin registrar"


def foto(project_root: Path, agente: str | None) -> dict:
    """Con qué piezas corre un intento: el agente ejecutor, las reglas y los
    checks del perfil. Lo que no existe en el proyecto no aparece."""
    raiz = Path(project_root)
    registro = leer_tolerante(raiz)
    resultado: dict = {"agente": None, "reglas": None, "checks": []}
    if agente and (raiz / ".claude" / "agents" / f"{agente}.md").is_file():
        resultado["agente"] = {"nombre": agente, **estado(
            raiz, f".claude/agents/{agente}.md", registro)}
    if (raiz / ".claude" / harness.PROFILE_MARKER).is_file():
        resultado["reglas"] = estado(raiz, f".claude/{harness.PROFILE_MARKER}", registro)
    carpeta = raiz / ".claude" / "checks"
    for archivo in sorted(carpeta.glob("*.py")) if carpeta.is_dir() else []:
        if not archivo.name.startswith("_"):
            resultado["checks"].append(estado(raiz, f".claude/checks/{archivo.name}", registro))
    return resultado


def cambios_de(project_root: Path, prefijo_leccion: str) -> list[dict]:
    """Las versiones registradas por lecciones cuya referencia empieza con el
    prefijo (por ejemplo `ISR-1/fase_2/`), con la ruta de su pieza."""
    encontrados = []
    for relativa, pieza in sorted(leer_tolerante(project_root)["piezas"].items()):
        for cambio in pieza["cambios"]:
            lecciones = [l for l in cambio.get("lecciones") or [] if isinstance(l, str)]
            propias = [l for l in lecciones if l.startswith(prefijo_leccion)]
            if propias:
                encontrados.append({**cambio, "ruta": relativa, "lecciones": propias})
    return encontrados
