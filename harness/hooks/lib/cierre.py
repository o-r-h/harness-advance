"""Cierre de fase: una hoja con lo que la fase encontró, corrigió y dejó aprendido.

`cierre.md` es derivado, como `INDEX.md`: se rearma desde los archivos de estado
de la fase y nunca es fuente de nada. Lo escribe el CLI, no un agente: dice
hechos (quién atrapó cada fallo, qué archivos cambiaron entre intentos, qué
lecciones quedaron y qué piezas se tocaron), no una redacción de lo que pasó.

Un archivo ausente, ilegible o de una versión vieja no detiene el cierre: esa
parte sale como "sin datos".
"""
from __future__ import annotations

import re
from pathlib import Path

from . import biblioteca, consumo, ensayos, harness, piezas

ARCHIVO = "cierre.md"
_ERRORES = (OSError, ValueError, KeyError, TypeError, AttributeError)
_TERMINALES = ("aprobada", "escalado")


def ruta(project_root: Path, ticket_id: str, fase_id: str) -> Path:
    return harness.fase_dir(project_root, ticket_id, fase_id) / ARCHIVO


def _json(archivo: Path) -> dict:
    """El JSON del archivo si es un objeto; {} si falta o no se puede leer."""
    try:
        datos = harness.read_json(archivo) if archivo.is_file() else {}
    except _ERRORES:
        return {}
    return datos if isinstance(datos, dict) else {}


def _una_linea(valor) -> str:
    return " ".join(str(valor).split())


def _quien(fallo: dict, intento: dict) -> str:
    origen = fallo.get("origen")
    if origen == "check":
        ids = [str(c.get("id")) for c in intento["checks"].get("checks") or []
               if isinstance(c, dict) and c.get("resultado") == "fallo"]
        return "checks" + (f" ({', '.join(ids)})" if ids else "")
    if origen == "esceptico":
        juicio = intento["veredicto"].get("juicio_esceptico")
        modelo = juicio.get("modelo") if isinstance(juicio, dict) else None
        return "escéptico" + (f" ({modelo})" if modelo else "")
    if origen == "probador":
        return "probador, en la prueba asistida"
    if origen == "humano":
        prueba = intento["veredicto"].get("prueba_manual")
        paso = prueba.get("fallo_en_paso") if isinstance(prueba, dict) else None
        return "humano, en la prueba manual" + (f" (paso {paso})" if paso is not None else "")
    return str(origen or "desconocido")


_RE_PREFIJO_MANUAL = re.compile(r"^prueba manual: falló en el paso \d+ — ")


def _sin_prefijo(razon: str) -> str:
    """La razón de un fallo humano ya dice el paso en la columna de quién lo atrapó."""
    return _RE_PREFIJO_MANUAL.sub("", razon)


def _huella(intento: dict) -> dict | None:
    valor = intento["checks"].get("huella_cambio")
    return valor if isinstance(valor, dict) else None


def _diferencia(antes: dict, despues: dict) -> dict:
    return {"nuevos": sorted(set(despues) - set(antes)),
            "cambiados": sorted(a for a in set(antes) & set(despues)
                                if antes[a] != despues[a]),
            "quitados": sorted(set(antes) - set(despues))}


def texto_de_cambios(antes: dict, despues: dict) -> str:
    """En una línea, qué archivos cambió una entrega respecto a la anterior, con las
    mismas palabras que la sección «Corregido» del cierre."""
    cambios = _diferencia(antes, despues)
    partes = [f"{titulo}: {', '.join(cambios[clave])}"
              for titulo, clave in (("cambió", "cambiados"), ("nuevo", "nuevos"),
                                    ("ya no forma parte del cambio", "quitados"))
              if cambios[clave]]
    return "; ".join(partes) or "el código quedó igual que en el intento anterior"


def _leer_intento(carpeta: Path) -> dict:
    return {"numero": int(carpeta.name.split("_", 1)[1]),
            "checks": _json(carpeta / "checks.json"),
            "veredicto": _json(carpeta / "veredicto.json"),
            "piezas": _json(carpeta / piezas.ARCHIVO),
            "ensayando": ensayos.encontrado(carpeta),
            "resultado_md": (carpeta / "resultado.md").is_file(),
            "prueba_asistida_md": (carpeta / "prueba_asistida.md").is_file()}


def _intentos(carpeta_fase: Path) -> dict[int, dict]:
    encontrados = {}
    for carpeta in sorted(carpeta_fase.glob("intento_*")) if carpeta_fase.is_dir() else []:
        if carpeta.is_dir() and carpeta.name.split("_", 1)[1].isdigit():
            intento = _leer_intento(carpeta)
            encontrados[intento["numero"]] = intento
    return encontrados


_INTENTO_VACIO = {"checks": {}, "veredicto": {}, "piezas": {}, "ensayando": [],
                  "resultado_md": False,
                  "prueba_asistida_md": False}


def _texto_piezas(foto: dict) -> str:
    """`agent-api v2 · rules.json v1 · dotnet_build.py sin versión`; "" sin foto."""
    partes = []
    agente = foto.get("agente")
    if isinstance(agente, dict):
        partes.append(f"{agente.get('nombre', '?')} {piezas.etiqueta(agente)}")
    reglas = foto.get("reglas")
    if isinstance(reglas, dict):
        partes.append(f"rules.json {piezas.etiqueta(reglas)}")
    for check in foto.get("checks") or []:
        if isinstance(check, dict):
            nombre = str(check.get("ruta", "?")).rsplit("/", 1)[-1]
            partes.append(f"{nombre} {piezas.etiqueta(check)}")
    return " · ".join(partes)


def datos(project_root: Path, ticket_id: str, fase_id: str) -> dict:
    """Lo que dice el cierre, como datos. ValueError si la fase nunca se abrió."""
    raiz = Path(project_root)
    carpeta = harness.fase_dir(raiz, ticket_id, fase_id)
    estado = _json(carpeta / "fase_state.json")
    if not estado:
        raise ValueError(f"la fase '{fase_id}' del ticket '{ticket_id}' no se ha abierto")

    plan = _json(harness.ticket_dir(raiz, ticket_id) / "plan.json")
    fase_plan = next((f for f in plan.get("fases") or []
                      if isinstance(f, dict) and f.get("id") == fase_id), {})
    intentos = _intentos(carpeta)

    encontrado = []
    corregido = []
    fallos = [f for f in estado.get("historial_fallos") or [] if isinstance(f, dict)]
    for fallo in fallos:
        numero = fallo.get("intento")
        intento = intentos.get(numero, _INTENTO_VACIO)
        encontrado.append({"intento": numero, "quien": _quien(fallo, intento),
                           "origen": fallo.get("origen"),
                           "que": _sin_prefijo(_una_linea(fallo.get("razon", "")))})
        siguiente = intentos.get(numero + 1) if isinstance(numero, int) else None
        antes, despues = _huella(intento), _huella(siguiente) if siguiente else None
        corregido.append({
            "tras_intento": numero,
            "intento": numero + 1 if isinstance(numero, int) else None,
            "hecho": siguiente is not None,
            "archivos": _diferencia(antes, despues)
            if antes is not None and despues is not None else None,
            "resultado_md": bool(siguiente and siguiente["resultado_md"])})

    hallazgos = _json(carpeta / "hallazgos.json")
    aprendido = []
    for h in hallazgos.get("hallazgos") or []:
        if not isinstance(h, dict) or not h.get("id"):
            continue
        ref = f"{ticket_id}/{fase_id}/{h['id']}"
        item = {"ref": ref, "id": h["id"], "estado": h.get("estado", "propuesto"),
                "origen": h.get("origen", "reflector"),
                "dimension": h.get("dimension"), "componente": h.get("componente"),
                "leccion": _una_linea(h.get("leccion", "")),
                "reincide": h.get("reincide"), "implementada": None}
        if item["estado"] == "aprobado" and not item["reincide"]:
            try:
                entrada = biblioteca.leer_entrada(raiz, ref)
            except _ERRORES:
                entrada = None
            item["implementada"] = (entrada or {}).get("implementada") or ""
        aprendido.append(item)

    ensayando = [{"intento": n, **fila}
                 for n, i in sorted(intentos.items()) for fila in i["ensayando"]]

    fotos = [{"intento": n, "texto": _texto_piezas(i["piezas"])}
             for n, i in sorted(intentos.items()) if _texto_piezas(i["piezas"])]

    return {
        "ticket_id": ticket_id, "fase_id": fase_id,
        "titulo": _una_linea(fase_plan.get("titulo", "")),
        "estado": estado.get("estado"),
        "cerrada": estado.get("estado") in _TERMINALES,
        "intento_actual": estado.get("intento_actual"),
        "max_reintentos": estado.get("max_reintentos"),
        "pausas": len(estado.get("pausas") or []),
        "reaperturas": [{"intento": r.get("intento"),
                         "motivo": _una_linea(r.get("motivo", ""))}
                        for r in estado.get("reaperturas") or [] if isinstance(r, dict)],
        "encontrado": encontrado, "ensayando": ensayando,
        "corregido": corregido, "aprendido": aprendido,
        "hallazgos_registrados": bool(hallazgos),
        "piezas_por_intento": fotos,
        "piezas_modificadas": piezas.cambios_de(raiz, f"{ticket_id}/{fase_id}/"),
        "consumo": consumo.texto_de_fase(consumo.leer_guardado(raiz, ticket_id), fase_id,
                                         consumo.leer_precios(raiz)[0]),
    }


def _lista(archivos: list[str], tope: int = 12) -> str:
    visibles = ", ".join(f"`{a}`" for a in archivos[:tope])
    return visibles + (f" y {len(archivos) - tope} más" if len(archivos) > tope else "")


_ENTREGA = {"corregido": "corregido", "volvio_a_fallar": "volvió a fallar",
            "sin_entregar": "sin entregar"}


def _celda(texto: str) -> str:
    """El texto dentro de una celda de tabla. La barra se escapa, no se cambia por otro
    signo: lo que se cita (la razón de un rechazo, el detalle de un check) tiene que
    leerse igual que en el estado."""
    return str(texto).replace("|", "\\|")


def _lineas_encontrado(d: dict) -> list[str]:
    lineas = []
    if d["encontrado"]:
        lineas += ["| Intento | Quién lo atrapó | Qué |", "|---|---|---|"]
        lineas += [f"| {e['intento']} | {e['quien']} | {_celda(e['que'])} |"
                   for e in d["encontrado"]]
    elif d["ensayando"]:
        lineas.append("Ningún intento rechazado: ni los checks al entregar, ni el "
                      "escéptico, ni la prueba manual.")
    else:
        lineas.append("Ningún fallo registrado: ni los checks, ni el escéptico, ni la "
                      "prueba manual rechazaron un intento.")
    if d["ensayando"]:
        # Lo que el ejecutor vio y arregló antes de entregar: no costó intento, pero
        # es el mismo error que habría costado uno.
        lineas += ["", "Atrapado ensayando, sin gastar intento "
                       "(`intento_N/ensayos.json`):", "",
                   "| Intento | Ensayo | Check | Qué | Al entregar |", "|---|---|---|---|---|"]
        lineas += [f"| {e['intento']} | {', '.join(str(n) for n in e['ensayos'])} | "
                   f"{e['id']} | {_celda(_una_linea(e['que']))} | "
                   f"{_ENTREGA.get(e['entrega'], e['entrega'])} |" for e in d["ensayando"]]
    return lineas


def _lineas_corregido(d: dict) -> list[str]:
    if not d["corregido"]:
        return ["Nada que corregir."]
    lineas = []
    for c in d["corregido"]:
        if not c["hecho"]:
            cierre = (" La fase escaló sin otro intento." if d["estado"] == "escalado"
                      else " Todavía no hay un intento posterior.")
            lineas.append(f"- Tras el fallo del intento {c['tras_intento']}: sin corrección "
                          f"registrada.{cierre}")
            continue
        encabezado = f"- **Intento {c['intento']}**, tras el fallo del intento {c['tras_intento']}:"
        archivos = c["archivos"]
        if archivos is None:
            lineas.append(f"{encabezado} sin huella con qué comparar.")
        elif not any(archivos.values()):
            lineas.append(f"{encabezado} el código quedó igual que en el intento anterior.")
        else:
            lineas.append(encabezado)
            for titulo, clave in (("cambió", "cambiados"), ("nuevo", "nuevos"),
                                  ("ya no forma parte del cambio", "quitados")):
                if archivos[clave]:
                    lineas.append(f"  - {titulo}: {_lista(archivos[clave])}")
        if c["resultado_md"]:
            lineas.append(f"  - lo que reportó el ejecutor: `intento_{c['intento']}/resultado.md`")
    return lineas


def _lineas_aprendido(d: dict) -> list[str]:
    if not d["hallazgos_registrados"]:
        return ["El reflector todavía no registró hallazgos de esta fase."
                if d["cerrada"] else "La fase no está cerrada: el reflector aún no corrió."]
    if not d["aprendido"]:
        return ["El reflector no encontró lecciones que guardar en esta fase."]
    lineas = []
    for h in d["aprendido"]:
        partes = [f"`{h['ref']}`", h["estado"], h["origen"]]
        if h["dimension"] and h["componente"]:
            partes.append(f"{h['dimension']} → {h['componente']}")
        lineas.append(f"- {' · '.join(partes)} — {h['leccion']}")
        if h["reincide"]:
            lineas.append(f"  - reincidencia de `{h['reincide']}`: se anotó como falla de esa "
                          f"lección")
        elif h["estado"] == "aprobado":
            lineas.append(f"  - pieza: implementada {h['implementada']}" if h["implementada"]
                          else "  - pieza: sin implementar (la lección solo vale como hipótesis)")
    return lineas


def _lineas_piezas(d: dict) -> list[str]:
    lineas = []
    fotos = d["piezas_por_intento"]
    if not fotos:
        lineas.append("Sin foto de las piezas (la fase corrió antes de que se registraran).")
    elif len({f["texto"] for f in fotos}) == 1:
        lineas.append(f"Corrió con: {fotos[0]['texto']}")
    else:
        lineas.append("Las piezas cambiaron entre intentos:")
        lineas += [f"- intento {f['intento']}: {f['texto']}" for f in fotos]
    if d["piezas_modificadas"]:
        lineas += ["", "Versiones nuevas por lecciones de esta fase:"]
        for c in d["piezas_modificadas"]:
            lineas.append(f"- `{c['ruta']}` → v{c['version']} · {c.get('fecha', '')} · "
                          f"{', '.join(c['lecciones'])} — {c.get('nota', '')}")
    return lineas


def render(d: dict) -> str:
    titulo = f" — {d['titulo']}" if d["titulo"] else ""
    estado = d["estado"] if d["cerrada"] else f"{d['estado']} (fase sin cerrar)"
    pausas = f" · {d['pausas']} pausa(s)" if d["pausas"] else ""
    reaperturas = f" · {len(d['reaperturas'])} reapertura(s)" if d["reaperturas"] else ""
    lineas = [f"# Cierre — {d['ticket_id']} / {d['fase_id']}{titulo}", "",
              f"Estado: **{estado}** · intento {d['intento_actual']} de "
              f"{d['max_reintentos']}{pausas}{reaperturas}", ""]
    if d["reaperturas"]:
        lineas += [f"- Reabierta por el humano para el intento {r['intento']}: {r['motivo']}"
                   for r in d["reaperturas"]] + [""]
    lineas += ["Hoja derivada: la rearma el CLI desde el estado de la fase. No se edita.", "",
               "## Encontrado", "", *_lineas_encontrado(d)]
    lineas += ["", "## Corregido", "", *_lineas_corregido(d),
               "", "## Aprendido", "", *_lineas_aprendido(d),
               "", "## Piezas", "", *_lineas_piezas(d),
               "", "## Consumo", "", d["consumo"]]
    return "\n".join(lineas) + "\n"


def escribir(project_root: Path, ticket_id: str, fase_id: str) -> Path:
    destino = ruta(project_root, ticket_id, fase_id)
    destino.write_text(render(datos(project_root, ticket_id, fase_id)), encoding="utf-8")
    return destino
