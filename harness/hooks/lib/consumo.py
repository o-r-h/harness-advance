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


# --- Texto -----------------------------------------------------------------
SIN_DATOS = "sin datos"
CIFRAS = ("entrada", "cache_escrita", "cache_leida", "salida")


def reflexion(fase_id: str) -> str:
    return f"reflexion {fase_id}"


def duracion(segundos: int | None) -> str:
    if segundos is None:
        return SIN_DATOS
    return f"{segundos} s" if segundos < 60 else f"{round(segundos / 60)} min"


def cifra(n: int | None) -> str:
    if n is None:
        return SIN_DATOS
    if n < 1000:
        return str(n)
    return f"{round(n / 1000)} k" if n < 999_500 else f"{n / 1_000_000:.1f} M"


def sumar(llamadas: list[dict], claves: tuple[str, ...]) -> list[dict]:
    """Una fila por combinación de `claves`: cuántas llamadas y sus tokens. Una cifra
    que alguna llamada no trae queda en None: un total a medias engaña."""
    filas: dict[tuple, dict] = {}
    for llamada in llamadas:
        clave = tuple(str(llamada.get(c) or SIN_DATOS) for c in claves)
        fila = filas.setdefault(clave, {**dict(zip(claves, clave)), "llamadas": 0,
                                        **{c: 0 for c in CIFRAS}})
        fila["llamadas"] += 1
        for campo in CIFRAS:
            valor = llamada.get(campo)
            fila[campo] = None if valor is None or fila[campo] is None \
                else fila[campo] + valor
    return [filas[clave] for clave in sorted(filas)]


def tabla(filas: list[dict], claves: tuple[str, ...]) -> list[str]:
    titulos = [*claves, "llamadas", *(c.replace("_", " ") for c in CIFRAS)]
    lineas = ["| " + " | ".join(titulos) + " |", "|" + "---|" * len(titulos)]
    for fila in filas:
        celdas = [*(str(fila[c]).replace("|", "\\|") for c in claves),
                  str(fila["llamadas"]), *(cifra(fila[c]) for c in CIFRAS)]
        lineas.append("| " + " | ".join(celdas) + " |")
    return lineas


def texto_de_tramo(datos: dict, nombre: str) -> list[str]:
    tramo = datos["tramos"][nombre]
    curso = " (en curso)" if tramo["en_curso"] else ""
    lineas = [f"{nombre}{curso} · reloj {duracion(tramo['reloj_s'])} · "
              f"activo {duracion(tramo['activo_s'])}"]
    llamadas = [l for l in datos.get("llamadas", {}).values() if l["tramo"] == nombre]
    if llamadas:
        claves = ("papel", "modelo", "esfuerzo")
        lineas += ["", *tabla(sumar(llamadas, claves), claves)]
    lineas += [f"- {SIN_DATOS}: {motivo}" for motivo in tramo["sin_datos"]]
    return lineas


def texto_de_fase(datos: dict, fase_id: str) -> str:
    nombres = [n for n in (fase_id, reflexion(fase_id)) if n in datos.get("tramos", {})]
    if not nombres:
        return "Sin datos de consumo."
    return "\n\n".join("\n".join(texto_de_tramo(datos, n)) for n in nombres)


def texto_de_ticket(datos: dict) -> str:
    lineas = ["Total del ticket", ""]
    for nombre, tramo in datos.get("tramos", {}).items():
        lineas.append(f"- {nombre}: reloj {duracion(tramo['reloj_s'])}, "
                      f"activo {duracion(tramo['activo_s'])}")
    llamadas = list(datos.get("llamadas", {}).values())
    if llamadas:
        claves = ("papel", "modelo", "esfuerzo")
        lineas += ["", *tabla(sumar(llamadas, claves), claves)]
    return "\n".join(lineas)
