"""Cuánto gastó cada tramo de un ticket: tiempo, tokens, modelo y esfuerzo.

El tiempo de reloj sale de las marcas. Las llamadas al modelo las da un lector por
herramienta; una herramienta sin lector deja sus tramos "sin datos". Se guardan cifras,
nunca texto, en `.harness/tickets/<id>/consumo.json`.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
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


def calcular(raiz: Path, ticket: str, ahora: datetime, guardadas: dict | None = None,
             ventana: tuple[datetime | None, datetime | None] = (None, None),
             todos: list[dict] | None = None, leidas: dict | None = None) -> dict:
    """`guardadas` son llamadas ya escritas: cuentan aunque su registro ya no esté.
    `ventana` recorta los intervalos a un periodo. `todos` (los intervalos del proyecto) y
    `leidas` (las sesiones ya leídas) evitan releer lo mismo por cada ticket."""
    if todos is None:
        todos = marcas.intervalos(marcas.leer(raiz), ahora)
    propios = [dict(i) for i in todos if i["ticket"] == ticket]
    desde, hasta = ventana
    if desde or hasta:
        for intervalo in propios:
            intervalo["inicio"] = max(intervalo["inicio"], desde or intervalo["inicio"])
            intervalo["fin"] = min(intervalo["fin"], hasta or intervalo["fin"])
        propios = [i for i in propios if i["inicio"] <= i["fin"]]
    tramos: dict[str, dict] = {}
    llamadas: dict[str, dict] = {}
    leidas = {} if leidas is None else leidas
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


def _sirve(llamada) -> bool:
    return (isinstance(llamada, dict) and lector_claude.hora_valida(llamada.get("hora"))
            and isinstance(llamada.get("tramo"), str)
            and all(llamada.get(c) is None or lector_claude.entero(llamada[c]) is not None
                    for c in CIFRAS)
            and all(isinstance(llamada.get(c), (str, type(None)))
                    for c in ("sesion", "papel", "modelo", "esfuerzo")))


def leer_guardado(raiz: Path, ticket: str) -> dict:
    """Lo escrito en consumo.json, sin las llamadas que no tengan la forma esperada."""
    archivo = harness.ticket_dir(raiz, ticket) / ARCHIVO
    try:
        datos = harness.read_json(archivo)
        buenas = {i: l for i, l in datos["llamadas"].items() if _sirve(l)}
        return {**datos, "llamadas": buenas}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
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
        if "costo" in llamada:
            previo = fila.get("costo", 0.0)
            fila["costo"] = None if previo is None or llamada["costo"] is None \
                else previo + llamada["costo"]
    return [filas[clave] for clave in sorted(filas)]


def tabla(filas: list[dict], claves: tuple[str, ...]) -> list[str]:
    con_costo = any("costo" in fila for fila in filas)
    titulos = [*claves, "llamadas", *(c.replace("_", " ") for c in CIFRAS),
               *(["costo"] if con_costo else [])]
    lineas = ["| " + " | ".join(titulos) + " |", "|" + "---|" * len(titulos)]
    for fila in filas:
        celdas = [*(str(fila[c]).replace("|", "\\|") for c in claves),
                  str(fila["llamadas"]), *(cifra(fila[c]) for c in CIFRAS)]
        if con_costo:
            celdas.append(SIN_DATOS if fila.get("costo") is None else f"{fila['costo']:.2f}")
        lineas.append("| " + " | ".join(celdas) + " |")
    return lineas


def con_costo(llamadas: list[dict], precios: dict | None) -> list[dict]:
    """Cada llamada con su costo estimado; None si su modelo no tiene precio."""
    if not precios:
        return llamadas
    resultado = []
    for llamada in llamadas:
        precio = precios.get(llamada.get("modelo"))
        costo = None
        if precio and all(llamada.get(c) is not None for c in CIFRAS):
            costo = sum(llamada[c] * precio[c] for c in CIFRAS) / 1_000_000
        resultado.append({**llamada, "costo": costo})
    return resultado


def leer_precios(raiz: Path) -> tuple[dict, str]:
    """(precios por modelo, problema). El archivo lo escribe el humano y es opcional."""
    archivo = Path(raiz) / ".claude" / "precios.json"
    if not archivo.is_file():
        return {}, ""
    try:
        modelos = harness.read_json(archivo)["modelos"]
        entradas = list(modelos.items())
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        return {}, f'precios.json no se pudo leer ({error}): se espera {{"modelos": {{…}}}}'
    buenos, malos = {}, []
    for modelo, precio in entradas:
        valido = isinstance(precio, dict) and all(
            isinstance(precio.get(c), (int, float)) and precio[c] >= 0 for c in CIFRAS)
        if valido:
            buenos[modelo] = precio
        else:
            malos.append(modelo)
    problema = (f"precios.json: a {', '.join(malos)} le faltan precios "
                f"({', '.join(CIFRAS)})") if malos else ""
    return buenos, problema


def texto_de_tramo(datos: dict, nombre: str, precios: dict | None = None) -> list[str]:
    tramo = datos["tramos"][nombre]
    curso = " (en curso)" if tramo["en_curso"] else ""
    lineas = [f"{nombre}{curso} · reloj {duracion(tramo['reloj_s'])} · "
              f"activo {duracion(tramo['activo_s'])}"]
    llamadas = [l for l in datos.get("llamadas", {}).values() if l["tramo"] == nombre]
    if llamadas:
        claves = ("papel", "modelo", "esfuerzo")
        lineas += ["", *tabla(sumar(con_costo(llamadas, precios), claves), claves)]
    lineas += [f"- {SIN_DATOS}: {motivo}" for motivo in tramo["sin_datos"]]
    return lineas


def texto_de_fase(datos: dict, fase_id: str, precios: dict | None = None) -> str:
    nombres = [n for n in (fase_id, reflexion(fase_id)) if n in datos.get("tramos", {})]
    if not nombres:
        return "Sin datos de consumo."
    return "\n\n".join("\n".join(texto_de_tramo(datos, n, precios)) for n in nombres)


def texto_de_cierre(raiz: Path, ticket: str, fase_id: str) -> str:
    """La sección de consumo del cierre. Nunca lanza: el cierre no depende de ella."""
    try:
        precios, problema = leer_precios(raiz)
        texto = texto_de_fase(leer_guardado(raiz, ticket), fase_id, precios)
    except Exception as error:  # noqa: BLE001
        return f"Sin datos de consumo ({type(error).__name__}: {error})."
    return f"{texto}\n\n{problema}" if problema else texto


def texto_de_ticket(datos: dict, precios: dict | None = None) -> str:
    lineas = ["Total del ticket", ""]
    for nombre, tramo in datos.get("tramos", {}).items():
        lineas.append(f"- {nombre}: reloj {duracion(tramo['reloj_s'])}, "
                      f"activo {duracion(tramo['activo_s'])}")
    llamadas = list(datos.get("llamadas", {}).values())
    if llamadas:
        claves = ("papel", "modelo", "esfuerzo")
        lineas += ["", *tabla(sumar(con_costo(llamadas, precios), claves), claves)]
    return "\n".join(lineas)


# --- El corte: lo gastado hasta ahora ----------------------------------------
def _local(dia: date) -> datetime:
    return datetime.combine(dia, time()).astimezone()


def resumen(raiz: Path, ticket: str | None = None, desde: date | None = None,
            hasta: date | None = None, ahora: datetime | None = None) -> dict:
    """Lo gastado hasta `ahora`, sin escribir nada."""
    ahora = ahora or datetime.now(timezone.utc)
    ventana = (_local(desde) if desde else None,
               _local(hasta + timedelta(days=1)) if hasta else None)
    carpeta = harness.tickets_dir(raiz)
    nombres = [ticket] if ticket else sorted(
        p.name for p in (carpeta.iterdir() if carpeta.is_dir() else []) if p.is_dir())
    tickets, sin_datos = {}, []
    todos, leidas = marcas.intervalos(marcas.leer(raiz), ahora), {}
    for nombre in nombres:
        datos = calcular(raiz, nombre, ahora, leer_guardado(raiz, nombre).get("llamadas"),
                         ventana, todos, leidas)
        if datos["tramos"]:
            tickets[nombre] = datos
        elif not (desde or hasta):
            sin_datos.append(f"{nombre}: sin marcas de consumo")
    llamadas = [l for d in tickets.values() for l in d["llamadas"].values()]
    precios, problema = leer_precios(raiz)
    valoradas = con_costo(llamadas, precios)
    return {"ticket": ticket, "desde": desde.isoformat() if desde else None,
            "hasta": hasta.isoformat() if hasta else None, "tickets": tickets,
            "por_papel": sumar(valoradas, ("papel",)),
            "por_modelo": sumar(valoradas, ("modelo", "esfuerzo")),
            "precios": precios, "problema_precios": problema, "sin_datos": sin_datos}


def _total(tramos: dict, campo: str) -> int | None:
    valores = [t[campo] for t in tramos.values() if t[campo] is not None]
    return sum(valores) if valores else None


def render(datos: dict) -> str:
    lineas = ["HARNESS · consumo"]
    if datos["desde"] or datos["hasta"]:
        lineas[0] += f" (desde {datos['desde'] or 'el inicio'} hasta " \
                     f"{datos['hasta'] or 'hoy'})"
    precios = datos["precios"]
    if datos["ticket"]:
        for nombre, ticket in datos["tickets"].items():
            for tramo in ticket["tramos"]:
                lineas += ["", *texto_de_tramo(ticket, tramo, precios)]
    else:
        for nombre, ticket in datos["tickets"].items():
            curso = any(t["en_curso"] for t in ticket["tramos"].values())
            motivos = sorted({m for t in ticket["tramos"].values() for m in t["sin_datos"]})
            lineas += ["", f"{nombre}{' (en curso)' if curso else ''} · reloj "
                           f"{duracion(_total(ticket['tramos'], 'reloj_s'))} · activo "
                           f"{duracion(_total(ticket['tramos'], 'activo_s'))} · "
                           f"{len(ticket['llamadas'])} llamadas"]
            lineas += [f"- {SIN_DATOS}: {m}" for m in motivos]
    if datos["por_papel"]:
        lineas += ["", "Por papel", "", *tabla(datos["por_papel"], ("papel",)),
                   "", "Por modelo", "",
                   *tabla(datos["por_modelo"], ("modelo", "esfuerzo"))]
    if not datos["tickets"]:
        lineas += ["", "Sin datos de consumo."]
    if datos["sin_datos"]:
        lineas += ["", *(f"- {m}" for m in datos["sin_datos"])]
    if datos["problema_precios"]:
        lineas += ["", datos["problema_precios"]]
    return "\n".join(lineas) + "\n"
