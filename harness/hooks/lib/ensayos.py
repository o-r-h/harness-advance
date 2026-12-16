"""Historial de ensayos de un intento.

Un ensayo (`run-checks --ensayo`) no gasta intento, pero el fallo que mostró ocurrió.
`ensayo.json` guarda solo el último, para el ejecutor; aquí queda cada uno, para que
el reflector y el cierre vean lo que se corrigió antes de entregar. Sin esto, una fase
que entrega limpio no deja de qué aprender.
"""
from __future__ import annotations

from pathlib import Path

from . import contracts, harness

ARCHIVO = contracts.ARCHIVO_ENSAYOS
_ERRORES = (OSError, ValueError, KeyError, TypeError, AttributeError)


def _json(archivo: Path) -> dict:
    try:
        datos = harness.read_json(archivo) if archivo.is_file() else {}
    except _ERRORES:
        return {}
    return datos if isinstance(datos, dict) else {}


def leer(carpeta: Path) -> list[dict]:
    """Los ensayos del intento, en orden. [] si no hubo o el archivo no se puede leer."""
    lista = _json(Path(carpeta) / ARCHIVO).get("ensayos")
    return [e for e in lista if isinstance(e, dict)] if isinstance(lista, list) else []


def agregar(carpeta: Path, resultado: dict, numero: int) -> None:
    """Suma un ensayo al historial sin tocar los anteriores."""
    carpeta = Path(carpeta)
    harness.write_json(carpeta / ARCHIVO, {
        "fase_id": resultado.get("fase_id"), "intento": resultado.get("intento"),
        "ensayos": leer(carpeta) + [{
            "numero": numero, "resultado": resultado.get("resultado"),
            "huella_cambio": resultado.get("huella_cambio"),
            "checks": resultado.get("checks") or []}]})


def _bloqueantes(checks) -> dict[str, str]:
    """id → detalle de cada error bloqueante, con la misma medida que `run-checks`."""
    return {str(c.get("id")): str(c.get("detalle") or "")
            for c in checks or []
            if isinstance(c, dict) and c.get("resultado") == "fallo"
            and c.get("severidad") == "error"}


def encontrado(carpeta: Path) -> list[dict]:
    """Lo que algún ensayo del intento atrapó, una fila por check, y cómo quedó al
    entregar: `corregido`, `volvio_a_fallar` o `sin_entregar`."""
    carpeta = Path(carpeta)
    filas: dict[str, dict] = {}
    for ensayo in leer(carpeta):
        for check_id, detalle in _bloqueantes(ensayo.get("checks")).items():
            fila = filas.setdefault(check_id, {
                "id": check_id, "ensayos": [],
                "que": (detalle.strip().splitlines() or ["?"])[-1].strip()})
            fila["ensayos"].append(ensayo.get("numero"))
    if not filas:
        return []
    entrega = _json(carpeta / "checks.json")
    fallaron = _bloqueantes(entrega.get("checks"))
    for fila in filas.values():
        fila["entrega"] = ("sin_entregar" if not entrega else
                           "volvio_a_fallar" if fila["id"] in fallaron else "corregido")
    return list(filas.values())


def corregidos(carpeta: Path) -> list[str]:
    """Los checks que fallaron ensayando y pasaron en la entrega del mismo intento."""
    return [f["id"] for f in encontrado(carpeta) if f["entrega"] == "corregido"]
