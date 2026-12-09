"""Despliega el harness genérico en el anfitrión y, si se dice, el perfil en el proyecto.

Hace lo que hace deploy.ps1 (Claude Code en Windows) y corre en cualquier sistema.
ZCode trae los agentes y los hooks en otras carpetas y con otro formato, así que se
despliega indicándolo:

    python3 deploy.py -Anfitrion zcode -ModeloEjecutor <proveedor/modelo> -ModeloEsceptico <proveedor/modelo>
    python3 deploy.py -Anfitrion zcode -Proyecto ~/proyectos/mi-api -Perfil crud-api

Sin -Proyecto instala solo el harness genérico. Con Claude Code no cambia nada de lo
que hacía deploy.ps1: allí los modelos se pasan en cada llamada y no al desplegar.
El perfil del proyecto vive en `.claude/` para los dos anfitriones; ZCode además
recibe en `.zcode/agents/` una copia adaptada de sus agentes (08-12-2026).
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
sys.path.insert(0, str(AQUI / "harness" / "hooks"))
import registrar_hooks  # noqa: E402
from lib.anfitrion import (ANFITRIONES, CARPETA, CLAUDE, ESCEPTICO, NOMBRE, VARIABLE,  # noqa: E402
                           ZCODE, adaptar_agente, adaptar_texto, archivo_de_hooks_en,
                           interprete_para_textos, invocacion_del_cli, modelo_valido,
                           sincronizar_agentes)

PERFIL_POR_DEFECTO = "crud-api"
CARPETAS = ("hooks", "agents", "skills", "commands")
# probe_hook.py es la sonda temporal que documentó los payloads: no es parte del
# harness final y no tiene por qué vivir instalado.
NO_SE_INSTALA = ("probe_hook.py", ".DS_Store")
LINEA_DEL_GITIGNORE = ".harness/"


@contextlib.contextmanager
def _como(anfitrion: str):
    """Mientras dura el despliegue, la librería se comporta como en ese anfitrión."""
    anterior = os.environ.get(VARIABLE)
    os.environ[VARIABLE] = anfitrion
    try:
        yield
    finally:
        if anterior is None:
            del os.environ[VARIABLE]
        else:
            os.environ[VARIABLE] = anterior


def _sirve(interprete: str) -> bool:
    """Si el intérprete alcanza la versión que pide el harness (3.12)."""
    try:
        prueba = subprocess.run(
            [interprete, "-c", "import sys; raise SystemExit(sys.version_info < (3, 12))"],
            capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return prueba.returncode == 0


def _interprete(pedido: str | None) -> tuple[str, str | None]:
    """(intérprete de los hooks en ZCode, aviso si hubo que cambiar el del PATH).

    Es el que se pida, o el `python3` del PATH si alcanza (es el que nombran los
    prompts), o con el que corre este despliegue.
    """
    if pedido:
        if not (Path(pedido).is_file() or shutil.which(pedido)):
            raise ValueError(f"no existe el intérprete {pedido}")
        return pedido, None
    en_el_path = shutil.which(interprete_para_textos())
    if en_el_path and _sirve(en_el_path):
        return en_el_path, None
    return sys.executable, (f"El {interprete_para_textos()} del PATH ({en_el_path or 'sin '
                            f'resolver'}) no llega a Python 3.12: los hooks corren con "
                            f"{sys.executable}")


def _copiar(origen: Path, destino: Path) -> None:
    """Copia el árbol sin lo que no se instala ni la basura del sistema o de Python."""
    for archivo in sorted(origen.rglob("*")):
        if (not archivo.is_file() or "__pycache__" in archivo.parts
                or archivo.name in NO_SE_INSTALA):
            continue
        final = destino / archivo.relative_to(origen)
        final.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(archivo, final)


def _instalar(fuente: Path, destino: Path, anfitrion: str,
              modelo_esceptico: str | None) -> list[str]:
    """El harness genérico en la carpeta del anfitrión, en el formato que este entiende."""
    lineas: list[str] = []
    for carpeta in CARPETAS:
        origen, final = fuente / "harness" / carpeta, destino / carpeta
        if not origen.is_dir():
            continue
        _copiar(origen, final)
        if anfitrion == ZCODE:
            for archivo in sorted(origen.rglob("*.md")):
                if not archivo.is_file() or archivo.name in NO_SE_INSTALA:
                    continue
                # Solo el escéptico juzga con un modelo fijado; los demás ayudan con el de la sesión.
                modelo = modelo_esceptico if archivo.name == ESCEPTICO else None
                texto = archivo.read_text(encoding="utf-8")
                texto = (adaptar_agente(texto, modelo=modelo) if carpeta == "agents"
                         else adaptar_texto(texto, ZCODE, interprete_para_textos()))
                (final / archivo.relative_to(origen)).write_text(texto, encoding="utf-8",
                                                                 newline="\n")
        lineas.append(f"harness/{carpeta} -> {final}")
    return lineas


def _perfil(fuente: Path, proyecto: Path, nombre: str, modelo_ejecutor: str | None) -> list[str]:
    ruta = fuente / "profiles" / nombre
    if not ruta.is_dir():
        raise ValueError(f"No existe el perfil: {ruta}")
    destino = proyecto / ".claude"
    _copiar(ruta, destino)
    lineas = [f"profiles/{nombre} -> {destino}"]
    # El estado del ciclo no se versiona: arranca limpio en cada clon.
    gitignore = proyecto / ".gitignore"
    texto = gitignore.read_text(encoding="utf-8") if gitignore.is_file() else ""
    if not any(linea.strip().rstrip("/") == ".harness" for linea in texto.splitlines()):
        with gitignore.open("a", encoding="utf-8", newline="\n") as f:
            f.write(("" if not texto or texto.endswith("\n") else "\n") + LINEA_DEL_GITIGNORE
                    + "\n")
        lineas.append(f"Agregado '{LINEA_DEL_GITIGNORE}' al .gitignore del proyecto")
    return lineas + sincronizar_agentes(proyecto, modelo=modelo_ejecutor)


def _hooks(global_dir: Path, anfitrion: str, interprete: str | None,
           sin_hooks: bool) -> list[str]:
    """Registra los dos hooks, o dice cómo hacerlo a mano si no se tocó la configuración."""
    config = archivo_de_hooks_en(global_dir, anfitrion)
    hooks_dir = global_dir / "hooks"
    if sin_hooks:
        bloque, _ = registrar_hooks.registrar({}, str(hooks_dir), anfitrion, interprete)
        return ["", f"Con -SinHooks no se toca {config}. Registra los hooks a mano:",
                "Fusiona esto dentro del objeto 'hooks' existente (no reemplaces el archivo):",
                "", json.dumps(bloque["hooks"], indent=2, ensure_ascii=False)]
    capturado = io.StringIO()
    argumentos = ["--settings", str(config), "--hooks-dir", str(hooks_dir),
                  "--anfitrion", anfitrion, *(["--python", interprete] if interprete else [])]
    with contextlib.redirect_stdout(capturado):
        codigo = registrar_hooks.main(argumentos)
    if codigo:
        raise ValueError(f"registrar_hooks.py falló (ver el mensaje de arriba); la "
                         f"configuración de hooks quedó como estaba ({config}). Usa -SinHooks "
                         f"para registrarlos a mano.")
    return capturado.getvalue().splitlines()


def desplegar(fuente: Path, *, anfitrion: str = CLAUDE, casa: Path | None = None,
              perfil: str = PERFIL_POR_DEFECTO, proyecto: Path | None = None,
              sin_hooks: bool = False, modelo_ejecutor: str | None = None,
              modelo_esceptico: str | None = None,
              python: str | None = None) -> list[str]:
    """Despliega y devuelve las líneas a imprimir. ValueError si no pudo empezar."""
    if anfitrion not in ANFITRIONES:
        raise ValueError(f"'{anfitrion}' no es un anfitrión: es {CLAUDE} o {ZCODE}")
    en_zcode = anfitrion == ZCODE
    fuente = Path(fuente).resolve()
    casa = Path(casa) if casa is not None else Path.home()
    proyecto = Path(proyecto) if proyecto is not None else None
    if proyecto is not None and not proyecto.is_dir():
        raise ValueError(f"No existe el proyecto: {proyecto}")
    for modelo in (modelo_ejecutor, modelo_esceptico):
        if modelo is not None and not modelo_valido(modelo):
            raise ValueError(f"'{modelo}' no es un modelo: es un alias de Claude (sonnet, "
                             f"opus, haiku) o proveedor/modelo")
    version = ".".join(str(n) for n in sys.version_info[:3])
    if sys.version_info < (3, 12):
        raise ValueError(f"el harness necesita Python 3.12 o más y este despliegue corre con "
                         f"{version}")
    interprete, aviso = _interprete(python) if en_zcode else (None, None)

    global_dir = casa / CARPETA[anfitrion]
    lineas = _instalar(fuente, global_dir, anfitrion, modelo_esceptico)
    if proyecto is not None:
        with _como(anfitrion):
            lineas += _perfil(fuente, proyecto, perfil, modelo_ejecutor)
    if not en_zcode and (modelo_ejecutor or modelo_esceptico):
        lineas.append("Con Claude Code los modelos no se fijan al desplegar: se ignoran.")
    if aviso:
        lineas.append(aviso)
    lineas += _hooks(global_dir, anfitrion, interprete, sin_hooks)
    doctor = f"{invocacion_del_cli(anfitrion, interprete_para_textos())} doctor"
    if proyecto is not None:
        doctor += f" --project {proyecto}"
    return lineas + ["", f"Abre una sesión nueva en {NOMBRE[anfitrion]}: los agentes y los "
                        "hooks se leen al empezar.", f"Compruébalo con: {doctor}"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-Proyecto", "--proyecto", dest="proyecto",
                        help="proyecto que recibe el perfil; sin él, solo se instala el harness")
    parser.add_argument("-Perfil", "--perfil", dest="perfil", default=PERFIL_POR_DEFECTO)
    parser.add_argument("-Anfitrion", "--anfitrion", dest="anfitrion", choices=ANFITRIONES,
                        default=CLAUDE, help="para quién se instala (por defecto, Claude Code)")
    parser.add_argument("-SinHooks", "--sin-hooks", dest="sin_hooks", action="store_true",
                        help="no toca la configuración de hooks: imprime el bloque para pegarlo")
    parser.add_argument("-ModeloEjecutor", "--modelo-ejecutor", dest="modelo_ejecutor",
                        help="ZCode: modelo de los agentes del perfil (proveedor/modelo)")
    parser.add_argument("-ModeloEsceptico", "--modelo-esceptico", dest="modelo_esceptico",
                        help="ZCode: modelo con el que juzga el escéptico (proveedor/modelo)")
    parser.add_argument("-Python", "--python", dest="python",
                        help="intérprete de los hooks en ZCode (por defecto, python3 del PATH)")
    args = parser.parse_args(argv)
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    try:
        lineas = desplegar(
            AQUI, anfitrion=args.anfitrion, casa=Path.home(), perfil=args.perfil,
            proyecto=Path(args.proyecto) if args.proyecto else None, sin_hooks=args.sin_hooks,
            modelo_ejecutor=args.modelo_ejecutor, modelo_esceptico=args.modelo_esceptico,
            python=args.python)
    except ValueError as error:
        print(f"HARNESS · {error}", file=sys.stderr)
        return 1
    for linea in lineas:
        print(linea)
    return 0


if __name__ == "__main__":
    sys.exit(main())
