"""Registra los hooks del harness en la configuración de su anfitrión.

Corre solo al desplegar (lo llaman deploy.py y deploy.ps1). Va en Python y no en
PowerShell porque el ConvertTo-Json de PS 5.1 corta lo anidado y escapa los
acentos: reescribiría el settings.json del usuario dañándolo.

En Claude Code los deja en settings.json como `command`, con el intérprete por
nombre. En ZCode van en cli/config.json, dentro de `hooks.events`, y como
`process`: intérprete y script por separado, para que no dependan del PATH que
el hook hereda. Además deja `hooks.enabled` en true: ZCode trae los hooks
apagados, y registrados sin eso no corre ninguno (08-12-2026).

Fusiona sus entradas sin tocar nada más: ni hooks ajenos, ni otras claves, ni
su orden, ni sus acentos. Nunca borra entradas. Un archivo roto no se escribe.
"""
import argparse
import copy
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "harness" / "hooks"))
from lib.anfitrion import ANFITRIONES, CLAUDE, ZCODE, actual  # noqa: E402

# (evento, matcher, archivo, anfitriones) de cada hook del harness. La guardia del
# estado y la marca del humano van solo en Claude Code: en ZCode no se capturó qué
# recibe un PreToolUse ni cómo se le niega una herramienta, y registrarlos a ciegas
# podría dejar la sesión sin herramientas (docs/hook-payloads.md). El estado al
# arrancar tampoco: no se capturó cómo le llega al modelo lo que imprime un
# SessionStart de ZCode; allí se pide con el subcomando `estado`.
TABLA = (
    ("PostToolUse", "Edit|Write|MultiEdit", "check_rules.py", ANFITRIONES),
    ("Stop", "", "gate_phase.py", ANFITRIONES),
    ("PreToolUse", "Edit|Write|MultiEdit|NotebookEdit|Bash|PowerShell", "guard_state.py",
     (CLAUDE,)),
    ("UserPromptSubmit", "", "human_mark.py", (CLAUDE,)),
    ("SessionStart", "", "session_start.py", (CLAUDE,)),
)


def _forzar_utf8_en_salidas() -> None:
    """Los mensajes van en español y salen por tuberías que en Windows
    heredan cp1252; esto reconfigura solo stdout y stderr."""
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def _es_nuestro(hook: dict, archivo: str) -> bool:
    """Un hook es del harness solo si nombra el archivo dentro de una carpeta
    llamada literalmente `hooks`, con frontera de separador a ambos lados. Lo
    nombra en `command` (Claude Code) o en alguno de `args` (ZCode). Todo lo
    demás es ajeno y no se toca."""
    if not isinstance(hook, dict):
        return False
    patron = (r"""(^|[\s"'/\\])hooks[/\\]""" + re.escape(archivo)
              + r"""(?=$|[\s"'])""")
    textos = [hook.get("command"), *(hook.get("args") or [])]
    return any(isinstance(t, str) and re.search(patron, t) for t in textos)


def _hook(anfitrion: str, python: str | None, script: Path) -> dict:
    """La entrada del harness para un script, en la forma del anfitrión."""
    if anfitrion == CLAUDE:
        return {"type": "command", "command": f'python "{script}"'}
    return {"type": "process", "command": python or sys.executable, "args": [str(script)]}


def registrar(settings: dict, hooks_dir: str, anfitrion: str = CLAUDE,
              python: str | None = None) -> tuple[dict, list[str]]:
    """Devuelve una copia con los hooks del harness registrados y las líneas
    a imprimir. No muta la entrada. `python` es el intérprete absoluto de los
    hooks de ZCode; por defecto, el que corre esta función."""
    if anfitrion not in ANFITRIONES:
        raise ValueError(f"'{anfitrion}' no es un anfitrión: es {CLAUDE} o {ZCODE}")
    datos = copy.deepcopy(settings)
    lineas: list[str] = []
    bloque = datos.setdefault("hooks", {})
    if not isinstance(bloque, dict):
        raise ValueError('"hooks" debe ser un objeto JSON')
    eventos = bloque
    if anfitrion == ZCODE:
        if bloque.get("enabled") is not True:
            bloque["enabled"] = True
            lineas.append("hooks: activados (enabled)")
        eventos = bloque.setdefault("events", {})
        if not isinstance(eventos, dict):
            raise ValueError('"hooks.events" debe ser un objeto JSON')
    for evento, matcher, archivo, anfitriones in TABLA:
        if anfitrion not in anfitriones:
            continue
        nuevo = _hook(anfitrion, python, Path(hooks_dir) / archivo)
        lista = eventos.setdefault(evento, [])
        nuestras = [entrada for entrada in lista
                    if isinstance(entrada, dict)
                    and any(_es_nuestro(h, archivo) for h in entrada.get("hooks") or [])]
        if not nuestras:
            lista.append({"matcher": matcher, "hooks": [nuevo]})
            lineas.append(f"{evento} ({archivo}): registrado")
            continue
        cambio = False
        avisos: list[str] = []
        for entrada in nuestras:
            propios = [h for h in entrada["hooks"] if _es_nuestro(h, archivo)]
            for hook in propios:
                if any(hook.get(clave) != valor for clave, valor in nuevo.items()):
                    hook.update(nuevo)
                    cambio = True
            if len(propios) == len(entrada["hooks"]):
                if entrada.get("matcher") != matcher:
                    entrada["matcher"] = matcher
                    cambio = True
            elif entrada.get("matcher") != matcher:
                avisos.append(f"{evento} ({archivo}): entrada mixta, matcher sin tocar")
        lineas.append(f"{evento} ({archivo}): "
                      + ("ruta actualizada" if cambio else "ya estaba"))
        lineas.extend(avisos)
        if len(nuestras) > 1:
            lineas.append(f"{evento} ({archivo}): {len(nuestras)} entradas del harness")
    return datos, lineas


def _escribir_atomico(ruta: Path, datos: dict) -> None:
    descriptor, temporal = tempfile.mkstemp(dir=ruta.parent, prefix=ruta.name + ".")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(datos, indent=2, ensure_ascii=False) + "\n")
        os.replace(temporal, ruta)
    except BaseException:
        Path(temporal).unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    _forzar_utf8_en_salidas()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--settings", required=True,
                        help="ruta de la configuración de hooks del anfitrión")
    parser.add_argument("--hooks-dir", required=True,
                        help="carpeta donde quedaron desplegados los hooks")
    parser.add_argument("--anfitrion", choices=ANFITRIONES, default=actual(__file__),
                        help="para quién se registran (por defecto, el de la instalación)")
    parser.add_argument("--python",
                        help="intérprete absoluto de los hooks en ZCode "
                             "(por defecto, el que corre este script)")
    args = parser.parse_args(argv)
    ruta = Path(args.settings)

    existe = ruta.exists()
    if existe:
        try:
            original = json.loads(ruta.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError as error:
            print(f"HARNESS · {ruta} no es JSON válido (línea {error.lineno}, "
                  f"columna {error.colno}): {error.msg}. No se tocó nada.",
                  file=sys.stderr)
            return 1
        if not isinstance(original, dict):
            print(f"HARNESS · {ruta} debe ser un objeto JSON. No se tocó nada.",
                  file=sys.stderr)
            return 1
    else:
        original = {}

    try:
        nuevo, lineas = registrar(original, args.hooks_dir, args.anfitrion, args.python)
    except ValueError as error:
        print(f"HARNESS · {ruta}: {error}. No se tocó nada.", file=sys.stderr)
        return 1
    for linea in lineas:
        print(linea)
    if existe and nuevo == original:
        return 0
    if existe:
        sello = datetime.now().strftime("%d-%m-%Y-%H%M%S")
        shutil.copy2(ruta, ruta.with_name(f"{ruta.name}.bak-{sello}"))
    else:
        ruta.parent.mkdir(parents=True, exist_ok=True)
    _escribir_atomico(ruta, nuevo)
    return 0


if __name__ == "__main__":
    sys.exit(main())
