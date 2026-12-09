"""El anfitrión: la herramienta de agentes a la que el harness está cableado.

El núcleo (CLI, contratos, checks) y los prompts no dependen de él. Lo que sí
depende vive aquí, en un solo lugar: dónde se instala el harness, en qué archivo
se registran los hooks, cómo un hook le comunica algo al modelo, de dónde carga
el anfitrión los agentes del proyecto y qué nombres de herramienta entiende.

Hay dos: `claude` (Claude Code) y `zcode` (ZCode). Lo que hace el harness en
Claude Code es lo que siempre hizo; ZCode se le suma sin cambiarlo. El contrato
de cada uno, con los payloads capturados, está en docs/hook-payloads.md.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

CLAUDE = "claude"
ZCODE = "zcode"
ANFITRIONES = (CLAUDE, ZCODE)

# Variable con la que una prueba o un adaptador fija el anfitrión sin instalar nada.
VARIABLE = "HARNESS_ANFITRION"

# La carpeta donde se instala el harness identifica al anfitrión: ~/.claude, ~/.zcode.
CARPETA = {CLAUDE: ".claude", ZCODE: ".zcode"}
NOMBRE = {CLAUDE: "Claude Code", ZCODE: "ZCode"}

# Configuración global donde cada anfitrión lee los hooks: relativa al home, y relativa
# a la carpeta donde se instala el harness, que es desde donde el doctor la busca.
_RELATIVO_A_LA_INSTALACION = {CLAUDE: "settings.json", ZCODE: "cli/config.json"}
ARCHIVO_DE_HOOKS = {a: f"{CARPETA[a]}/{r}" for a, r in _RELATIVO_A_LA_INSTALACION.items()}

# De dónde carga cada anfitrión los agentes del proyecto.
AGENTES_DEL_PROYECTO = {CLAUDE: ".claude/agents", ZCODE: ".zcode/agents"}

# Así escriben los comandos y las skills la invocación del CLI. El despliegue lo
# reemplaza por el del anfitrión; un test vigila que no haya otra forma escrita.
LITERAL_CLI = 'python "$HOME/.claude/hooks/cli.py"'


def actual(este_archivo: str | Path | None = None) -> str:
    """El anfitrión que corre este proceso.

    Manda `HARNESS_ANFITRION`; un valor que no es un anfitrión no cuenta. Si no está,
    manda la carpeta donde está instalado el harness: bajo `~/.zcode` es ZCode. Si no
    se puede saber (el repo fuente, una corrida suelta), es Claude Code, que es como
    se comportaba el harness antes de existir este módulo.
    """
    fijado = os.environ.get(VARIABLE, "").strip().lower()
    if fijado in ANFITRIONES:
        return fijado
    instalado = Path(este_archivo or __file__).resolve().parents[2].name.lower()
    return ZCODE if instalado == CARPETA[ZCODE] else CLAUDE


def _validar(anfitrion: str) -> str:
    if anfitrion not in ANFITRIONES:
        raise ValueError(f"'{anfitrion}' no es un anfitrión: es {CLAUDE} o {ZCODE}")
    return anfitrion


def archivo_de_hooks(anfitrion: str | None = None) -> Path:
    """La configuración global donde el anfitrión lee los hooks."""
    return Path.home() / ARCHIVO_DE_HOOKS[_validar(anfitrion or actual())]


def archivo_de_hooks_en(raiz: str | Path, anfitrion: str | None = None) -> Path:
    """La configuración de hooks dentro de la carpeta donde está instalado el harness."""
    return Path(raiz) / _RELATIVO_A_LA_INSTALACION[_validar(anfitrion or actual())]


def agentes_del_proyecto(anfitrion: str | None = None) -> str:
    """Carpeta, relativa al proyecto, de donde el anfitrión carga sus agentes."""
    return AGENTES_DEL_PROYECTO[_validar(anfitrion or actual())]


def violaciones_por_stderr(anfitrion: str | None = None) -> bool:
    """Si un hook `PostToolUse` le habla al modelo por stderr saliendo con 2.

    Claude Code sí. ZCode no: con exit 2 fija el bloqueo pero descarta el motivo, y
    al modelo solo le llega lo que el hook devuelve en `additionalContext` por stdout.
    """
    return _validar(anfitrion or actual()) == CLAUDE


def stop_no_ve_subagentes(anfitrion: str | None = None) -> bool:
    """Si `Stop` llega sin decir qué subagentes siguen corriendo en segundo plano.

    Claude Code los nombra en `background_tasks`. ZCode no: dispara `Stop` con un
    subagente en vuelo y sin esa clave, así que el gate no puede eximir y tiene que
    avisar al bloquear (docs/hook-payloads.md).
    """
    return _validar(anfitrion or actual()) == ZCODE


def interprete_para_textos() -> str:
    """Con qué nombre escriben los comandos y las skills al intérprete de Python.

    En Windows `python3` abre la tienda de Microsoft; en macOS y Linux no existe
    `python`. Es para el texto de los prompts: los hooks se registran con la ruta
    absoluta del intérprete del despliegue y no dependen del PATH.
    """
    return "python" if os.name == "nt" else "python3"


def invocacion_del_cli(anfitrion: str, interprete: str) -> str:
    """Cómo se invoca el CLI instalado en ese anfitrión, tal como va en los prompts."""
    if _validar(anfitrion) == CLAUDE:
        return LITERAL_CLI
    return f'{interprete} "$HOME/{CARPETA[ZCODE]}/hooks/cli.py"'


def adaptar_texto(texto: str, anfitrion: str, interprete: str) -> str:
    """Un comando o una skill tal como se instala en ese anfitrión.

    Solo cambia la ruta del CLI. El perfil del proyecto (`.claude/rules.json`,
    `.claude/biblioteca/`…) no se mueve: es la fuente para los dos anfitriones.
    """
    if _validar(anfitrion) == CLAUDE:
        return texto
    return texto.replace(LITERAL_CLI, invocacion_del_cli(ZCODE, interprete))


# --- Agentes ---------------------------------------------------------------
# El cuerpo de un agente (el prompt) sirve igual en los dos anfitriones. Lo que
# cambia es el frontmatter, y solo al instalar: el del repo fuente es el de Claude
# Code, y un test vigila que no se edite a mano.

# Herramientas de Claude Code que ZCode no tiene, y con qué se buscan allí.
BUSQUEDA = ("Grep", "Glob")
INEXISTENTES = ("NotebookEdit", "MultiEdit")

ESCEPTICO = "skeptic.md"


def frontmatter(texto: str) -> tuple[list[str], int]:
    """(líneas, índice de la línea que cierra el frontmatter). ValueError si no hay."""
    lineas = texto.splitlines()
    if not lineas or lineas[0].strip() != "---":
        raise ValueError("el agente no empieza con frontmatter")
    try:
        return lineas, lineas.index("---", 1)
    except ValueError:
        raise ValueError("el agente no cierra su frontmatter") from None


def _herramientas_zcode(clave: str, valor: str) -> str:
    nombres = [h.strip() for h in valor.split(",") if h.strip()]
    if clave == "disallowedTools":
        # ApplyPatch es la otra herramienta de ZCode que edita archivos.
        nombres = ["ApplyPatch" if h == "NotebookEdit" else h for h in nombres]
    else:
        buscaba = any(h in BUSQUEDA for h in nombres)
        nombres = [h for h in nombres if h not in BUSQUEDA + INEXISTENTES]
        if buscaba and "Bash" not in nombres:
            nombres.append("Bash")
    return ", ".join(nombres)


def _poner(lineas: list[str], cierre: int, clave: str, valor: str) -> tuple[list[str], int]:
    """Copia con `clave: valor` en el frontmatter; lo agrega si faltaba."""
    nuevas = list(lineas)
    campo = next((i for i in range(1, cierre) if nuevas[i].startswith(clave + ":")), None)
    if campo is None:
        nuevas.insert(cierre, f"{clave}: {valor}")
        cierre += 1
    else:
        nuevas[campo] = f"{clave}: {valor}"
    return nuevas, cierre


def adaptar_agente(texto: str, *, modelo: str | None = None,
                   marca: str | None = None) -> str:
    """El agente tal como lo entiende ZCode.

    Traduce los nombres de herramienta del frontmatter y deja el cuerpo intacto.
    `modelo` reemplaza el `model:` (o lo agrega): en ZCode `sonnet`, `opus` y `haiku`
    significan heredar el de la sesión, así que quien debe correr con un modelo
    concreto lo lleva escrito. `marca` es un comentario justo después del frontmatter.
    """
    lineas, cierre = frontmatter(texto)
    for i in range(1, cierre):
        clave, _, valor = lineas[i].partition(":")
        if clave.strip() in ("tools", "disallowedTools"):
            lineas[i] = f"{clave.strip()}: {_herramientas_zcode(clave.strip(), valor.strip())}"
    if modelo:
        lineas, cierre = _poner(lineas, cierre, "model", modelo)
    if marca:
        lineas[cierre + 1:cierre + 1] = ["", marca]
    return "\n".join(lineas) + "\n"


# --- Modelos ---------------------------------------------------------------
ALIAS_CLAUDE = ("haiku", "sonnet", "opus", "fable")
# Lo que ZCode lee como "el modelo de la sesión" en vez de un modelo.
HEREDAN_EN_ZCODE = ("inherit", "main") + ALIAS_CLAUDE
# `proveedor/modelo`, con el nivel de razonamiento opcional después de `$`.
RE_MODELO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]*/[A-Za-z0-9][A-Za-z0-9._:-]*"
                       r"(\$(low|high|max))?\Z")


def modelo_valido(modelo: str) -> bool:
    return modelo in ALIAS_CLAUDE or bool(RE_MODELO.fullmatch(modelo))


def hereda_en_zcode(modelo: str) -> bool:
    return modelo.strip().lower() in HEREDAN_EN_ZCODE


def familia(modelo: str) -> str:
    """El nombre corto con el que se compara un modelo: `claude-sonnet-5-5[1m]` es
    `sonnet`; `cuenta/GLM-5.4$max` es `glm-5.4`."""
    texto = modelo.strip().lower()
    alias = next((a for a in ALIAS_CLAUDE if a in texto), None)
    if alias:
        return alias
    return texto.split("/", 1)[-1].split("$", 1)[0]


def modelo_del_esceptico_instalado() -> str | None:
    """El `model:` del agente `skeptic` instalado junto a hooks/; None si no hay."""
    ruta = Path(__file__).resolve().parents[2] / "agents" / ESCEPTICO
    try:
        lineas, cierre = frontmatter(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return next((l.split(":", 1)[1].strip() for l in lineas[1:cierre]
                 if l.startswith("model:")), None)


# --- Agentes del proyecto --------------------------------------------------
# Marca de las copias que genera `sincronizar_agentes`. Empieza distinto a la del
# probador (prueba_asistida.MARCA): cada uno solo rehace lo suyo.
MARCA_INICIO = "<!-- Generado por el harness desde .claude/agents/"


def es_generado(texto: str) -> bool:
    return MARCA_INICIO in texto


def modelo_fijado(texto: str) -> str | None:
    """El `model:` de un agente, si fija uno de verdad (no es de los que heredan)."""
    try:
        lineas, cierre = frontmatter(texto)
    except ValueError:
        return None
    modelo = next((l.split(":", 1)[1].strip() for l in lineas[1:cierre]
                   if l.startswith("model:")), None)
    return modelo if modelo and not hereda_en_zcode(modelo) else None


def agente_del_proyecto(texto: str, origen: str, modelo: str | None) -> str:
    """La copia que ZCode carga: el agente adaptado, con su modelo y la marca."""
    return adaptar_agente(texto, modelo=modelo,
                          marca=f"{MARCA_INICIO}{origen}. No lo edites: se regenera. -->")


def sincronizar_agentes(raiz: str | Path, modelo: str | None = None) -> list[str]:
    """Deja en la carpeta que el anfitrión carga los agentes del perfil.

    En Claude Code no hay nada que hacer: carga `.claude/agents/` directamente. En ZCode
    genera `.zcode/agents/<agente>.md` desde cada `.claude/agents/<agente>.md`. La fuente
    no se mueve: una lección que cambia el agente cambia `.claude/`, y la copia la
    rehacen el despliegue y `open-ticket`.

    Un archivo de la carpeta de destino sin la marca es del humano: no se toca y se
    avisa. Una copia generada cuya fuente ya no existe se quita.

    `modelo` es el que fija el despliegue para los agentes del perfil; si no viene, se
    conserva el de la copia anterior.
    """
    raiz = Path(raiz)
    if actual() != ZCODE:
        return []
    fuente = raiz / AGENTES_DEL_PROYECTO[CLAUDE]
    destino = raiz / AGENTES_DEL_PROYECTO[ZCODE]
    mensajes: list[str] = []
    con_fuente: set[str] = set()
    for origen in sorted(fuente.glob("*.md")) if fuente.is_dir() else []:
        con_fuente.add(origen.name)
        copia = destino / origen.name
        actual_texto = copia.read_text(encoding="utf-8") if copia.is_file() else None
        if actual_texto is not None and not es_generado(actual_texto):
            mensajes.append(f"Aviso: {copia} es un agente propio del proyecto y no se toca; "
                            f"la fuente del perfil es {origen}")
            continue
        esperado = agente_del_proyecto(
            origen.read_text(encoding="utf-8"),
            f"{AGENTES_DEL_PROYECTO[CLAUDE]}/{origen.name}",
            modelo or modelo_fijado(actual_texto or ""))
        if esperado == actual_texto:
            continue
        copia.parent.mkdir(parents=True, exist_ok=True)
        copia.write_text(esperado, encoding="utf-8")
        mensajes.append(f"Agente para ZCode: {copia} generado desde {origen}. Vale desde la "
                        f"próxima sesión.")
    for sobrante in sorted(destino.glob("*.md")) if destino.is_dir() else []:
        if sobrante.name in con_fuente or not es_generado(sobrante.read_text(encoding="utf-8")):
            continue
        sobrante.unlink()
        mensajes.append(f"Se quitó {sobrante}: su fuente en {AGENTES_DEL_PROYECTO[CLAUDE]} "
                        f"ya no existe.")
    return mensajes


def desactualizados(raiz: str | Path) -> list[str]:
    """Agentes del perfil cuya copia para ZCode falta o no sigue a su fuente. Solo lee.

    Uno propio del humano en la carpeta de destino no cuenta: ya se avisó al sincronizar.
    """
    raiz = Path(raiz)
    if actual() != ZCODE:
        return []
    fuente = raiz / AGENTES_DEL_PROYECTO[CLAUDE]
    destino = raiz / AGENTES_DEL_PROYECTO[ZCODE]
    pendientes: list[str] = []
    for origen in sorted(fuente.glob("*.md")) if fuente.is_dir() else []:
        copia = destino / origen.name
        actual_texto = copia.read_text(encoding="utf-8") if copia.is_file() else None
        if actual_texto is not None and not es_generado(actual_texto):
            continue
        esperado = agente_del_proyecto(
            origen.read_text(encoding="utf-8"),
            f"{AGENTES_DEL_PROYECTO[CLAUDE]}/{origen.name}",
            modelo_fijado(actual_texto or ""))
        if esperado != actual_texto:
            pendientes.append(origen.name)
    return pendientes
