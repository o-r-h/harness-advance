"""Diagnóstico de solo lectura: qué le falta a la instalación o al proyecto, y cómo arreglarlo.

No escribe nada, no corre ningún check del perfil y no importa su código: solo mira
archivos. Cada comprobación devuelve (nivel, qué se vio, remedio). `falla` es algo
que rompe el ciclo; `aviso`, algo que conviene saber.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path

from . import ajustes, anfitrion, contracts, gitdiff, harness, prueba_asistida, state

OK, AVISO, FALLA = "ok", "aviso", "falla"
Linea = tuple[str, str, str]

HOOKS = (("PostToolUse", "check_rules.py"), ("Stop", "gate_phase.py"))
# Solo en Claude Code (registrar_hooks.TABLA): sin ellos el harness funciona, pero que
# nadie edite el estado a mano ni tome una decisión del humano depende del prompt.
GUARDIA, MARCA = ("PreToolUse", "guard_state.py"), ("UserPromptSubmit", "human_mark.py")
SOLO_PROMPT = ("el estado y las decisiones del humano se protegen solo por el prompt")
# También solo en Claude Code. Sin él nada se rompe: la sesión nueva no arranca sabiendo
# dónde quedó el ticket y hay que pedírselo al subcomando `estado`.
ARRANQUE = ("SessionStart", "session_start.py")
SIN_ARRANQUE = ("una sesión nueva no arranca sabiendo dónde quedó el ticket: se le pide "
                "con el subcomando 'estado' del CLI")
PIEZAS = ("hooks/cli.py", "hooks/check_rules.py", "hooks/gate_phase.py",
          "hooks/guard_state.py", "hooks/human_mark.py", "hooks/session_start.py",
          "agents/skeptic.md", "agents/reflector.md", "agents/curador.md",
          "agents/probador.md", "agents/auditor.md", "skills/ticket-loop/SKILL.md",
          "skills/task-planner/SKILL.md", "commands/fase.md", "commands/ticket-abrir.md")
CARPETAS = ("hooks", "agents", "skills", "commands")
# Lo mismo que deja fuera deploy.py (NO_SE_INSTALA): no puede faltar en lo instalado.
# Un .DS_Store de Finder en la fuente no es una pieza.
NO_SE_DESPLIEGA = ("probe_hook.py", ".DS_Store")
DESPLIEGA = ("vuelve a correr el despliegue del harness (deploy.py; con Claude Code en "
             "Windows, deploy.ps1)")


def raiz_global() -> Path:
    """Donde vive el harness instalado: ~/.claude, o harness/ si se corre desde el repo."""
    return Path(__file__).resolve().parents[2]


def _entorno() -> list[Linea]:
    version = ".".join(str(n) for n in sys.version_info[:3])
    lineas = [(OK, f"Python {version}", "") if sys.version_info >= (3, 12) else
              (FALLA, f"Python {version}: el harness necesita 3.12 o más",
               "instala Python 3.12 y deja 'python' apuntando a él")]
    lineas.append((OK, "git está en el PATH", "") if shutil.which("git") else
                  (FALLA, "git no está en el PATH: los checks no ven qué cambió",
                   "instala git o agrégalo al PATH"))
    if os.environ.get("HARNESS_STOP", "").strip().lower() == "off":
        lineas.append((AVISO, "HARNESS_STOP=off: el hook Stop está apagado en esta sesión",
                       "quita la variable cuando termine la emergencia"))
    return lineas


def _instalacion(raiz: Path) -> list[Linea]:
    faltan = [p for p in PIEZAS if not (raiz / p).is_file()]
    if faltan:
        return [(FALLA, f"faltan piezas del harness en {raiz}: {', '.join(faltan)}", DESPLIEGA)]
    return [(OK, f"las piezas del harness están en {raiz}", "")]


def _nuestros(entradas, patron: re.Pattern, con_procesos: bool) -> list[tuple[str | None, str | None]]:
    """(script, intérprete) de cada hook del harness registrado en un evento.

    El script es el argumento que nombra `hooks/<archivo>`; sin comillas no se puede
    saber cuál es y va None. El intérprete solo existe en las entradas de tipo `process`
    de ZCode, donde va aparte del script. Los hooks ajenos no se miran.
    """
    hallados: list[tuple[str | None, str | None]] = []
    for entrada in entradas or []:
        if not isinstance(entrada, dict):
            continue
        for hook in entrada.get("hooks") or []:
            if not isinstance(hook, dict):
                continue
            comando = hook.get("command")
            if con_procesos and hook.get("type") == "process":
                script = next((a for a in hook.get("args") or []
                               if isinstance(a, str) and patron.search(a)), None)
                if script:
                    hallados.append((script, comando if isinstance(comando, str) else None))
            elif isinstance(comando, str) and patron.search(comando):
                entre_comillas = re.search(r'"([^"]+)"', comando)
                hallados.append((entre_comillas.group(1) if entre_comillas else None, None))
    return hallados


def _hooks(settings: Path, anfitrion_: str | None = None) -> list[Linea]:
    """Si los dos hooks del harness están registrados donde este anfitrión los lee."""
    en_zcode = anfitrion_ == anfitrion.ZCODE
    if not settings.is_file():
        return [(AVISO, f"no hay {settings}: no se puede ver si los hooks están registrados",
                 "si el harness está desplegado, " + DESPLIEGA)]
    try:
        datos = json.loads(settings.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        return [(FALLA, f"{settings} no es JSON válido ({error})",
                 "corrígelo a mano o restaura el respaldo que deja el deploy")]
    bloque = datos.get("hooks") if isinstance(datos, dict) else None
    if en_zcode:
        # ZCode trae los hooks apagados: registrados sin `enabled` no corre ninguno.
        if not isinstance(bloque, dict) or bloque.get("enabled") is not True:
            return [(FALLA, f"los hooks están desactivados en {settings}: hace falta "
                             f"\"enabled\": true dentro de \"hooks\"", DESPLIEGA)]
        bloque = bloque.get("events")
    def registrado(evento: str, archivo: str) -> Linea | None:
        """Cómo está ese hook; None si no está registrado."""
        patron = re.compile(r"""hooks[/\\]""" + re.escape(archivo) + r"""(?=$|[\s"'])""")
        propios = _nuestros(bloque.get(evento) if isinstance(bloque, dict) else None,
                            patron, en_zcode)
        if not propios:
            return None
        script, interprete = propios[0]
        if interprete is not None and not shutil.which(interprete):
            return (FALLA, f"el hook {evento} usa el intérprete {interprete}, que no "
                           f"existe", DESPLIEGA)
        if script and not Path(os.path.expandvars(script)).is_file():
            return (FALLA, f"el hook {evento} apunta a {script}, que no existe", DESPLIEGA)
        return (OK, f"hook {evento} registrado ({archivo})", "")

    lineas: list[Linea] = []
    for evento, archivo in HOOKS:
        lineas.append(registrado(evento, archivo) or
                      (FALLA, f"el hook {evento} ({archivo}) no está registrado en "
                              f"{settings}", DESPLIEGA))
    if en_zcode:
        lineas.append((AVISO, f"guardia del estado: en ZCode no se registra, así que "
                              f"{SOLO_PROMPT}",
                       "nada que hacer por ahora: falta capturar el payload de PreToolUse "
                       "en ZCode (docs/hook-payloads.md)"))
        return lineas
    lineas.append(registrado(*ARRANQUE) or
                  (AVISO, f"el hook {ARRANQUE[0]} ({ARRANQUE[1]}) no está registrado: "
                          f"{SIN_ARRANQUE}", DESPLIEGA))
    guardia, marca = registrado(*GUARDIA), registrado(*MARCA)
    lineas.append(guardia or (AVISO, f"el hook {GUARDIA[0]} ({GUARDIA[1]}) no está "
                                     f"registrado: {SOLO_PROMPT}", DESPLIEGA))
    if marca is None and guardia is not None:
        lineas.append((FALLA, f"el hook {MARCA[0]} ({MARCA[1]}) no está registrado y la "
                              f"guardia sí: ninguna decisión del humano (/plan-ok, "
                              f"/fase-ok…) podría correr", DESPLIEGA))
    else:
        lineas.append(marca or (AVISO, f"el hook {MARCA[0]} ({MARCA[1]}) no está "
                                       f"registrado: {SOLO_PROMPT}", DESPLIEGA))
    return lineas


def _sha_bytes(datos: bytes) -> str:
    # Sin distinguir finales de línea: git puede convertirlos al clonar.
    return hashlib.sha256(datos.replace(b"\r\n", b"\n")).hexdigest()


def _sha(archivo: Path) -> str:
    return _sha_bytes(archivo.read_bytes())


def _esperado(relativo: Path, fuente: Path, instalado: Path, anfitrion_: str) -> bytes:
    """Con qué comparar lo instalado: en ZCode, con la fuente tal como se instala allí.

    Los agentes llevan otro frontmatter y los prompts otra ruta del CLI; el modelo que
    fijó el despliegue no se puede saber mirando la fuente, así que se toma del instalado.
    """
    datos = fuente.read_bytes()
    if anfitrion_ != anfitrion.ZCODE or fuente.suffix != ".md":
        return datos
    texto = datos.decode("utf-8").replace("\r\n", "\n")
    try:
        if relativo.parts[0] == "agents":
            actual = instalado.read_text(encoding="utf-8") if instalado.is_file() else ""
            texto = anfitrion.adaptar_agente(texto, modelo=anfitrion.modelo_fijado(actual))
        else:
            texto = anfitrion.adaptar_texto(texto, anfitrion.ZCODE,
                                            anfitrion.interprete_para_textos())
    except (ValueError, UnicodeDecodeError):
        return datos
    return texto.encode("utf-8")


def _contra_la_fuente(raiz: Path, fuente: Path, anfitrion_: str | None = None) -> list[Linea]:
    anfitrion_ = anfitrion_ or anfitrion.actual()
    origen = fuente / "harness"
    if not origen.is_dir():
        return [(FALLA, f"{fuente} no es la carpeta del harness (no tiene harness/)",
                 "pasa en --fuente la carpeta del harness (la que tiene deploy.py)")]
    if origen.resolve() == raiz.resolve():
        return [(OK, "se está corriendo desde la fuente: no hay copia que comparar", "")]
    distintos = []
    for carpeta in CARPETAS:
        for archivo in sorted((origen / carpeta).rglob("*")):
            if (not archivo.is_file() or "__pycache__" in archivo.parts
                    or archivo.name in NO_SE_DESPLIEGA):
                continue
            relativo = archivo.relative_to(origen)
            instalado = raiz / relativo
            if not instalado.is_file():
                distintos.append(f"{relativo.as_posix()} (falta)")
            elif _sha(instalado) != _sha_bytes(_esperado(relativo, archivo, instalado,
                                                          anfitrion_)):
                distintos.append(f"{relativo.as_posix()} (distinto)")
    if not distintos:
        return [(OK, f"lo instalado es igual a la fuente ({fuente})", "")]
    muestra = ", ".join(distintos[:6]) + (f" y {len(distintos) - 6} más"
                                          if len(distintos) > 6 else "")
    return [(AVISO, f"lo instalado no es igual a la fuente: {muestra}",
             DESPLIEGA + "; si editaste a mano lo instalado, el deploy lo pisa")]


def _proyecto(inicio: Path) -> list[Linea]:
    raiz = harness.find_project_root(inicio)
    if raiz is None:
        return [(AVISO, f"{inicio} no está dentro de un proyecto con perfil "
                        f"(.claude/{harness.PROFILE_MARKER})",
                 "despliega el perfil en el proyecto (deploy.py -Proyecto <ruta>), o pasa "
                 "--project")]
    lineas: list[Linea] = [(OK, f"proyecto: {raiz}", "")]
    try:
        reglas = harness.load_rules(raiz)
        if not isinstance(reglas, dict):
            raise ValueError("debe ser un objeto JSON")
    except (OSError, ValueError) as error:
        return lineas + [(FALLA, f".claude/{harness.PROFILE_MARKER} no se puede leer ({error})",
                          "corrige el JSON o vuelve a desplegar el perfil")]
    lineas.append((OK, f"perfil '{reglas.get('perfil', '?')}': rules.json se lee", ""))

    declarados = [c for c in reglas.get("checks_estructurales") or [] if isinstance(c, str)]
    faltan = [c for c in declarados if not (raiz / ".claude" / "checks" / f"{c}.py").is_file()]
    if faltan:
        lineas.append((FALLA, "rules.json declara checks estructurales sin archivo: "
                       + ", ".join(faltan), "agrega .claude/checks/<nombre>.py o quítalos "
                                            "de checks_estructurales"))
    elif declarados:
        lineas.append((OK, f"checks estructurales presentes: {', '.join(declarados)}", ""))

    obligatorios = contracts.checks_obligatorios(reglas)
    _, sin_definir = contracts.resolve_check_names(obligatorios, reglas)
    if sin_definir:
        lineas.append((FALLA, "checks_obligatorios nombra checks o grupos que no existen "
                              "en rules.json: " + ", ".join(sin_definir),
                       "corrige el nombre o quítalo de checks_obligatorios"))
    elif obligatorios:
        lineas.append((OK, f"checks obligatorios en toda fase: {', '.join(obligatorios)}", ""))
    else:
        lineas.append((AVISO, "rules.json no declara checks_obligatorios: qué se verifica "
                              "en cada fase lo decide solo el plan",
                       "lista en checks_obligatorios los checks o grupos que toda fase "
                       "debe correr"))

    try:
        ejemplo = contracts.id_de_ticket(reglas, "<número>")
        lineas.append((OK, f"los tickets se llaman {ejemplo}"
                           + ("" if "prefijo_ticket" in reglas else
                              " (prefijo por omisión: el perfil no declara prefijo_ticket)"),
                       ""))
    except ValueError as error:
        lineas.append((FALLA, str(error), "corrige prefijo_ticket en rules.json"))

    declaradas = reglas.get("rutas_de_verificacion")
    rutas = [r for r in declaradas if isinstance(r, str) and r.strip()] \
        if isinstance(declaradas, list) else []
    if rutas:
        lineas.append((OK, f"rutas de verificación del proyecto: {', '.join(rutas)}", ""))
    else:
        lineas.append((AVISO, "rules.json no declara rutas_de_verificacion: si una fase "
                              "toca los tests del proyecto, nada lo marca",
                       'di dónde están las pruebas, por ejemplo '
                       '"rutas_de_verificacion": ["tests/*"]'))

    if gitdiff.huella_cambio(raiz) is None:
        lineas.append((AVISO, "el proyecto no es un repositorio git usable: los checks no "
                              "ven qué cambió y la evidencia no queda atada al cambio",
                       "inicia git en el proyecto (git init y un primer commit)"))
    else:
        lineas.append((OK, "el proyecto es un repositorio git", ""))
        gitignore = raiz / ".gitignore"
        ignorado = gitignore.is_file() and any(
            linea.strip().rstrip("/") in (".harness", "/.harness")
            for linea in gitdiff.read_text(gitignore).splitlines())
        lineas.append((OK, ".harness/ está en .gitignore", "") if ignorado else
                      (AVISO, ".harness/ no está en .gitignore: el estado del ciclo "
                              "aparecería como cambio", "agrega la línea '.harness/'"))
    return lineas + _prueba_asistida(raiz) + _ajustes(raiz) + _fase_actual(raiz)


def _ajustes(raiz: Path) -> list[Linea]:
    """Los ajustes del proyecto, si los hay: sin archivo vale lo de siempre y no se dice."""
    config, errores = ajustes.estado(raiz)
    if errores:
        return [(FALLA, f"{ajustes.ARCHIVO} inválido, así que no vale ningún ajuste: "
                        f"{'; '.join(errores)}",
                 "vuelve a lo de siempre con /harness-ajustes --restablecer y fíjalos de nuevo")]
    if config is None:
        return []
    lineas: list[Linea] = [(OK, f"ajustes del proyecto: {', '.join(ajustes.cambiados(config))}",
                            "")]
    if config.get("modelos") and anfitrion.actual() == anfitrion.ZCODE:
        lineas.append((AVISO, f"{ajustes.ARCHIVO} fija modelos por rol, y en ZCode cada "
                              f"subagente toma el de su definición: no se aplican",
                       "vuelve a desplegar con el modelo que quieras, o quítalos con "
                       "/harness-ajustes <rol>=defecto"))
    return lineas


def _prueba_asistida(raiz: Path) -> list[Linea]:
    config, errores = prueba_asistida.estado(raiz)
    if errores:
        return [(FALLA, f"{prueba_asistida.ARCHIVO} inválido: {'; '.join(errores)}",
                 "corre /harness-setup")]
    if config is None:
        return [(AVISO, "la prueba asistida no está configurada: todos los pasos del "
                        "guion son del humano", "corre /harness-setup una vez")]
    lineas: list[Linea] = [(OK, "prueba asistida configurada", "")]
    extra = prueba_asistida.prohibidas(config)
    if not extra:
        return lineas
    archivo = prueba_asistida.ruta_agente(raiz)
    texto = archivo.read_text(encoding="utf-8") if archivo.is_file() else None
    remedio = "corre /harness-setup, o abre un ticket: open-ticket lo regenera"
    if texto is None:
        return lineas + [(FALLA, f"hay herramientas prohibidas y falta {archivo}: el "
                                 f"bloqueo no es técnico", remedio)]
    if prueba_asistida.MARCA not in texto:
        bloqueadas = next((l for l in texto.splitlines()
                           if l.startswith("disallowedTools:")), "")
        sin_bloquear = [h for h in extra if h not in bloqueadas]
        return lineas + ([(FALLA, f"{archivo} es propio del proyecto y no bloquea: "
                                  f"{', '.join(sin_bloquear)}",
                           "agrégalas a su disallowedTools")] if sin_bloquear else
                         [(OK, "el probador propio del proyecto bloquea las prohibidas", "")])
    try:
        esperado = prueba_asistida.agente_con_prohibidas(
            prueba_asistida.ruta_generico().read_text(encoding="utf-8"), extra)
    except (OSError, ValueError) as error:
        return lineas + [(AVISO, f"no se pudo comparar el probador del proyecto ({error})",
                          DESPLIEGA)]
    return lineas + ([(OK, "el probador del proyecto bloquea las prohibidas", "")]
                     if texto == esperado else
                     [(AVISO, f"{archivo} quedó distinto del probador genérico", remedio)])


def _fase_actual(raiz: Path) -> list[Linea]:
    try:
        actual = harness.read_current(raiz)
        if not actual or not actual.get("ticket_id"):
            return [(OK, "sin ticket activo", "")]
        if not actual.get("fase_id"):
            return [(OK, f"ticket activo {actual['ticket_id']}, sin fase abierta", "")]
        estado = state.leer_fase(raiz, actual["ticket_id"], actual["fase_id"])
    except (OSError, ValueError, KeyError) as error:
        return [(FALLA, f"el estado en .harness/ no se puede leer ({error})",
                 "no lo edites a mano: revisa qué subcomando falló y repórtalo")]
    if estado is None:
        return [(AVISO, f"current.json apunta a {actual['fase_id']}, que no tiene estado",
                 f"abre la fase con /fase {actual['fase_id']}")]
    errores = contracts.validate_fase_state(estado)
    if errores:
        return [(FALLA, f"fase_state.json de {actual['fase_id']} es inválido: "
                        f"{'; '.join(errores)}", "alguien lo editó a mano: restáuralo")]
    return [(OK, f"{actual['ticket_id']}/{actual['fase_id']}: {estado['estado']}, intento "
                 f"{estado['intento_actual']}/{estado['max_reintentos']}", "")]


def _esceptico() -> list[Linea]:
    """En ZCode el modelo del escéptico sale de su definición: allí se mira si juzga aparte."""
    modelo = anfitrion.modelo_del_esceptico_instalado()
    if modelo and not anfitrion.hereda_en_zcode(modelo):
        return [(OK, f"el escéptico juzga con {modelo} (fijo en su definición)", "")]
    return [(AVISO, "el escéptico hereda el modelo de la sesión: puede juzgar con el mismo "
                    "modelo que ejecutó",
             "vuelve a desplegar con -ModeloEsceptico <proveedor/modelo>")]


def _agentes_del_perfil(proyecto: Path) -> list[Linea]:
    pendientes = anfitrion.desactualizados(proyecto)
    if not pendientes:
        return []
    return [(AVISO, f"agentes del perfil que ZCode no carga o que no siguen a "
                    f"{anfitrion.AGENTES_DEL_PROYECTO[anfitrion.CLAUDE]}: {', '.join(pendientes)}",
             "vuelve a desplegar, o abre un ticket: open-ticket los regenera")]


def revisar(inicio: Path, settings: Path | None = None,
            fuente: Path | None = None) -> list[Linea]:
    anfitrion_ = anfitrion.actual()
    raiz = raiz_global()
    lineas = _entorno() + _instalacion(raiz) + _hooks(
        settings or anfitrion.archivo_de_hooks_en(raiz, anfitrion_), anfitrion_)
    if fuente is not None:
        lineas += _contra_la_fuente(raiz, Path(fuente), anfitrion_)
    if anfitrion_ == anfitrion.ZCODE:
        lineas += _esceptico()
        proyecto = harness.find_project_root(Path(inicio))
        if proyecto is not None:
            lineas += _agentes_del_perfil(proyecto)
    return lineas + _proyecto(Path(inicio))


def render(lineas: list[Linea]) -> str:
    salida = []
    for nivel, texto, remedio in lineas:
        salida.append(f"[{nivel:^5}] {texto}")
        if remedio and nivel != OK:
            salida.append(f"        → {remedio}")
    fallas = sum(1 for nivel, _, _ in lineas if nivel == FALLA)
    avisos = sum(1 for nivel, _, _ in lineas if nivel == AVISO)
    salida.append(f"\n{fallas} falla(s), {avisos} aviso(s).")
    return "\n".join(salida)
