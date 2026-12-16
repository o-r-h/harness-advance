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
RE_ESCRIBE = re.compile(
    r"(?<![\d&>])>{1,2}(?![&>])|\btee\b|\bsed\s+-i|\brm\s|\bmv\s|\bdel\s|\btruncate\b"
    r"|Remove-Item|Move-Item|Set-Content|Add-Content|Out-File|Clear-Content"
    r"|write_text|write_bytes|json\.dump\b|open\(", re.IGNORECASE)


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


def motivo_escritura(comando: str) -> str:
    """Por qué ese comando de terminal no corre: escribe sobre el estado del CLI."""
    if not any(nombre in comando for nombre in (CARPETA, "biblioteca", AJUSTES)):
        return ""
    if not RE_ESCRIBE.search(comando):
        return ""
    tocado = next((n for n in sorted(SOLO_CLI | CARPETAS_SOLO_CLI | {AJUSTES})
                   if n in comando), None)
    if tocado is None:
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

