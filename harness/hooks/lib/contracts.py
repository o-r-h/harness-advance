"""Validación de los cinco contratos JSON del harness.

Escrito a mano y sin dependencias: el entorno no tiene jsonschema y el
harness no instala nada. Cada validate_* devuelve una lista de mensajes de
error en español; lista vacía significa dato válido.
"""
from __future__ import annotations

import re

ESTADOS_FASE = frozenset({
    "pendiente", "en_ejecucion", "en_verificacion",
    "esperando_humano", "en_correccion", "aprobada", "escalado", "pausada",
})
# Estados desde los que se puede pausar una fase (y a los que vuelve al reanudar).
ESTADOS_EN_CICLO = frozenset({"en_ejecucion", "en_correccion", "en_verificacion"})
CONFIANZAS = frozenset({"verificado", "por_confirmar"})
ORIGENES = frozenset({"check", "esceptico", "probador", "humano"})
SEVERIDADES = frozenset({"error", "warning"})
RESULTADOS_CHECK = frozenset({"ok", "fallo", "error_check"})
RESULTADOS_PRUEBA = frozenset({"ok", "fallo", "pendiente", "na"})
# Ensayos de `run-checks --ensayo` por intento, y dónde queda el último.
MAX_ENSAYOS = 3
ARCHIVO_ENSAYO = "ensayo.json"
ARCHIVO_ENSAYOS = "ensayos.json"
# Lo que el probador puede decir de un paso. Solo `falla` devuelve la fase a corrección,
# y a lo sumo MAX_DEVOLUCIONES_PROBADOR veces por fase: pasado eso decide el humano.
RESULTADOS_PROBADOR = frozenset({"pasa", "falla", "simulado", "no ejecutado", "bloqueado"})
MAX_DEVOLUCIONES_PROBADOR = 2
ARCHIVO_PROBADOR = "probador.json"

RE_FECHA = re.compile(r"^\d{2}-\d{2}-\d{4}$")
RE_FASE_ID = re.compile(r"^fase_\d+$")
# Nombre de un agente de <proyecto>/.claude/agents/<nombre>.md: nunca una ruta.
RE_AGENTE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")

# Hallazgos: lo que el reflector propone y el humano decide.
DIMENSIONES = frozenset({"proceso", "dominio"})
COMPONENTES = frozenset({"regla", "check", "skill", "hook", "agente"})
CONFIANZAS_HALLAZGO = frozenset({"alta", "media", "baja"})
ESTADOS_HALLAZGO = frozenset({"propuesto", "aprobado", "rechazado"})
ORIGENES_HALLAZGO = frozenset({"reflector", "humano"})
RE_HALLAZGO_ID = re.compile(r"^h\d+$")
# Referencia a otro hallazgo: TICKET/fase_N/hN.
# El ticket no puede traer "\", "." ni "..": la referencia se convierte en una ruta.
# Forma de un id de ticket: la misma que exige la referencia, y ASCII porque el id
# se vuelve nombre de carpeta y de archivo de la biblioteca.
TICKET_ID = r"[A-Za-z0-9][A-Za-z0-9_-]*"
# \Z y no $: en Python `$` acepta un "\n" final, y el id se vuelve nombre de carpeta.
RE_TICKET_ID = re.compile(rf"^{TICKET_ID}\Z")
RE_REFERENCIA = re.compile(rf"^{TICKET_ID}/fase_\d+/h\d+\Z")


def _texto(data: dict, campo: str, errores: list[str], prefijo: str = "") -> None:
    valor = data.get(campo)
    if not isinstance(valor, str) or not valor.strip():
        errores.append(f"{prefijo}{campo}: requerido, string no vacío")


def _lista(data: dict, campo: str, errores: list[str], prefijo: str = "",
           permite_vacia: bool = True) -> None:
    valor = data.get(campo)
    if not isinstance(valor, list):
        errores.append(f"{prefijo}{campo}: requerido, lista")
    elif not permite_vacia and not valor:
        errores.append(f"{prefijo}{campo}: no puede estar vacía")


def validate_prueba_asistida(data: dict) -> list[str]:
    """Qué navegador y qué base usa el probador: null en cualquiera es "no hay"."""
    if not isinstance(data, dict):
        return ["prueba_asistida: requerido, objeto JSON"]
    errores: list[str] = []
    if "navegador" not in data:
        errores.append("navegador: requerido (nombre del servidor, o null si no hay)")
    elif data["navegador"] is not None:
        _texto(data, "navegador", errores)
    if "base" not in data:
        errores.append("base: requerido (objeto, o null si no hay)")
    elif data["base"] is not None:
        base = data["base"]
        if not isinstance(base, dict):
            return errores + ["base: objeto o null"]
        _texto(base, "servidor", errores, "base.")
        if base.get("ambiente") is not None:
            _texto(base, "ambiente", errores, "base.")
        _lista(base, "prohibidas", errores, "base.")
        prohibidas = base.get("prohibidas")
        if isinstance(prohibidas, list) and not all(
                isinstance(h, str) and h.strip() for h in prohibidas):
            errores.append("base.prohibidas: cada una, string no vacío")
        elif isinstance(prohibidas, list) and any(
                "," in h or len(h.split()) != 1 for h in prohibidas):
            # Van tal cual a disallowedTools del probador, que separa por comas.
            errores.append("base.prohibidas: cada una es el nombre de una herramienta, "
                           "sin comas ni espacios")
    return errores


# El prefijo con el que nació el harness. Sigue siendo el de un perfil que no declara
# el suyo, para que los proyectos ya desplegados no cambien de ids.
PREFIJO_TICKET = "ISR"


def prefijo_de_ticket(rules: dict | None) -> str:
    """El prefijo de los ids de ticket del proyecto: `prefijo_ticket` en rules.json.
    Vacío es válido: el id es el número solo. Lanza ValueError si no sirve de id."""
    declarado = rules.get("prefijo_ticket") if isinstance(rules, dict) else None
    if declarado is None:
        return PREFIJO_TICKET
    if not isinstance(declarado, str) or (declarado and not RE_TICKET_ID.match(declarado)):
        raise ValueError(f"prefijo_ticket en rules.json no sirve para armar un id de "
                         f"ticket ({declarado!r}): usa solo letras, dígitos, '-' o '_', "
                         f"empezando por letra o dígito, o \"\" para el número solo")
    return declarado


def id_de_ticket(rules: dict | None, nroticket: str) -> str:
    prefijo = prefijo_de_ticket(rules)
    return f"{prefijo}-{nroticket}" if prefijo else str(nroticket)


def validate_ticket_context(data: dict) -> list[str]:
    if not isinstance(data, dict):
        return ["ticket_context: requerido, objeto JSON"]
    errores: list[str] = []
    for campo in ("ticket_id", "nroticket", "desarrollador", "fecha", "perfil"):
        _texto(data, campo, errores)
    fecha = data.get("fecha")
    if isinstance(fecha, str) and not RE_FECHA.match(fecha):
        errores.append("fecha: formato esperado DD-MM-YYYY")
    return errores


def resolve_check_names(nombres: list[str], rules: dict) -> tuple[list[str], list[str]]:
    """Expande grupos a checks individuales. Devuelve (resueltos, desconocidos)."""
    if not isinstance(rules, dict):
        return [], list(nombres)
    grupos = rules.get("grupos") or {}
    individuales = {r["id"] for r in rules.get("prohibido", []) if isinstance(r, dict) and "id" in r}
    individuales.update(rules.get("checks_estructurales") or [])
    if (rules.get("audit_comments") or {}).get("requerido") is not None:
        individuales.add("audit_comments")
    if rules.get("no_new_deps") is not None:
        individuales.add("no_new_deps")

    resueltos: list[str] = []
    desconocidos: list[str] = []
    for nombre in nombres:
        if nombre in grupos:
            resueltos.extend(grupos[nombre])
        elif nombre in individuales:
            resueltos.append(nombre)
        else:
            desconocidos.append(nombre)
    return resueltos, desconocidos


def checks_obligatorios(rules: dict | None) -> list[str]:
    """Los checks (o grupos) que el perfil exige en toda fase: `checks_obligatorios`
    de rules.json. Qué se verifica no lo elige quien escribe el plan; el plan solo
    agrega."""
    declarados = rules.get("checks_obligatorios") if isinstance(rules, dict) else None
    return [c for c in declarados or [] if isinstance(c, str)] \
        if isinstance(declarados, list) else []


def checks_de_la_fase(fase: dict, rules: dict) -> tuple[list[str], list[str], list[str]]:
    """Los checks que corre una fase: los obligatorios del perfil y los que pide el
    plan, cada uno una sola vez. Devuelve (resueltos, obligatorios que no existen,
    pedidos por el plan que no existen)."""
    obligatorios, sin_obligatorio = resolve_check_names(checks_obligatorios(rules), rules)
    pedidos = [c for c in fase.get("checks_deterministas") or [] if isinstance(c, str)]
    del_plan, sin_pedido = resolve_check_names(pedidos, rules)
    return list(dict.fromkeys(obligatorios + del_plan)), sin_obligatorio, sin_pedido


def _validar_agente_ejecutor(fase: dict, agentes: set[str] | None,
                             errores: list[str], prefijo: str) -> None:
    """Campo opcional: qué subagente ejecuta la fase cuando el perfil tiene varios.

    `agentes` son los nombres disponibles en <proyecto>/.claude/agents/; None
    significa que no hay proyecto contra el cual verificar la existencia.
    """
    if "agente_ejecutor" not in fase:
        return
    agente = fase.get("agente_ejecutor")
    if not isinstance(agente, str) or not agente.strip():
        errores.append(f"{prefijo}agente_ejecutor: si se indica, string no vacío")
    elif not RE_AGENTE.match(agente):
        errores.append(f"{prefijo}agente_ejecutor: se espera el nombre de un agente "
                       f"(minúsculas, dígitos, '-' o '_'), no una ruta: '{agente}'")
    elif agentes is not None and agente not in agentes:
        errores.append(f"{prefijo}agente_ejecutor: '{agente}' no existe en "
                       f".claude/agents/ del proyecto")


def _sin_espacios_de_mas(texto: str) -> str:
    return " ".join(texto.split())


def _validar_citas(fase: dict, requerimiento: str | None,
                   errores: list[str], prefijo: str) -> None:
    """Campo opcional: frases del requerimiento copiadas tal cual, no parafraseadas.

    Con el texto de ticket.md a la vista, cada cita tiene que aparecer en él
    (solo se perdonan los espacios y saltos de línea): así el ejecutor y el
    escéptico trabajan con las palabras del humano y no con un resumen.
    """
    if "citas" not in fase:
        return
    citas = fase.get("citas")
    if not isinstance(citas, list) or not all(isinstance(c, str) and c.strip() for c in citas):
        errores.append(f"{prefijo}citas: si se indica, lista de strings no vacíos")
        return
    if requerimiento is None:
        return
    original = _sin_espacios_de_mas(requerimiento)
    for j, cita in enumerate(citas):
        if _sin_espacios_de_mas(cita) not in original:
            errores.append(f"{prefijo}citas[{j}]: no aparece textual en ticket.md — una "
                           f"cita se copia, no se parafrasea: '{cita[:60]}'")


def validate_plan(data: dict, rules: dict | None = None,
                  agentes: set[str] | None = None,
                  requerimiento: str | None = None) -> list[str]:
    if not isinstance(data, dict):
        return ["plan: requerido, objeto JSON"]
    errores: list[str] = []
    for campo in ("ticket_id", "perfil"):
        _texto(data, campo, errores)
    fases = data.get("fases")
    if not isinstance(fases, list) or not fases:
        errores.append("fases: requerido, lista no vacía")
        return errores

    ids = [f.get("id") for f in fases if isinstance(f, dict)]
    for indice, fase in enumerate(fases):
        prefijo = f"fases[{indice}]."
        if not isinstance(fase, dict):
            errores.append(f"fases[{indice}]: debe ser objeto")
            continue
        _texto(fase, "id", errores, prefijo)
        if isinstance(fase.get("id"), str) and not RE_FASE_ID.match(fase["id"]):
            errores.append(f"{prefijo}id: formato esperado fase_N")
        _texto(fase, "titulo", errores, prefijo)
        _texto(fase, "criterio_exito", errores, prefijo)
        _lista(fase, "pasos", errores, prefijo, permite_vacia=False)
        _lista(fase, "anclajes", errores, prefijo)
        _lista(fase, "checks_deterministas", errores, prefijo)
        _lista(fase, "herramientas_permitidas", errores, prefijo, permite_vacia=False)
        _lista(fase, "depende_de", errores, prefijo)

        for j, ancla in enumerate(fase.get("anclajes") or []):
            if not isinstance(ancla, dict):
                errores.append(f"{prefijo}anclajes[{j}]: debe ser objeto")
                continue
            _texto(ancla, "ref", errores, f"{prefijo}anclajes[{j}].")
            if ancla.get("confianza") not in CONFIANZAS:
                errores.append(f"{prefijo}anclajes[{j}].confianza: "
                               f"esperado uno de {sorted(CONFIANZAS)}")

        prueba = fase.get("prueba_manual")
        if not isinstance(prueba, dict) or not isinstance(prueba.get("requerida"), bool):
            errores.append(f"{prefijo}prueba_manual.requerida: requerido, booleano")

        maximo = fase.get("max_reintentos")
        if not isinstance(maximo, int) or isinstance(maximo, bool) or not 1 <= maximo <= 10:
            errores.append(f"{prefijo}max_reintentos: entero entre 1 y 10")

        for dependencia in fase.get("depende_de") or []:
            if dependencia not in ids:
                errores.append(f"{prefijo}depende_de: '{dependencia}' no es una fase del plan")

        _validar_agente_ejecutor(fase, agentes, errores, prefijo)
        _validar_citas(fase, requerimiento, errores, prefijo)

        if rules is not None:
            _, desconocidos = resolve_check_names(
                [c for c in (fase.get("checks_deterministas") or []) if isinstance(c, str)], rules)
            for nombre in desconocidos:
                errores.append(f"{prefijo}checks_deterministas: '{nombre}' no existe "
                               f"como check ni como grupo en rules.json")
    return errores


def validate_checks_result(data: dict) -> list[str]:
    if not isinstance(data, dict):
        return ["checks_result: requerido, objeto JSON"]
    errores: list[str] = []
    _texto(data, "fase_id", errores)
    if not isinstance(data.get("intento"), int) or isinstance(data.get("intento"), bool):
        errores.append("intento: requerido, entero")
    huella = data.get("huella_cambio")  # opcional: null sin git, ausente en los viejos
    if huella is not None and not (isinstance(huella, dict) and all(
            isinstance(k, str) and isinstance(v, str) for k, v in huella.items())):
        errores.append("huella_cambio: objeto {archivo: sha256}, o null si no hay git")
    base = data.get("base_commit")  # opcional: null sin git o sin commits
    if base is not None and not (isinstance(base, str) and base.strip()):
        errores.append("base_commit: el commit en que se abrió la fase, o null")
    checks = data.get("checks")
    if not isinstance(checks, list):
        errores.append("checks: requerido, lista")
        return errores

    for indice, check in enumerate(checks):
        prefijo = f"checks[{indice}]."
        if not isinstance(check, dict):
            errores.append(f"checks[{indice}]: debe ser objeto")
            continue
        _texto(check, "id", errores, prefijo)
        if check.get("resultado") not in RESULTADOS_CHECK:
            errores.append(f"{prefijo}resultado: esperado uno de {sorted(RESULTADOS_CHECK)}")
        if check.get("resultado") != "ok":
            if check.get("severidad") not in SEVERIDADES:
                errores.append(f"{prefijo}severidad: esperado uno de {sorted(SEVERIDADES)}")
            _texto(check, "detalle", errores, prefijo)

    esperado = resultado_de_checks(checks)
    if data.get("resultado") != esperado:
        errores.append(f"resultado: se esperaba '{esperado}' — un check con severidad "
                       f"'error' y resultado 'fallo' obliga a 'fallo'; si no hay ninguno, "
                       f"un 'error_check' obliga a 'no_verificado'; los 'warning' no "
                       f"bloquean")

    if "sin_verificar_aceptado" in data:  # el humano aceptó seguir sin esos checks
        aceptado = data["sin_verificar_aceptado"]
        if esperado != "no_verificado":
            errores.append("sin_verificar_aceptado: solo vale con resultado 'no_verificado'")
        if not isinstance(aceptado, dict):
            errores.append("sin_verificar_aceptado: debe ser objeto {motivo, checks}")
        else:
            _texto(aceptado, "motivo", errores, "sin_verificar_aceptado.")
            _lista(aceptado, "checks", errores, "sin_verificar_aceptado.",
                   permite_vacia=False)
    return errores


def resultado_de_checks(checks: list) -> str:
    """El agregado de una corrida: 'fallo' si algún check con severidad 'error' falló;
    si no, 'no_verificado' si alguno no pudo correr ('error_check'); si no, 'ok'.

    Un check que no corrió no es un fallo del código, pero tampoco una verificación:
    darlo por 'ok' haría creer que se comprobó lo que nadie comprobó."""
    validos = [c for c in checks if isinstance(c, dict)]
    if any(c.get("resultado") == "fallo" and c.get("severidad") == "error" for c in validos):
        return "fallo"
    if any(c.get("resultado") == "error_check" for c in validos):
        return "no_verificado"
    return "ok"


def validate_resultado_probador(data, guion: list) -> list[str]:
    """Lo que el probador entrega: un resultado por cada paso `agente` del guion.

    `guion` es el `prueba_pasos.json` del intento; los pasos se numeran desde 1, igual
    que en `prueba_manual.md`."""
    pasos = data.get("pasos") if isinstance(data, dict) else None
    if not isinstance(pasos, list) or not all(isinstance(p, dict) for p in pasos):
        return ["debe ser un objeto con 'pasos': una lista de {numero, resultado, visto}"]
    del_agente = {n for n, paso in enumerate(guion, start=1)
                  if isinstance(paso, dict) and paso.get("quien", "humano") == "agente"}
    errores: list[str] = []
    vistos: set[int] = set()
    for i, paso in enumerate(pasos):
        prefijo = f"pasos[{i}]."
        numero = paso.get("numero")
        if not isinstance(numero, int) or isinstance(numero, bool) or numero not in del_agente:
            errores.append(f"{prefijo}numero: '{numero}' no es un paso del probador en el "
                           f"guion (son {sorted(del_agente)})")
            continue
        if numero in vistos:
            errores.append(f"{prefijo}numero: el paso {numero} está repetido")
        vistos.add(numero)
        if paso.get("resultado") not in RESULTADOS_PROBADOR:
            errores.append(f"{prefijo}resultado: esperado uno de "
                           f"{sorted(RESULTADOS_PROBADOR)}")
        elif paso["resultado"] == "falla" and not str(paso.get("visto") or "").strip():
            errores.append(f"{prefijo}visto: una falla dice qué se vio en vez de lo "
                           f"esperado; sin eso el intento siguiente no sabe qué corregir")
    errores += [f"falta el resultado del paso {n}, que el guion le dio al probador"
                for n in sorted(del_agente - vistos)]
    return errores


def validate_veredicto(data: dict) -> list[str]:
    if not isinstance(data, dict):
        return ["veredicto: requerido, objeto JSON"]
    errores: list[str] = []
    _texto(data, "fase_id", errores)
    if not isinstance(data.get("intento"), int) or isinstance(data.get("intento"), bool):
        errores.append("intento: requerido, entero")
    if not isinstance(data.get("aprobado"), bool):
        errores.append("aprobado: requerido, booleano")

    juicio = data.get("juicio_esceptico")
    if not isinstance(juicio, dict):
        errores.append("juicio_esceptico: requerido, objeto")
        return errores
    if not isinstance(juicio.get("aprobado"), bool):
        errores.append("juicio_esceptico.aprobado: requerido, booleano")
    for campo in ("razones_rechazo", "claims_sin_evidencia", "anclajes_sin_resolver"):
        _lista(juicio, campo, errores, "juicio_esceptico.")
    if juicio.get("aprobado") is False and not (juicio.get("razones_rechazo") or []):
        errores.append("juicio_esceptico.razones_rechazo: un rechazo exige al menos una razón")
    if "modelo" in juicio:  # opcional: qué modelo de Claude juzgó (veredictos viejos no lo traen)
        _texto(juicio, "modelo", errores, "juicio_esceptico.")

    prueba = data.get("prueba_manual")
    if not isinstance(prueba, dict):
        errores.append("prueba_manual: requerido, objeto")
        return errores
    if not isinstance(prueba.get("requerida"), bool):
        errores.append("prueba_manual.requerida: requerido, booleano")
    if prueba.get("resultado") not in RESULTADOS_PRUEBA:
        errores.append(f"prueba_manual.resultado: esperado uno de {sorted(RESULTADOS_PRUEBA)}")

    prueba_ok = (prueba.get("resultado") == "ok") or (prueba.get("requerida") is False)
    if data.get("aprobado") is True and not (juicio.get("aprobado") and prueba_ok):
        errores.append("aprobado: no puede ser true si el escéptico rechazó o si la "
                       "prueba manual requerida no resultó 'ok'")
    return errores


TIPOS_OBJECION = frozenset({
    "requerimiento_sin_cubrir", "fuera_de_alcance", "criterio_no_verificable",
    "anclaje_no_sostiene", "supuesto_sin_marcar", "verificacion_insuficiente",
    "orden_de_fases",
})


def validate_auditoria_plan(data: dict, plan: dict | None = None) -> list[str]:
    """Lo que devuelve el auditor del plan: aprueba sin objeciones, o rechaza con al
    menos una; cada objeción dice de qué fase es (o `plan`), de qué tipo y con qué
    evidencia."""
    if not isinstance(data, dict):
        return ["auditoria_plan: requerido, objeto JSON"]
    errores: list[str] = []
    _texto(data, "ticket_id", errores)
    aprobado = data.get("aprobado")
    if not isinstance(aprobado, bool):
        errores.append("aprobado: requerido, booleano")
    objeciones = data.get("objeciones")
    if not isinstance(objeciones, list):
        errores.append("objeciones: requerido, lista")
        return errores
    if aprobado is True and objeciones:
        errores.append("aprobado: no puede ser true con objeciones; si alguna objeción "
                       "se sostiene, el plan no está aprobado")
    if aprobado is False and not objeciones:
        errores.append("objeciones: un rechazo exige al menos una objeción")
    fases = {f.get("id") for f in (plan or {}).get("fases") or [] if isinstance(f, dict)}
    for indice, objecion in enumerate(objeciones):
        prefijo = f"objeciones[{indice}]."
        if not isinstance(objecion, dict):
            errores.append(f"objeciones[{indice}]: debe ser objeto")
            continue
        fase_id = objecion.get("fase_id")
        if fase_id != "plan" and not (isinstance(fase_id, str) and RE_FASE_ID.match(fase_id)):
            errores.append(f"{prefijo}fase_id: esperado 'plan' o fase_N")
        elif plan is not None and fase_id != "plan" and fase_id not in fases:
            errores.append(f"{prefijo}fase_id: '{fase_id}' no es una fase del plan")
        if objecion.get("tipo") not in TIPOS_OBJECION:
            errores.append(f"{prefijo}tipo: esperado uno de {sorted(TIPOS_OBJECION)}")
        _texto(objecion, "detalle", errores, prefijo)
        _texto(objecion, "evidencia", errores, prefijo)
    return errores


def _validar_pausas(data: dict, errores: list[str]) -> None:
    """`pausas` es opcional, salvo en una fase pausada, donde no puede faltar ni ir vacía."""
    if "pausas" not in data:
        if data.get("estado") == "pausada":
            errores.append("pausas: requerido en una fase pausada, lista no vacía")
        return
    pausas = data["pausas"]
    if not isinstance(pausas, list):
        errores.append("pausas: debe ser lista")
        return
    if data.get("estado") == "pausada" and not pausas:
        errores.append("pausas: no puede estar vacía en una fase pausada")
    for indice, pausa in enumerate(pausas):
        prefijo = f"pausas[{indice}]."
        if not isinstance(pausa, dict):
            errores.append(f"pausas[{indice}]: debe ser objeto")
            continue
        if pausa.get("desde") not in ESTADOS_EN_CICLO:
            errores.append(f"{prefijo}desde: esperado uno de {sorted(ESTADOS_EN_CICLO)}")
        fecha = pausa.get("fecha")
        if not isinstance(fecha, str) or not RE_FECHA.match(fecha):
            errores.append(f"{prefijo}fecha: formato esperado dd-mm-aaaa")
        _texto(pausa, "motivo", errores, prefijo)


def _validar_reaperturas(data: dict, errores: list[str]) -> None:
    """`reaperturas` es opcional: una entrada por cada vez que el humano reabrió la
    fase después de que escaló."""
    if "reaperturas" not in data:
        return
    reaperturas = data["reaperturas"]
    if not isinstance(reaperturas, list):
        errores.append("reaperturas: debe ser lista")
        return
    for indice, reapertura in enumerate(reaperturas):
        prefijo = f"reaperturas[{indice}]."
        if not isinstance(reapertura, dict):
            errores.append(f"reaperturas[{indice}]: debe ser objeto")
            continue
        fecha = reapertura.get("fecha")
        if not isinstance(fecha, str) or not RE_FECHA.match(fecha):
            errores.append(f"{prefijo}fecha: formato esperado dd-mm-aaaa")
        _texto(reapertura, "motivo", errores, prefijo)
        for campo in ("intentos", "intento"):
            valor = reapertura.get(campo)
            if not isinstance(valor, int) or isinstance(valor, bool) or valor < 1:
                errores.append(f"{prefijo}{campo}: entero mayor o igual a 1")


def validate_fase_state(data: dict) -> list[str]:
    if not isinstance(data, dict):
        return ["fase_state: requerido, objeto JSON"]
    errores: list[str] = []
    _texto(data, "fase_id", errores)
    if data.get("estado") not in ESTADOS_FASE:
        errores.append(f"estado: esperado uno de {sorted(ESTADOS_FASE)}")

    intento = data.get("intento_actual")
    maximo = data.get("max_reintentos")
    for campo, valor in (("intento_actual", intento), ("max_reintentos", maximo)):
        if not isinstance(valor, int) or isinstance(valor, bool) or valor < 1:
            errores.append(f"{campo}: entero mayor o igual a 1")
    if isinstance(intento, int) and isinstance(maximo, int) and not isinstance(intento, bool):
        if intento > maximo:
            errores.append("intento_actual: no puede exceder max_reintentos "
                           "(al excederlo la fase pasa a 'escalado')")

    _validar_pausas(data, errores)
    _validar_reaperturas(data, errores)

    historial = data.get("historial_fallos")
    if not isinstance(historial, list):
        errores.append("historial_fallos: requerido, lista")
        return errores
    for indice, fallo in enumerate(historial):
        prefijo = f"historial_fallos[{indice}]."
        if not isinstance(fallo, dict):
            errores.append(f"historial_fallos[{indice}]: debe ser objeto")
            continue
        if not isinstance(fallo.get("intento"), int) or isinstance(fallo.get("intento"), bool):
            errores.append(f"{prefijo}intento: requerido, entero")
        if fallo.get("origen") not in ORIGENES:
            errores.append(f"{prefijo}origen: esperado uno de {sorted(ORIGENES)}")
        _texto(fallo, "razon", errores, prefijo)
    return errores


def _validar_reincide(item: dict, errores: list[str], prefijo: str) -> None:
    """Campo opcional: referencia al hallazgo anterior del que éste es reincidencia."""
    if "reincide" not in item:
        return
    valor = item["reincide"]
    if not isinstance(valor, str) or not RE_REFERENCIA.fullmatch(valor):
        errores.append(f"{prefijo}reincide: formato esperado TICKET/fase_N/hN")


def _validar_item_reflector(item: dict, errores: list[str], prefijo: str) -> None:
    """Campos que comparten la propuesta del reflector y el hallazgo guardado."""
    for campo in ("senal", "leccion", "evidencia"):
        _texto(item, campo, errores, prefijo)
    for campo, valores in (("confianza", CONFIANZAS_HALLAZGO),
                           ("dimension", DIMENSIONES),
                           ("componente", COMPONENTES)):
        if item.get(campo) not in valores:
            errores.append(f"{prefijo}{campo}: esperado uno de {sorted(valores)}")
    _validar_reincide(item, errores, prefijo)


def validate_propuesta_hallazgos(data: dict) -> list[str]:
    if not isinstance(data, dict):
        return ["hallazgos: requerido, objeto JSON"]
    errores: list[str] = []
    _texto(data, "fase_id", errores)
    fase_id = data.get("fase_id")
    if isinstance(fase_id, str) and fase_id.strip() and not RE_FASE_ID.match(fase_id):
        errores.append("fase_id: formato esperado fase_N")
    hallazgos = data.get("hallazgos")
    if not isinstance(hallazgos, list):
        errores.append("hallazgos: requerido, lista (puede venir vacía)")
        return errores
    for indice, item in enumerate(hallazgos):
        prefijo = f"hallazgos[{indice}]."
        if not isinstance(item, dict):
            errores.append(f"hallazgos[{indice}]: debe ser objeto")
            continue
        _validar_item_reflector(item, errores, prefijo)
    return errores


def validate_hallazgos(data: dict) -> list[str]:
    if not isinstance(data, dict):
        return ["hallazgos: requerido, objeto JSON"]
    errores: list[str] = []
    for campo in ("ticket_id", "fase_id"):
        _texto(data, campo, errores)
    hallazgos = data.get("hallazgos")
    if not isinstance(hallazgos, list):
        errores.append("hallazgos: requerido, lista")
        return errores

    vistos: set[str] = set()
    for indice, item in enumerate(hallazgos):
        prefijo = f"hallazgos[{indice}]."
        if not isinstance(item, dict):
            errores.append(f"hallazgos[{indice}]: debe ser objeto")
            continue
        identificador = item.get("id")
        if not isinstance(identificador, str) or not RE_HALLAZGO_ID.match(identificador):
            errores.append(f"{prefijo}id: requerido, formato esperado hN")
        elif identificador in vistos:
            errores.append(f"{prefijo}id: '{identificador}' duplicado")
        else:
            vistos.add(identificador)
        if item.get("origen") not in ORIGENES_HALLAZGO:
            errores.append(f"{prefijo}origen: esperado uno de {sorted(ORIGENES_HALLAZGO)}")
        if item.get("estado") not in ESTADOS_HALLAZGO:
            errores.append(f"{prefijo}estado: esperado uno de {sorted(ESTADOS_HALLAZGO)}")

        if item.get("origen") == "humano":
            _texto(item, "leccion", errores, prefijo)
            if "dimension" in item and item["dimension"] not in DIMENSIONES:
                errores.append(f"{prefijo}dimension: esperado uno de {sorted(DIMENSIONES)}")
            if "componente" in item and item["componente"] not in COMPONENTES:
                errores.append(f"{prefijo}componente: esperado uno de {sorted(COMPONENTES)}")
            _validar_reincide(item, errores, prefijo)
        elif item.get("origen") == "reflector":
            _validar_item_reflector(item, errores, prefijo)

        if item.get("estado") == "rechazado":
            _texto(item, "motivo", errores, prefijo)
    return errores


# --- Curación de la biblioteca -------------------------------------------------

TIPOS_CURACION = {"retirar", "fusionar"}
ESTADOS_CURACION = {"propuesto", "aprobado", "rechazado"}
RE_CURACION_ID = re.compile(r"^c\d+$")


def _ref(valor, errores: list[str], campo: str) -> None:
    if not isinstance(valor, str) or not RE_REFERENCIA.fullmatch(valor):
        errores.append(f"{campo}: esperado una referencia TICKET/fase_N/hN")


def _validar_accion_curacion(accion, errores: list[str], prefijo: str) -> None:
    if not isinstance(accion, dict):
        errores.append(f"{prefijo[:-1]}: debe ser objeto")
        return
    tipo = accion.get("tipo")
    if tipo not in TIPOS_CURACION:
        errores.append(f"{prefijo}tipo: esperado uno de {sorted(TIPOS_CURACION)}")
        return
    _texto(accion, "motivo", errores, prefijo)
    if tipo == "retirar":
        _ref(accion.get("ref"), errores, f"{prefijo}ref")
        return
    refs = accion.get("refs")
    if not isinstance(refs, list) or len(refs) < 2:
        errores.append(f"{prefijo}refs: requerido, lista de 2 referencias o más")
        return
    for j, ref in enumerate(refs):
        _ref(ref, errores, f"{prefijo}refs[{j}]")
    if len(set(map(str, refs))) != len(refs):
        errores.append(f"{prefijo}refs: hay referencias repetidas")
    if accion.get("destino") not in refs:
        errores.append(f"{prefijo}destino: debe ser una de refs")
    _texto(accion, "leccion", errores, prefijo)
    if "senal" in accion:
        _texto(accion, "senal", errores, prefijo)


def validate_propuesta_curacion(data: dict) -> list[str]:
    """Lo que devuelve el curador: {"acciones": [...]}, lista que puede ir vacía."""
    if not isinstance(data, dict) or not isinstance(data.get("acciones"), list):
        return ["acciones: requerido, lista"]
    errores: list[str] = []
    for i, accion in enumerate(data["acciones"]):
        _validar_accion_curacion(accion, errores, f"acciones[{i}].")
    return errores


def validate_curacion(data: dict) -> list[str]:
    """El estado en .harness/curacion.json: las acciones con id, estado y fechas."""
    errores = validate_propuesta_curacion(data)
    if errores:
        return errores
    vistos: set[str] = set()
    for i, accion in enumerate(data["acciones"]):
        prefijo = f"acciones[{i}]."
        identificador = accion.get("id")
        if not isinstance(identificador, str) or not RE_CURACION_ID.match(identificador):
            errores.append(f"{prefijo}id: requerido, formato esperado cN")
        elif identificador in vistos:
            errores.append(f"{prefijo}id: '{identificador}' duplicado")
        else:
            vistos.add(identificador)
        if accion.get("estado") not in ESTADOS_CURACION:
            errores.append(f"{prefijo}estado: esperado uno de {sorted(ESTADOS_CURACION)}")
        for campo in ("fecha_propuesta", "fecha_resuelta"):
            valor = accion.get(campo)
            if (campo == "fecha_propuesta" or valor is not None) and (
                    not isinstance(valor, str) or not RE_FECHA.match(valor)):
                errores.append(f"{prefijo}{campo}: formato esperado DD-MM-YYYY")
        if accion.get("estado") == "rechazado":
            _texto(accion, "motivo_rechazo", errores, prefijo)
    return errores
