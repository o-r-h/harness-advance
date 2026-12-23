"""Lo que antes solo pedía el prompt, puesto en un mecanismo.

Tres reglas que los hooks `guard_state.py` (PreToolUse) y `human_mark.py`
(UserPromptSubmit) aplican antes de que una herramienta corra:

1. **El estado lo escribe solo el CLI.** `fase_state.json`, `checks.json`,
   `veredicto.json`, las aprobaciones, la biblioteca: nada de eso se edita a mano ni se
   pisa desde la terminal.
2. **Las decisiones del humano las toma el humano.** Aprobar el plan, dar por buena
   la prueba manual, seguir sin verificar, decidir sobre una lección: el subcomando
   solo corre si en este turno el humano tecleó el comando que lo pide.
3. **Una fase de solo lectura no modifica el proyecto.** `herramientas_permitidas`
   sin `edit` deja de ser un dato que nadie aplica.

No es una caja fuerte: cierra el camino fácil —editar el archivo, redirigir una
salida, correr el subcomando— que es el que toma un agente apurado. Un script
arbitrario todavía puede escribir donde quiera.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from fnmatch import fnmatchcase
from pathlib import Path

from . import harness

CARPETA = ".harness"
ARCHIVO_MARCA = "humano.json"
# Interruptor de emergencia de la marca humana. Lo fija el humano en su entorno antes
# de abrir la sesión: el agente no puede cambiar el entorno con el que corre un hook.
VARIABLE_MARCA = "HARNESS_MARCA_HUMANA"

# Archivos que solo escribe el CLI (o un hook del harness). Los que escribe el agente
# para entregarle algo al CLI tienen otro nombre: `*_entrada.json`, `propuesta_*.json`.
SOLO_CLI = frozenset({
    "current.json", ARCHIVO_MARCA, "ticket_context.json", "ticket_state.json",
    "plan_aprobado.json", "auditoria_plan.json", "fase_state.json", "base.json",
    "hallazgos.json", "curacion.json", "cierre.md", "checks.json", "piezas.json",
    "cambio.diff", "veredicto.json", "ensayo.json", "ensayos.json", "probador.json",
    "marcas.jsonl", "consumo.json",
})
CARPETAS_SOLO_CLI = frozenset({"base_sucios"})
# Los ajustes del proyecto viven en .claude/, fuera de .harness/: los cambia el humano
# con /harness-ajustes y los escribe el CLI.
AJUSTES = "ajustes.json"
EDITAN = frozenset({"edit", "write", "multiedit"})

RE_COMANDO = re.compile(r"^/(?:[\w.-]+:)*(?P<comando>[a-z][a-z0-9-]*)(?:\s+(?P<resto>.*))?$",
                        re.DOTALL)
RE_CLI = re.compile(r"""cli\.py["']?\s+(?P<sub>[a-z][a-z-]*)(?P<resto>[^;&|\n]*)""")
RE_PROYECTO = re.compile(r"""--project[\s=]+(?:"([^"]+)"|'([^']+)'|(\S+))""")
RE_DECISION = re.compile(r"""--decision[\s=]+["']?(ok|no|editar)\b""")
RE_OK = re.compile(r"""--resultado[\s=]+["']?ok\b""")
RE_COMILLAS = re.compile(r"""["'\\]""")
# Comandos de terminal que escriben, borran o mueven lo que reciben como argumento.
ESCRITORES = frozenset({
    "tee", "rm", "mv", "del", "truncate", "remove-item", "move-item", "set-content",
    "add-content", "out-file", "clear-content"})
# Los que corren como comandos el texto que reciben entre comillas.
SHELLS = frozenset({"bash", "sh", "zsh", "dash", "pwsh", "powershell", "cmd", "eval",
                    "ssh", "wsl"})
RE_SED_EN_SITIO = re.compile(r"^-(?:-in-place|[a-zA-Z]*i)")
RE_HEREDOC = re.compile(
    r"""<<-?[ \t]*(['"]?)(\w+)\1([^\n]*)\n(.*?)\n[ \t]*\2[ \t]*(?=\n|$)""", re.DOTALL)
RE_SHELL = re.compile(r"\b(?:" + "|".join(sorted(SHELLS)) + r")\b", re.IGNORECASE)
# Código que escribe. Un `open(...)` que a la vista solo lee no cuenta.
RE_CODIGO_ESCRIBE = re.compile(r"write_text|write_bytes|json\.dump\b|open\(")
RE_ABRE_LEYENDO = re.compile(
    r"""\bopen\(\s*(?!\\?["'][rwaxbt+]+\\?["']\s*[,)])[^,()]*"""
    r"""(?:,\s*(?:mode\s*=\s*)?\\?["']r[bt]?\\?["'])?"""
    r"""(?:,\s*(?:encoding|errors|newline)\s*=\s*[^,()]*)*\s*\)""")
# Lo que va de comilla a comilla sin espacios: en código, así se escribe una ruta. Una
# cadena con espacios es texto, aunque por dentro nombre un archivo.
RE_LITERAL = re.compile(r"""(?<=["'])[^\s"']+(?=["'])""")
RE_VARIABLE = re.compile(r"\$\{[^}]*\}|\$[\w:]*|%\w+%")
RE_ABSOLUTA = re.compile(r"^(?:[/~]|[A-Za-z]:)")
DESCONOCIDO = "?"  # el destino sale de una variable: no se sabe a dónde apunta


# --- Dónde está el proyecto ------------------------------------------------
def raiz_desde(carpeta: str | Path) -> Path | None:
    """El proyecto bajo el harness que contiene esa carpeta: el primero, hacia arriba,
    que tiene `.harness/`."""
    try:
        actual = Path(carpeta).resolve()
    except OSError:
        return None
    return next((c for c in (actual, *actual.parents) if (c / CARPETA).is_dir()), None)


def _raiz_del_archivo(ruta: Path) -> Path | None:
    """El proyecto de un archivo, esté dentro o fuera de `.harness/`."""
    partes = ruta.parts
    if CARPETA in partes:
        return Path(*partes[:partes.index(CARPETA)])
    return raiz_desde(ruta.parent)


# --- 1. El estado lo escribe solo el CLI ------------------------------------
def motivo_archivo(ruta_archivo: str) -> str:
    """Por qué ese archivo no se edita a mano; "" si se puede."""
    ruta = Path(os.path.abspath(ruta_archivo))
    partes = ruta.parts
    if any(partes[i:i + 2] == (".claude", "biblioteca") for i in range(len(partes) - 1)):
        return (f"{ruta.name} es de la biblioteca de lecciones: la escribe solo el CLI, "
                f"cuando el humano decide sobre un hallazgo o una curación")
    if partes[-2:] == (".claude", AJUSTES):
        return (f"{AJUSTES} son los ajustes del proyecto: los cambia el humano con "
                f"/harness-ajustes clave=valor y los escribe solo el CLI")
    if CARPETA not in partes:
        return ""
    dentro = partes[partes.index(CARPETA) + 1:]
    if ruta.name in SOLO_CLI or CARPETAS_SOLO_CLI.intersection(dentro[:-1]):
        return (f"{ruta.name} lo escribe solo el CLI del harness: no se edita a mano. Si "
                f"lo que necesitas no tiene subcomando, díselo al humano")
    if ruta.name == "ticket.md" and (ruta.parent / "plan_aprobado.json").is_file():
        return ("ticket.md es lo que pidió el humano y su plan ya está aprobado: el "
                "requerimiento no se cambia a mitad del ticket")
    return ""


def _estado_que_toca(ruta: str, en_harness: bool) -> str:
    """El nombre del estado al que apunta esa ruta de un comando; "" si no es estado.

    Una ruta suelta (`checks.json`, `fase_1/veredicto.json`) cuenta si el comando
    menciona `.harness`: `cd .harness/... && echo x > plan_aprobado.json`."""
    limpia = ruta.replace("\\", "/").strip("\"'`(){}[],;:")
    partes = [p for p in limpia.split("/") if p not in ("", ".")]
    if not partes:
        return ""
    nombre = partes[-1]
    if any(partes[i:i + 2] == [".claude", "biblioteca"] for i in range(len(partes) - 1)):
        return "la biblioteca de lecciones"
    comodin = RE_VARIABLE.sub("*", nombre)
    if comodin != nombre and any(fnmatchcase(n, comodin) for n in
                                 SOLO_CLI | CARPETAS_SOLO_CLI | {AJUSTES}):
        return DESCONOCIDO  # `$f` puede ser cualquiera; `$f.txt` no es ninguno de estos
    if partes[-2:] == [".claude", AJUSTES] or partes == [AJUSTES]:
        return AJUSTES
    dentro = CARPETA in partes
    if not dentro and not (en_harness and not RE_ABSOLUTA.match(limpia)):
        return ""
    if nombre in SOLO_CLI:
        return nombre
    if dentro and any(c in nombre for c in "*?["):
        return next((n for n in sorted(SOLO_CLI) if fnmatchcase(n, nombre)), "")
    return next((p for p in partes if p in CARPETAS_SOLO_CLI), "")


def _estado_nombrado(comando: str) -> str:
    """El primer archivo de estado que ese comando nombra, esté donde esté. Es la regla
    gruesa: solo se usa cuando no se puede saber a dónde apunta una escritura."""
    if not any(nombre in comando for nombre in (CARPETA, "biblioteca", AJUSTES)):
        return ""
    return next((n for n in sorted(SOLO_CLI | CARPETAS_SOLO_CLI | {AJUSTES})
                 if n in comando), "")


def _sin_texto_de_heredoc(comando: str) -> str:
    """El comando sin el cuerpo de sus heredoc, salvo los que van a una shell: ese
    cuerpo es código o texto para otro programa, no comandos de terminal."""
    def cuerpo(heredoc: re.Match) -> str:
        linea = comando[comando.rfind("\n", 0, heredoc.start()) + 1:heredoc.start()]
        return heredoc[0] if RE_SHELL.search(linea) else heredoc[3]
    return RE_HEREDOC.sub(cuerpo, comando)


def _comandos(texto: str) -> list[tuple[list[tuple[str, bool]], list[str]]]:
    """Los comandos de esa línea de terminal. De cada uno, sus palabras —con si alguna
    parte iba entre comillas— y los destinos de sus redirecciones. Lo que va entre
    comillas es parte de una palabra: ahí dentro nada es un comando ni un separador."""
    comandos: list[tuple[list[tuple[str, bool]], list[str]]] = []
    palabras: list[tuple[str, bool]] = []
    destinos: list[str] = []
    letras: list[str] = []
    comilla, citada, hay, es_destino = "", False, False, False

    def cerrar_palabra() -> None:
        nonlocal citada, hay, es_destino
        if hay:
            if es_destino:
                destinos.append("".join(letras))
            else:
                palabras.append(("".join(letras), citada))
            es_destino = False
        letras.clear()
        citada = hay = False

    def cerrar_comando() -> None:
        nonlocal palabras, destinos
        cerrar_palabra()
        if palabras or destinos:
            comandos.append((palabras, destinos))
        palabras, destinos = [], []

    i = 0
    while i < len(texto):
        c = texto[i]
        if comilla:
            if c == comilla:
                comilla = ""
            else:
                letras.append(c)
        elif c in "\"'":
            comilla, citada, hay = c, True, True
        elif c in " \t":
            cerrar_palabra()
        elif c in ";|&\n()`":
            cerrar_comando()
        elif c == ">":
            cerrar_palabra()
            while texto[i + 1:i + 2] == ">":
                i += 1
            if texto[i + 1:i + 2] == "&":
                i += 1
            # `>&2` y `2>&1` juntan dos salidas: no escriben en ningún archivo.
            es_destino = not (texto[i] == "&" and texto[i + 1:i + 2].isdigit())
        else:
            letras.append(c)
            hay = True
        i += 1
    cerrar_comando()
    return comandos


def _estado_que_escribe_la_terminal(texto: str, en_harness: bool, nivel: int = 0) -> str:
    """El estado sobre el que escribe algún comando de esa línea: el destino de una
    redirección, o un argumento de un comando que escribe, borra o mueve."""
    sin_saber = False
    for palabras, destinos in _comandos(texto):
        sueltas = [Path(p.replace("\\", "/")).name.lower() for p, citada in palabras
                   if not citada]
        argumentos = [p for p, _ in palabras]
        escribe = bool(ESCRITORES.intersection(sueltas)) or (
            "sed" in sueltas and any(RE_SED_EN_SITIO.match(a) for a in argumentos))
        candidatas = destinos + (argumentos if escribe else [])
        if escribe and "xargs" in sueltas:
            candidatas.append("$")  # lo que borra llega por la entrada: no se ve
        tocados = [_estado_que_toca(ruta, en_harness) for ruta in candidatas]
        if nivel < 3 and SHELLS.intersection(sueltas):
            tocados += [_estado_que_escribe_la_terminal(palabra, en_harness, nivel + 1)
                        for palabra, citada in palabras if citada and " " in palabra]
        cierto = next((t for t in tocados if t and t != DESCONOCIDO), "")
        if cierto:
            return cierto
        sin_saber = sin_saber or DESCONOCIDO in tocados
    return DESCONOCIDO if sin_saber else ""


def _estado_que_escribe_el_codigo(comando: str, en_harness: bool) -> str:
    """El estado que ese comando nombra como ruta, si además trae código que escribe.
    Lo que se abre solo para leer no cuenta, ni como escritura ni como ruta."""
    resto = RE_ABRE_LEYENDO.sub("", comando)
    if not RE_CODIGO_ESCRIBE.search(resto):
        return ""
    for literal in RE_LITERAL.finditer(resto):
        tocado = _estado_que_toca(literal[0], en_harness)
        if tocado and tocado != DESCONOCIDO:
            return tocado
    return ""


def motivo_escritura(comando: str) -> str:
    """Por qué ese comando de terminal no corre: escribe sobre el estado del CLI.

    Nombrar un archivo de estado no es escribirlo: leerlo, copiarlo a otro lado o
    citarlo en un texto pasa. Se bloquea cuando la escritura apunta a él. Si el destino
    sale de una variable no se puede saber, y entonces basta con que el comando nombre
    un archivo de estado."""
    en_harness = CARPETA in comando
    tocado = _estado_que_escribe_la_terminal(_sin_texto_de_heredoc(comando), en_harness)
    if tocado in ("", DESCONOCIDO):
        tocado = (_estado_que_escribe_el_codigo(comando, en_harness)
                  or (_estado_nombrado(comando) if tocado else ""))
    if not tocado:
        return ""
    return (f"ese comando escribe sobre {tocado}, que solo escribe el CLI del harness. "
            f"Leerlo sí se puede")


# --- 3. Una fase de solo lectura no modifica el proyecto ---------------------
def motivo_solo_lectura(ruta_archivo: str) -> str:
    ruta = Path(os.path.abspath(ruta_archivo))
    if CARPETA in ruta.parts:
        return ""
    raiz = _raiz_del_archivo(ruta)
    if raiz is None:
        return ""
    actual = harness.read_current(raiz) or {}
    ticket_id, fase_id = actual.get("ticket_id"), actual.get("fase_id")
    if not ticket_id or not fase_id:
        return ""
    carpeta = harness.ticket_dir(raiz, ticket_id)
    estado = harness.read_json(carpeta / fase_id / "fase_state.json").get("estado")
    if estado not in ("en_ejecucion", "en_correccion"):
        return ""
    plan = harness.read_json(carpeta / "plan.json")
    fase = next((f for f in plan.get("fases") or []
                 if isinstance(f, dict) and f.get("id") == fase_id), None)
    permitidas = (fase or {}).get("herramientas_permitidas")
    if not isinstance(permitidas, list):
        return ""
    if EDITAN.intersection(str(h).strip().lower() for h in permitidas):
        return ""
    return (f"la fase '{fase_id}' es de solo lectura: su herramientas_permitidas en "
            f"plan.json no incluye 'edit'. Si de verdad hay que modificar archivos, es "
            f"un cambio de plan, y el plan lo aprueba el humano")


# --- 2. Las decisiones del humano --------------------------------------------
def comando_tecleado(prompt: str) -> tuple[str, str] | None:
    """(comando, argumentos) si el mensaje del humano es un comando con barra."""
    partes = RE_COMANDO.match(prompt.strip()) if isinstance(prompt, str) else None
    if not partes:
        return None
    return partes["comando"], (partes["resto"] or "").strip()


def escribir_marca(raiz: Path, sesion: str | None, prompt: str) -> None:
    tecleado = comando_tecleado(prompt)
    harness.write_json(Path(raiz) / CARPETA / ARCHIVO_MARCA, {
        "sesion": sesion,
        "comando": tecleado[0] if tecleado else None,
        "argumentos": tecleado[1] if tecleado else "",
        "cuando": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })


def leer_marca(raiz: Path) -> dict:
    archivo = Path(raiz) / CARPETA / ARCHIVO_MARCA
    try:
        datos = harness.read_json(archivo) if archivo.is_file() else {}
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def comando_que_decide(subcomando: str, resto: str) -> str | None:
    """El comando con barra que el humano tiene que haber tecleado para que ese
    subcomando del CLI corra; None si no es una decisión suya."""
    if subcomando == "aprobar-plan":
        return "plan-ok"
    if subcomando == "record-manual":
        return "fase-ok" if RE_OK.search(resto) else None
    if subcomando == "run-checks":
        return "fase-sin-verificar" if "--aceptar-sin-verificar" in resto else None
    if subcomando in ("resolver-hallazgo", "resolver-curacion"):
        decision = RE_DECISION.search(resto)
        familia = "hallazgo" if subcomando == "resolver-hallazgo" else "curacion"
        return f"{familia}-{decision[1]}" if decision else f"{familia}-ok"
    if subcomando in ("hallazgo", "hallazgo-hecho"):
        return subcomando
    if subcomando == "reabrir-fase":
        return "fase-reabrir"
    if subcomando == "ajustes":
        # Verlos no decide nada; cambiarlos sí.
        return "harness-ajustes" if cambios_de_ajustes(resto) else None
    return None


def cambios_de_ajustes(resto: str) -> list[str]:
    """Lo que ese `ajustes ...` cambiaría: cada `clave=valor` y cada opción que no sea
    el proyecto. Se comparan como los leería la terminal, sin comillas ni escapes, para
    que `"ensayos"=9` no pase por distinto de `ensayos=9`; y cualquier opción cuenta,
    porque el CLI acepta `--restablecer` abreviado."""
    argumentos = RE_COMILLAS.sub("", RE_PROYECTO.sub(" ", resto)).split()
    return [a for a in argumentos if "=" in a or a.startswith("--")]


def marca_apagada() -> bool:
    return os.environ.get(VARIABLE_MARCA, "").strip().lower() == "off"


def _proyecto_del_comando(comando: str, cwd: str | None) -> Path | None:
    nombrado = RE_PROYECTO.search(comando)
    if nombrado:
        return raiz_desde(next(g for g in nombrado.groups() if g))
    return raiz_desde(cwd) if cwd else None


def motivo_decision(comando: str, cwd: str | None, sesion: str | None) -> str:
    """Por qué ese comando de terminal no corre: toma una decisión que es del humano y
    el humano no la pidió en este turno."""
    if marca_apagada():
        return ""
    for llamada in RE_CLI.finditer(comando):
        subcomando, resto = llamada["sub"], llamada["resto"]
        pedido = comando_que_decide(subcomando, resto)
        if pedido is None:
            continue
        raiz = _proyecto_del_comando(comando, cwd)
        if raiz is None:
            continue
        marca = leer_marca(raiz)
        del_humano = (marca.get("comando") == pedido and bool(sesion)
                      and marca.get("sesion") == sesion)
        if not del_humano:
            return (f"'{subcomando}' es una decisión del humano: solo corre cuando él "
                    f"escribe /{pedido} en este turno. Muéstrale lo que necesita para "
                    f"decidir y detente")
        if (subcomando == "aprobar-plan" and "--sin-auditar" in resto
                and not str(marca.get("argumentos", "")).startswith("sin-auditar")):
            return ("aprobar el plan sin auditar lo decide el humano con sus palabras: "
                    "/plan-ok sin-auditar <motivo>. Él escribió /plan-ok a secas")
        if subcomando == "ajustes":
            tecleado = set(str(marca.get("argumentos", "")).split())
            ajenos = [c for c in cambios_de_ajustes(resto) if c not in tecleado]
            if ajenos:
                return (f"el humano no escribió {', '.join(ajenos)} en /harness-ajustes: "
                        f"los ajustes del proyecto cambian solo a los valores que él "
                        f"tecleó")
        if (subcomando == "reabrir-fase" and "--intentos" in resto
                and "--intentos" not in str(marca.get("argumentos", ""))):
            return ("cuántos intentos más recibe la fase lo decide el humano: sin que él "
                    "escriba --intentos N en /fase-reabrir, la fase se reabre con uno")
    return ""

