"""Cuánto gastó cada tramo de un ticket: tiempo, tokens, modelo y esfuerzo.

El tiempo de reloj sale de las marcas. Las llamadas al modelo las da un lector por
herramienta; una herramienta sin lector deja sus tramos "sin datos". Se guardan cifras,
nunca texto, en `.harness/tickets/<id>/consumo.json`.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from . import anfitrion, harness, lector_claude, marcas

ARCHIVO = "consumo.json"
HUECO_ACTIVO_S = 300
LECTORES = {anfitrion.CLAUDE: lector_claude}


def _segundos(desde: datetime, hasta: datetime) -> float:
    return (hasta - desde).total_seconds()


def _hora(llamada: dict) -> datetime:
    return datetime.fromisoformat(llamada["hora"])


def _de_la_sesion(intervalo: dict, leidas: dict) -> list[dict]:
    """Las llamadas de esa sesión; lanza SinDatos con el motivo si no se pueden leer."""
    herramienta, sesion = intervalo["herramienta"], intervalo["sesion"]
    lector = LECTORES.get(herramienta)
    if lector is None:
        raise lector_claude.SinDatos(f"sin lector para {herramienta}")
    if not sesion:
        raise lector_claude.SinDatos("un paso se corrió fuera de una sesión del agente")
    if sesion not in leidas:
        try:
            leidas[sesion] = lector.llamadas(sesion)
        except OSError as error:
            leidas[sesion] = lector_claude.SinDatos(f"no se pudo leer: {error}")
        except lector_claude.SinDatos as error:
            leidas[sesion] = error
    if isinstance(leidas[sesion], Exception):
        raise leidas[sesion]
    return leidas[sesion]


def calcular(raiz: Path, ticket: str, ahora: datetime,
             guardadas: dict | None = None) -> dict:
    """`guardadas` son llamadas ya escritas: cuentan aunque su registro ya no esté."""
    propios = [i for i in marcas.intervalos(marcas.leer(raiz), ahora)
               if i["ticket"] == ticket]
    tramos: dict[str, dict] = {}
    llamadas: dict[str, dict] = {}
    leidas: dict = {}
    for intervalo in propios:
        tramo = tramos.setdefault(intervalo["tramo"], {
            "reloj_s": 0, "activo_s": None, "en_curso": False, "sin_datos": []})
        tramo["reloj_s"] += int(_segundos(intervalo["inicio"], intervalo["fin"]))
        tramo["en_curso"] = tramo["en_curso"] or intervalo["abierto"]
        try:
            disponibles = _de_la_sesion(intervalo, leidas)
        except lector_claude.SinDatos as error:
            disponibles = []
            if str(error) not in tramo["sin_datos"]:
                tramo["sin_datos"].append(str(error))
        dentro = {l["id"]: {**l, "sesion": intervalo["sesion"]} for l in disponibles
                  if intervalo["inicio"] <= _hora(l) <= intervalo["fin"]}
        for ident, vieja in (guardadas or {}).items():
            if (vieja.get("tramo") == intervalo["tramo"]
                    and vieja.get("sesion") == intervalo["sesion"]
                    and intervalo["inicio"] <= _hora(vieja) <= intervalo["fin"]):
                dentro.setdefault(ident, vieja)
        nuevas = {i: l for i, l in dentro.items() if i not in llamadas}
        if not nuevas:
            continue
        horas = sorted(_hora(l) for l in nuevas.values())
        activo = sum(_segundos(a, b) for a, b in zip(horas, horas[1:])
                     if _segundos(a, b) <= HUECO_ACTIVO_S)
        tramo["activo_s"] = (tramo["activo_s"] or 0) + int(activo)
        llamadas.update({i: {**l, "tramo": intervalo["tramo"]} for i, l in nuevas.items()})
    return {"tramos": tramos, "llamadas": llamadas}


def leer_guardado(raiz: Path, ticket: str) -> dict:
    archivo = harness.ticket_dir(raiz, ticket) / ARCHIVO
    try:
        datos = harness.read_json(archivo)
        return datos if isinstance(datos.get("llamadas"), dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def guardar(raiz: Path, ticket: str, ahora: datetime | None = None) -> dict:
    datos = calcular(raiz, ticket, ahora or datetime.now(timezone.utc),
                     leer_guardado(raiz, ticket).get("llamadas"))
    harness.write_json(harness.ticket_dir(raiz, ticket) / ARCHIVO, datos)
    return datos
