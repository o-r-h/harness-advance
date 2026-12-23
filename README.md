# IA Harness — versión *harness advance*

Harness de ingeniería para desarrollar con agentes de IA sobre proyectos reales.
Corre de forma nativa en **Claude Code** y en **ZCode**, y su núcleo (CLI, contratos y
checks) es Python puro, así que también se puede usar con otros modelos (ver
[Usarlo con otro modelo](docs/tecnico.md#usarlo-con-otro-modelo-que-no-sea-claude)).

> **Agente = Modelo + Harness.** El modelo razona; el harness convierte ese
> razonamiento en trabajo verificable. Cada vez que el agente comete un error
> repetible, la corrección va al harness (una regla, un check, un hook), no solo
> al prompt.


> **Documentación técnica** (arquitectura, CLI, contratos, perfiles, desarrollo y
> pendientes): [docs/tecnico.md](docs/tecnico.md). Este README es la guía de uso.

---

## Contenido

- [Qué hace](#qué-hace)
- [Qué trae la versión harness advance](#qué-trae-la-versión-harness-advance)
- [El ciclo de un ticket](#el-ciclo-de-un-ticket)
- [Prueba asistida](#prueba-asistida)
  - [Setup del proyecto: `/harness-setup`](#setup-del-proyecto-harness-setup)
  - [Ajustes del proyecto: `/harness-ajustes`](#ajustes-del-proyecto-harness-ajustes)
- [Hallazgos y biblioteca de lecciones](#hallazgos-y-biblioteca-de-lecciones)
  - [El cierre de cada fase](#el-cierre-de-cada-fase)
  - [Versión del agente y de las reglas](#versión-del-agente-y-de-las-reglas)
  - [Curar la biblioteca](#curar-la-biblioteca)
- [Cuánto gasta](#cuánto-gasta)
- [Instalación y despliegue](#instalación-y-despliegue)
- [Uso diario](#uso-diario)
  - [Los comandos de hallazgos, uno por uno](#los-comandos-de-hallazgos-uno-por-uno)
- [Cómo leer el reporte](#cómo-leer-el-reporte)
- [Errores frecuentes](#errores-frecuentes)

---

## Qué hace

Toma un requerimiento (un ticket) y lo lleva hasta código aprobado, en fases, con
verificación escalonada de menor a mayor costo:

<p align="center">
  <img src="./Verificación_escalonada_de_código_IA.png" alt="Descripción" width="90%">
</p>


| Nivel | Quién verifica | Costo | Qué atrapa |
|---|---|---|---|
| 1. Hook en vivo | `check_rules.py`, en cada archivo que el agente guarda | milisegundos | Reglas del stack: sintaxis prohibida, comentarios de auditoría, dependencias nuevas |
| 2. Checks de la fase | `cli.py run-checks` + checks estructurales del perfil | segundos | Lo que exige cruzar archivos, compilar o correr pruebas |
| 3. Escéptico | Subagente `skeptic`, con contexto aislado | caro | Afirmaciones sin evidencia, criterio de éxito no cumplido, regresiones |
| 4. Humano | El desarrollador, con un guion de prueba manual | el más caro | La verificación funcional de punta a punta |

Reglas que lo sostienen:

- **Los contadores y el estado los escribe solo el CLI**, nunca el modelo.
- **El agente escribe JSON y un script lo valida y lo rechaza** si no cumple el contrato.
- **Qué se verifica no lo elige quien es verificado**: los `checks_obligatorios` del
  perfil corren en toda fase, y el plan —que decide el resto, la prueba manual y los
  reintentos— no se ejecuta hasta que lo apruebas con `/plan-ok`. Desde ahí queda
  congelado: si cambia, hay que aprobarlo de nuevo.
- **Lo que es tuyo no lo puede hacer el agente** (Claude Code): un hook no deja
  editar a mano el estado del harness, ni correr una decisión tuya —aprobar el plan,
  dar por buena la prueba, seguir sin verificar, reabrir una fase escalada, decidir
  sobre una lección— si en ese turno no escribiste tú el comando. Cierra el camino
  fácil, no es una caja fuerte.
- **El plan lo revisa alguien que no lo escribió**: un script comprueba que cada
  anclaje `verificado` exista, y el subagente `auditor` lee el requerimiento, el plan
  y el código citado sin el historial del planner, y objeta con evidencia. El ir y
  venir entre los dos tiene tope de 3 rondas; lo que quede sin resolver te llega a ti.
- **La fase no se cierra sin la puerta humana**: el hook `Stop` impide terminar el
  turno con una fase a medio ciclo.
- **Los reintentos tienen límite**: al agotarse, la fase pasa a `escalado` y vuelve al humano,
  que decide si la reabre con `/fase-reabrir`.
- **Un intento no se gasta en lo que un script ya sabe**: antes de entregar, el ejecutor
  ensaya los checks (`run-checks --ensayo`, hasta 3 veces por intento) sin gastar intento.
  Lo que corrige ahí queda guardado y llega al reflector: no costó, pero se aprende de ello.
  Y si el mismo check falla en dos entregas seguidas, el CLI escala la fase sin esperar
  a que se agoten: insistir no lo estaba arreglando.
- **El estado está en disco, no en la conversación**: `/estado` dice el plan, cada fase,
  a quién le toca y el siguiente paso, leyendo solo `.harness/`. En Claude Code una
  sesión nueva lo recibe al arrancar (y también tras `/clear` o una compactación), así
  que puedes cerrar la sesión al terminar una fase y abrir la siguiente en limpio.


## Qué trae la versión harness advance

La versión *harness advance* incorpora ideas de
[Harness²](https://github.com/google-research/harness2) (Google Research), adaptadas
para que **el humano esté en el ciclo**. Allá el aprendizaje es automático; aquí
una lección pasa por el desarrollador antes de afectar a los tickets siguientes.

| Novedad | Qué es |
|---|---|
| **`task-planner` v3** | Skill que planea el ticket en fases ancladas en el código. Emite `plan.md` para el humano y `plan.json` para el harness, y lee la biblioteca de lecciones |
| **Reflector** | Subagente de **solo lectura** que, al cerrar cada fase (aprobada o escalada), propone lecciones reutilizables |
| **Hallazgos con decisión humana** | Cada lección propuesta queda `propuesto` hasta que el desarrollador la aprueba, la edita o la rechaza |
| **Biblioteca** | Las lecciones aprobadas viven en `<proyecto>/.claude/biblioteca/` y se versionan con el proyecto. El planner las lee en el ticket siguiente |
| **"Dónde va cada corrección"** | Una escalera que dice qué pieza del harness corrige cada tipo de fallo (ver [docs/tecnico.md](docs/tecnico.md#dónde-va-cada-corrección)) |
| **Reincidencias y deuda** | El reflector marca cuando un error ya estaba en la biblioteca; el humano marca cuándo construyó la pieza que pedía una lección; `report` cruza ambas cosas |
| **Cierre de fase** | Al aprobar o escalar, el CLI escribe `cierre.md`: qué se encontró y quién lo atrapó, qué cambió entre intentos, qué lecciones quedaron y qué piezas se tocaron |
| **Versión de las piezas** | El agente, `rules.json` y los checks llevan versión en `.claude/piezas.json`. Cada intento anota con cuál corrió, y `report` cruza las versiones con los fallos |
| **Test de referencias** | Falla si un documento del harness nombra una skill, un agente, un subcomando o un comando que no existe |
| **Evidencia es dato** | El escéptico y el reflector no obedecen instrucciones escritas dentro del código o de los archivos que revisan |

Detalle del diseño: `docs/superpowers/plans/harness-advance.md` (origen y decisiones
DA1–DA9) y la spec, decisiones D10–D13 y secciones §6.6, §10 y §10.1.

## El ciclo de un ticket

```mermaid
flowchart TD
    A["/ticket-abrir"] --> P["task-planner: plan.md + plan.json<br/>(lee la biblioteca)"]
    P --> U["auditor: revisa el plan sin el historial del planner<br/>(máx. 3 rondas de corrección)"]
    U --> O["/plan-ok<br/>— el humano aprueba el plan —"]
    O --> F["/fase fase_N"]
    F --> E["Ejecutor del perfil<br/>(el hook PostToolUse valida cada archivo)"]
    E --> C{"run-checks<br/>(anota con qué versión<br/>de las piezas corrió)"}
    C -- "falla" --> E
    C -- "ok" --> S{"Escéptico<br/>(contexto aislado)"}
    S -- "rechaza" --> E
    S -- "aprueba, sin prueba manual" --> X
    S -- "aprueba" --> M["Guion de prueba manual<br/>— el agente se detiene —"]
    M -- "/fase-fallo" --> E
    M -. "el probador ve fallar un paso<br/>(máx. 2 por fase)" .-> E
    M -- "/fase-ok" --> X["Al cerrar una fase:<br/>el CLI escribe cierre.md<br/>reflector → hallazgos.md"]
    E -. "reintentos agotados" .-> Z["escalado → humano"]
    Z --> X
    Z -. "/fase-reabrir" .-> E
    X --> H["/hallazgo-ok · /hallazgo-editar · /hallazgo-no"]
    H --> B[("biblioteca")]
    B -. "ticket siguiente" .-> P
    B --> I["El humano implementa la pieza:<br/>agente · rules.json · check"]
    I --> K["/hallazgo-hecho --pieza<br/>versión nueva en piezas.json"]
    K -. "los intentos siguientes<br/>corren con esa versión" .-> E
    K --> R["report:<br/>fallos por versión del agente"]
```

Cada vuelta por el ejecutor es un **intento**. Un fallo de checks, del escéptico, del
probador o de la prueba manual se guarda en `historial_fallos` con su origen (`check`,
`esceptico`, `probador` o `humano`), y el intento siguiente recibe el historial completo. Las
correcciones que pide el hook en vivo no cuentan como intento: son autocorrección.

El ciclo tiene dos vueltas de aprendizaje. La corta es la biblioteca: una lección
aprobada la lee el planner en el ticket siguiente, como hipótesis. La larga es la
pieza: cuando implementas lo que la lección pedía y lo marcas con `/hallazgo-hecho`,
el cambio deja de depender de que alguien la recuerde, y el reporte dice si sirvió.

## Prueba asistida

El guion de prueba manual marca cada paso con `quien`: `agente` o `humano`. Antes de
que te toque, el subagente `probador` corre los pasos `agente` con el navegador
automatizado de la sesión y consultas de solo lectura, y deja `prueba_asistida.md` y
`evidencia/` (capturas, consultas antes y después) en el intento. **No da el
veredicto**: lo das tú con `/fase-ok` o `/fase-fallo`, después de revisar la
evidencia y de correr los pasos `humano`. Un paso que el probador marque `simulado` o
`no ejecutado` no cuenta como pasado.

**Lo que el probador ve fallar no espera por ti.** Si un paso `agente` falla, la fase
vuelve a corrección con ese fallo anotado (origen `probador`: el paso, lo esperado y lo
que se vio), igual que cuando falla un check o rechaza el escéptico. Esa devolución no
gasta un intento del plan, y tiene tope propio: 2 por fase. A la tercera, la falla te
llega marcada y decides tú, para que un probador que falla sin motivo no deje la fase
dando vueltas. Aprobar sigue siendo solo tuyo.

Son `humano` los que exigen login, pagar o cobrar, algo que hace el navegador y no la
página (reabrir una pestaña cerrada), o comparar contra el mockup. El probador no
teclea credenciales: si cae en un login, se detiene, entras tú en esa ventana y se le
vuelve a invocar.

### Ajustes del proyecto: `/harness-ajustes`

Los topes del ciclo y el modelo de cada subagente tienen un valor de fábrica, y cada
proyecto puede fijar el suyo. `/harness-ajustes` a secas muestra los vigentes;
`/harness-ajustes clave=valor ...` los cambia, y quedan en
`<proyecto>/.claude/ajustes.json`.

| Ajuste | De fábrica | Qué es |
|---|---|---|
| `ensayos` | 3 | Veces que el ejecutor corre los checks sin entregar, por intento (1 a 10) |
| `devoluciones_probador` | 2 | Veces que el probador devuelve una fase a corrección; `0` = nunca, todo te llega a ti (0 a 5) |
| `rondas_auditoria` | 3 | Idas y vueltas entre el auditor y el planner antes de que el plan te llegue con lo que quede (1 a 5) |
| `auditor`, `esceptico`, `probador`, `reflector`, `curador` | el de su definición | Modelo con el que corre ese subagente: `haiku`, `sonnet`, `opus`, `fable` o `proveedor/modelo` |

Por ejemplo: `/harness-ajustes ensayos=5 esceptico=opus`. `clave=defecto` quita un
ajuste y `--restablecer` los quita todos.

- **No se preguntan al abrir la sesión.** Son perillas de la verificación: con qué
  modelo se juzga y cuántas veces se reintenta. Para que una fase se pueda comparar
  con otra tienen que quedar escritos y cambiar solo cuando tú lo decides.
- **Los cambias tú, no el agente.** El agente solo puede pasar al CLI los valores que
  tecleaste en ese turno: no puede subirse sus propios topes, ni editar el archivo.
- **Sin fijar el modelo del escéptico**, sigue juzgando con otro modelo que el que
  ejecutó. Si lo fijas, es tu decisión: el harness avisa si coincide con el ejecutor.
- **El modelo del ejecutor no va aquí.** Es un agente del perfil: se cambia en el
  `model:` de su `.md`, en la carpeta de agentes del proyecto.
- **En ZCode los modelos por rol no se aplican desde aquí**: allí cada subagente toma
  el modelo de su definición, que se fija al desplegar. Los topes sí valen.
- **El esfuerzo de razonamiento no es un ajuste aparte.** Con `proveedor/modelo` va en
  el propio nombre (`...$high`); con los alias de Claude el harness no lo fija.

### Setup del proyecto: `/harness-setup`

El harness no conoce ningún navegador ni ninguna base: eso lo decide cada proyecto,
una vez, con `/harness-setup`. El agente revisa qué herramientas tiene la sesión, te
pregunta cuál es el navegador, cuál es la base, en qué ambiente consulta y qué
herramientas de la base quedan prohibidas (las que cambian de ambiente o escriben), y
lo guarda en `<proyecto>/.claude/prueba_asistida.json`. `/ticket-abrir` avisa si
falta, sin bloquear.

- **Sin navegador** (por ejemplo, una API sin pantalla) el probador corre igual los
  pasos de consulta o de API, y marca `no ejecutado` los que necesiten navegador.
  Sin navegador ni base, todos los pasos quedan para ti.
- **No instala nada ni pide credenciales.** Conectar el navegador o la base (su
  versión, su configuración, su login) es tuyo; el setup solo registra lo que ya hay.
- **Las prohibidas son un bloqueo técnico**: el setup genera un `probador.md` en la
  carpeta de agentes del proyecto (`.claude/agents/` en Claude Code, `.zcode/agents/`
  en ZCode), con esas herramientas en `disallowedTools`. Vale desde la próxima sesión,
  y volver a desplegar no lo quita.
- Ningún perfil trae ese archivo, así que volver a desplegar no lo pisa.

Un navegador que sirve: el MCP de Playwright (`@playwright/mcp`), con versión fija y
un `--output-dir` propio. Ojo con dos cosas que se vieron en uso real: si el sitio
guarda la sesión en una cookie de sesión, el perfil persistente del navegador no la
conserva y hay que entrar en cada corrida; y las capturas que el servidor guarda por
su cuenta van a su `--output-dir`, no a `evidencia/`.


## Hallazgos y biblioteca de lecciones

### Cómo nace un hallazgo

1. La fase se cierra (aprobada o escalada).
2. El **reflector** recibe, en contexto aislado, la fase del plan, el
   `historial_fallos`, el `checks.json` y el `veredicto.json` de cada intento, el
   resultado de la prueba manual y el `INDEX.md` de la biblioteca. No recibe la
   conversación del ejecutor.
3. Propone cero o más hallazgos. **No proponer nada es una respuesta válida.**
4. `cli.py record-hallazgos` valida la propuesta y escribe `hallazgos.json` y
   `hallazgos.md` en la carpeta de la fase. Todos quedan en estado `propuesto`.

Cada hallazgo tiene:

| Campo | Significado |
|---|---|
| `senal` | En qué situación aplica (la forma del caso, no los datos de este ticket) |
| `leccion` | Qué hacer, nombrando la pieza del harness |
| `evidencia` | Los intentos, checks u observaciones en que se apoya |
| `confianza` | `alta`, `media` o `baja` |
| `dimension` | `proceso` (cómo trabaja el agente) o `dominio` (lo que sabe alguien que domina el proyecto) |
| `componente` | Dónde va la corrección: `regla`, `check`, `skill`, `hook` o `agente` (ver [dónde va cada corrección](docs/tecnico.md#dónde-va-cada-corrección)) |
| `reincide` | Opcional. La referencia de una lección aprobada que ya debía evitar este error |


### Tu decisión

`hallazgos.md` muestra cada hallazgo con su referencia completa `TICKET/fase_N/hN`:

```text
/hallazgo-ok ISR-110722/fase_1/h1
/hallazgo-editar ISR-110722/fase_1/h2 "lección corregida"
/hallazgo-no ISR-110722/fase_1/h3 "motivo"
/hallazgo "una lección mía"        ← entra aprobada, con origen humano
```

- **Nada entra a la biblioteca sin tu decisión.**
- **Los pendientes no bloquean** la fase ni el ticket. `/ticket-abrir` y
  `cli.py hallazgos-pendientes` te los recuerdan.
- **Los rechazados se guardan con su motivo**, para que el reflector no los vuelva a proponer.
- Usa siempre la referencia completa para un hallazgo de otra fase u otro ticket.
  Un `h1` suelto solo vale para la fase activa.
- El detalle de cada comando, con ejemplos y errores, está en
  [Los comandos de hallazgos, uno por uno](#los-comandos-de-hallazgos-uno-por-uno).

### La biblioteca

```
<proyecto>/.claude/biblioteca/
├── INDEX.md                          derivado: se reconstruye desde las entradas
├── entradas/ISR-110722-fase_1-h1.md  lecciones aprobadas
├── rechazados/ISR-110722-fase_1-h3.md
├── retiradas/ISR-110722-fase_2-h1.md lecciones que salieron por una curación
└── curacion-rechazada.md             curaciones que rechazaste
```

- **Versiónala con el proyecto**: haz commit de `.claude/biblioteca/` después de
  aprobar hallazgos, para que el equipo la reciba.
- El despliegue (`deploy.py` o `deploy.ps1`) nunca la pisa: copia el perfil sin borrar
  y ningún perfil trae una carpeta `biblioteca/` (lo vigila un test).
- Si `INDEX.md` queda en conflicto en un merge, corre
  `cli.py reconstruir-biblioteca`: el índice se genera de nuevo a partir de las entradas.
- **Para el planner, una lección es una hipótesis**: si la usa, la ancla como
  `por_confirmar` y la verifica en el código.


### Reincidencias y lecciones implementadas

Dos marcas cuentan qué pasa con una lección después de aprobarla:

- **Reincidencia.** Si en otra fase el agente repite un error que una lección aprobada
  ya debía evitar, el reflector lo propone con `reincide` apuntando a esa lección y
  `hallazgos.md` lo muestra como `reincide en <ref>`. Al aprobarlo con `/hallazgo-ok`
  o `/hallazgo-editar` **no nace una entrada nueva**: la original suma una línea
  `falló` con la fecha, el ticket y si la lección tenía pieza en ese momento. Si el
  reflector se equivocó, `--nueva` o `--reincide <ref>` lo corrigen (ver
  [los comandos](#los-comandos-de-hallazgos-uno-por-uno)). Rechazarlo funciona como siempre.
- **Implementada.** Cuando construyes la pieza que pedía la lección, `/hallazgo-hecho`
  la marca. Desde entonces una nueva falla cuenta como "falló estando implementada".
  Si le dices qué archivo cambiaste, registra además su versión nueva (ver
  [Versión del agente y de las reglas](#versión-del-agente-y-de-las-reglas)).

### El cierre de cada fase

Cuando una fase queda aprobada o escala, el CLI escribe
`.harness/tickets/<ticket>/<fase>/cierre.md`: una hoja con lo que pasó, sin tener que
abrir cada archivo de estado.

- **Encontrado:** cada fallo, en qué intento y quién lo atrapó: los checks (con su
  id), el escéptico (con su modelo) o tú en la prueba manual (con el paso). Y aparte,
  lo que el ejecutor atrapó ensayando y corrigió antes de entregar: no gastó intento,
  pero el reflector lo recibe igual, para que una entrega limpia no borre el error.
- **Corregido:** qué archivos cambiaron entre un intento y el siguiente.
- **Aprendido:** los hallazgos de la fase, su estado y si su pieza ya existe.
- **Piezas:** con qué versión del agente y de las reglas corrió, y qué versiones
  nuevas dejaron las lecciones de esta fase.

La hoja se rearma sola cada vez que resuelves un hallazgo de la fase. No se edita: es
derivada. Para verla o rearmarla a mano:

> **El CLI en los ejemplos.** ZCode (macOS y Linux): `python3 "$HOME/.zcode/hooks/cli.py"`.
> Claude Code en Windows: `python "$HOME\.claude\hooks\cli.py"`. Los bloques de abajo
> muestran la forma de ZCode; en Windows cambia el intérprete y la ruta.

```bash
python3 "$HOME/.zcode/hooks/cli.py" cierre [--ticket ISR-110722 --fase fase_1]
```

### Versión del agente y de las reglas

Una lección se implementa cambiando una pieza: el `.md` del agente, `rules.json` o un
check. El harness lleva la cuenta de esas versiones para que puedas responder si el
cambio sirvió.

- Al implementar una lección, nombra el archivo que cambiaste:
  `/hallazgo-hecho ISR-110722/fase_1/h2 "regla de cabecera" --pieza .claude/agents/agent-api.md`.
  La pieza pasa a `v2` (o la que toque) y la lección queda anotada como su motivo.
- Para un cambio que no viene de una lección:
  `cli.py registrar-pieza --pieza .claude/rules.json --nota "qué cambió"`.
- Cada intento guarda con qué versión corrió. Si editas una pieza y no la registras
  no se pierde nada: sale como `v2 + cambios sin registrar`.

El registro vive en `.claude/piezas.json`; haz commit de él junto con la pieza. El
[reporte](#cómo-leer-el-reporte) cruza las versiones con los fallos. Detalle en
[docs/tecnico.md](docs/tecnico.md#versión-de-las-piezas).

`INDEX.md` muestra las marcas junto a cada lección, por ejemplo
`(implementada 02-11-2026) (falló 2×)`. El planner y el reflector lo leen: una lección
que ya falló pesa más al planear, y el reflector sabe cuáles tienen pieza. El
[reporte](#cómo-leer-el-reporte) las cruza. Detalle de las líneas en
[docs/tecnico.md](docs/tecnico.md#líneas-de-una-entrada-de-la-biblioteca).


### Curar la biblioteca

La biblioteca solo crece con cada fase, y el planner la lee entera en cada ticket.
Con el tiempo se juntan lecciones que dicen lo mismo, otras que contradicen una regla
del perfil y otras que hablan de código que ya no existe. `/biblioteca-curar` corre
un **curador** (solo lectura, como el reflector) que propone dos tipos de acción:

- **Fusionar** lecciones que dicen lo mismo en una sola, que conserva las fallas de
  todas.
- **Retirar** una lección que ya no vale, con el motivo.

Cada acción la decides tú con `/curacion-ok cN`, `/curacion-editar cN ...` o
`/curacion-no cN "<motivo>"`. **Nada se borra:** lo retirado pasa a `retiradas/` con
su motivo y sus fallas, `INDEX.md` lo lista en "Retiradas — no aplicar", y una
referencia vieja a una lección fusionada te dice cuál usar. Tus rechazos quedan en
`curacion-rechazada.md`, que se versiona, para que el curador no los vuelva a
proponer en ningún clon.

**Cuándo correrla:** cuando el [reporte](#cómo-leer-el-reporte) lo sugiere en su
sección Curación, o cuando la biblioteca creció varios tickets sin revisarse. No hace
falta un ticket abierto, pero una lección que ancla el ticket en curso no se toca hasta
que todas sus fases estén aprobadas.

**Cómo decidir:** las señales (`cli.py senales-biblioteca`) son pistas, no motivos.
`usos` cuenta los planes de **tu** clon, así que "sin uso" no basta para retirar; una
ruta ausente puede ser un archivo generado que git no rastrea, o algo que no es una
ruta (un endpoint).


## Cuánto gasta

El harness anota cuánto tiempo y cuántos tokens lleva cada ticket y cada fase, con su
modelo y esfuerzo. Lo ves al cerrar una fase y, cuando quieras, con `/consumo`:

| Comando | Qué muestra |
|---|---|
| `/consumo` | Todo el proyecto, por ticket, papel y modelo |
| `/consumo ISR-6` | Ese ticket, tramo por tramo |
| `/consumo desde=01-12-2026 hasta=31-12-2026` | Lo gastado en ese periodo |

Los tokens salen hoy solo de Claude Code; en ZCode se mide el tiempo. Detalle y precios
opcionales: [Registro de consumo](docs/tecnico.md#registro-de-consumo).

## Instalación y despliegue

Requisitos: Python 3.12 (solo stdlib) y Git. El despliegue es `deploy.py` y corre en
cualquier sistema; `deploy.ps1` sigue siendo el de siempre para Claude Code en Windows.

| | Claude Code | ZCode |
|---|---|---|
| Se instala en | `~/.claude/` | `~/.zcode/` |
| Hooks registrados en | `~/.claude/settings.json` | `~/.zcode/cli/config.json` |
| Dónde está el CLI | `python "$HOME/.claude/hooks/cli.py"` | `python3 "$HOME/.zcode/hooks/cli.py"` en macOS y Linux (`python` en Windows) |
| Modelo del escéptico | se pasa al invocarlo | se fija al desplegar, con `-ModeloEsceptico` |
| Subagentes en segundo plano | el hook `Stop` los ve y no bloquea mientras corren | el hook `Stop` no los ve: bloquea una vez por turno mientras espera a uno |

**`<proyecto>/.claude/` es lo mismo en los dos anfitriones.** El perfil (`rules.json`,
`agents/`, `checks/`) y la biblioteca de lecciones viven ahí y se versionan con el
proyecto. ZCode carga los agentes del proyecto desde otra carpeta: el despliegue le
deja una copia adaptada en `<proyecto>/.zcode/agents/`. No la edites a mano, se
regenera desde `.claude/agents/`, que es donde se edita un agente.

1. **Desplegar** el harness genérico y el perfil del proyecto.

   Claude Code en Windows:

   ```powershell
   .\deploy.ps1 -Proyecto "C:\ruta\al\proyecto" -Perfil <perfil>
   ```

   ZCode, en macOS o Linux (sin `-Proyecto` instala solo el harness):

   ```bash
   python3 deploy.py -Anfitrion zcode -ModeloEsceptico <cuenta/modelo>
   python3 deploy.py -Anfitrion zcode -Proyecto ~/proyectos/mi-api -Perfil <perfil> \
     -ModeloEjecutor <cuenta/modelo> -ModeloEsceptico <cuenta/otro-modelo>
   ```

   `-ModeloEjecutor` es el modelo del agente ejecutor del perfil y `-ModeloEsceptico`
   el que juzga. Que no sea el mismo: quien juzga no debe compartir los puntos ciegos
   de quien hizo el trabajo.

   Copia `harness/{hooks,agents,skills,commands}` a `~/.claude/` o a `~/.zcode/`, y
   `profiles/<perfil>/` a `<proyecto>/.claude/`. También agrega `.harness/` al
   `.gitignore` del proyecto. Para ZCode además reescribe en los comandos y las skills
   la ruta del CLI y adapta los agentes (nombres de herramienta y modelo).

   Además registra los hooks en la configuración del anfitrión: `check_rules.py` y
   `gate_phase.py` en los dos, y en Claude Code también `guard_state.py` y
   `human_mark.py` (la guardia del estado y de tus decisiones) y `session_start.py`
   (el estado del ticket al arrancar la sesión). Dice qué hizo con cada uno. Solo
   agrega lo que falta: no
   toca tus otros hooks ni el resto del archivo, y si lo modifica deja antes un respaldo
   (`settings.json.bak-dd-mm-aaaa-HHMMSS`; en ZCode, `config.json.bak-…`). Si el archivo
   no es un JSON válido, no lo toca y el despliegue falla. En ZCode deja además
   `hooks.enabled` en `true`: los hooks vienen apagados de fábrica.

   Con `-SinHooks` no toca la configuración: imprime el bloque con tus rutas para que lo
   fusiones a mano.

2. **Abrir una sesión nueva** en el proyecto, en Claude Code o en ZCode. Las sesiones
   que ya estaban abiertas no cargan los agentes, los comandos ni los hooks nuevos.

Perfiles incluidos en este repo: `crud-api` (ejercicio de una API CRUD de notas,
.NET 10 + EF Core + SQLite, con build y pruebas vía `dotnet_build`) y `lonja` (un juego
de cartas en Python sin dependencias, hecho para probar el harness: ver
[docs/pruebas/lonja](docs/pruebas/lonja/plan.md)). Adoptar otro
proyecto es crearle su perfil:
ver [Crear el perfil de un proyecto nuevo](docs/tecnico.md#crear-el-perfil-de-un-proyecto-nuevo).


## Uso diario

| Comando | Cuándo |
|---|---|
| `/harness-setup` | Una vez por proyecto: qué navegador y qué base usa el probador (ver [Prueba asistida](#prueba-asistida)) |
| `/harness-ajustes [clave=valor ...]` | Ver o cambiar los topes del ciclo y el modelo de cada subagente en este proyecto (ver [Ajustes del proyecto](#ajustes-del-proyecto-harness-ajustes)) |
| `/harness-doctor` | Revisa, sin cambiar nada, si el harness y el proyecto están bien instalados: Python, git, hooks registrados, perfil, checks declarados, prueba asistida y la fase activa. Cada falla trae su remedio |
| `/ticket-abrir <requerimiento o ruta .md>` | Empezar un ticket: pide número, desarrollador y fecha, y genera el plan |
| `/plan-ok [sin-auditar <motivo>]` | Aprobar el plan del ticket, después de leer `plan.md` y el resumen que muestra el agente (por fase: checks, prueba manual y reintentos, con aviso de las fases que se cierran sin humano o sin checks, y las objeciones del auditor que sigan sin resolver). Sin esto no se abre ninguna fase. Si el plan cambia después, hay que aprobarlo de nuevo. `sin-auditar <motivo>` aprueba un plan que el auditor no revisó; lo decides solo tú |
| `/fase fase_N` | Correr el ciclo completo de una fase; termina en el guion de prueba manual |
| `/estado` | Ver dónde quedó el ticket activo: el plan, cada fase con su estado e intento, a quién le toca y el siguiente paso. Solo lee. Sirve al volver de un descanso o al abrir una sesión nueva; al cerrar una fase conviene abrir la siguiente en una sesión nueva (o tras `/clear`), y esto es lo que la pone al día |
| `/fase-pausa ["<motivo>"]` | Pausar la fase activa para conversar de otra cosa o cerrar el día. Se retoma con `/fase fase_N` sin gastar intento. Si entretanto abriste otro ticket, reábrelo primero con el mismo id y los datos de su `ticket_context.json`, sin replanificar |
| `/fase-ok` | La prueba manual pasó. Cierra la fase y llama al reflector |
| `/fase-sin-verificar <motivo>` | `run-checks` salió con 3 porque un check no pudo correr, y decides seguir sin esa verificación. El motivo queda en `checks.json` y el escéptico lo lee |
| `/fase-reabrir [fase_N] "<qué cambia>" [--intentos N]` | Reabrir una fase que quedó `escalado`. Le da un intento más (o los que digas) y anota tu indicación, que es de donde arranca ese intento; el historial de fallos se conserva. Es la única salida de `escalado` y el agente no puede correrla por su cuenta. Si corregiste algo a mano, úsalo igual: el intento nuevo pasa por los checks, el escéptico y tu prueba |
| `/fase-fallo <paso> "<qué pasó>"` | La prueba manual falló en ese paso; arranca el intento siguiente |
| `/hallazgo-ok <ref>` | Aprobar un hallazgo |
| `/hallazgo-editar <ref> "<lección>"` | Corregir y aprobar un hallazgo |
| `/hallazgo-no <ref> "<motivo>"` | Rechazar un hallazgo |
| `/hallazgo "<lección>"` | Agregar una lección propia (entra aprobada) |
| `/hallazgo-hecho <ref> "<nota>"` | Avisar que ya construiste la pieza que pedía una lección aprobada |
| `/biblioteca-curar` | Correr el curador sobre la biblioteca (ver [Curar la biblioteca](#curar-la-biblioteca)) |
| `/curacion-ok <cN>` | Aplicar una acción de curación |
| `/curacion-editar <cN> [--texto] [--senal] [--quitar <ref>] [--motivo]` | Corregir y aplicar una acción de curación |
| `/curacion-no <cN> "<motivo>"` | Rechazar una acción de curación |

El orquestador es la skill `ticket-loop`, que los comandos invocan. Si la sesión se
corta, se retoma desde el estado en `.harness/`: el CLI y el hook `Stop` saben en qué
estado quedó cada fase.

Para emergencias, si el hook `Stop` te atrapa y no hay otra salida, ábrelo apagado:
`$env:HARNESS_STOP="off"; claude`. Solo se lee al abrir la sesión, y apaga el hook
por completo mientras dure. En ZCode: `/fase-pausa`, que deja la fase sin bloquear, o
`hooks.enabled` en `false` en `~/.zcode/cli/config.json` y una sesión nueva.
(`HARNESS_STOP=off` no está verificado allí: abierto desde el Dock, la app puede no
heredar el entorno de la terminal.)

### Los comandos de hallazgos, uno por uno

Los cinco comandos de hallazgos son atajos de `cli.py`. El agente solo extrae los argumentos y
corre el CLI, que es el único que escribe estado: `hallazgos.json`, `hallazgos.md` y
la biblioteca. Si falta un argumento obligatorio, el agente lo pide antes de correr
nada. Si el CLI falla, muestra el error tal cual.

**Cómo nombrar un hallazgo (`<ref>`).** Usa la referencia completa `TICKET/fase_N/hN`,
tal como la imprimen `hallazgos.md` y `cli.py hallazgos-pendientes`. Un id suelto
(`h1`) solo vale para la fase activa de `current.json`. El agente nunca completa la
referencia por su cuenta.

Al cerrar una fase, `hallazgos.md` termina con las tres respuestas posibles de cada
hallazgo propuesto, listas para copiar:

```text
Responder por cada hallazgo propuesto:
- Aprobar → `/hallazgo-ok ISR-110722/fase_1/h1`
- Corregir y aprobar → `/hallazgo-editar ISR-110722/fase_1/h1 "<lección corregida>"`
- Rechazar → `/hallazgo-no ISR-110722/fase_1/h1 "<motivo>"`
```

#### `/hallazgo-ok <ref>`

Aprueba la lección tal como la propuso el reflector.

- **Ejemplo:** `/hallazgo-ok ISR-110722/fase_1/h1`
- **Corre:** `cli.py resolver-hallazgo --decision ok --id ISR-110722/fase_1/h1`
- **Efecto:**
  - El hallazgo pasa a `aprobado`.
  - Se escribe `.claude/biblioteca/entradas/ISR-110722-fase_1-h1.md`.
  - Se reconstruye `INDEX.md`.
- **Salida:** `Hallazgo ISR-110722/fase_1/h1 aprobado: <ruta de la entrada>`
- **Si es una reincidencia** (el hallazgo trae `reincide en <ref>` en `hallazgos.md`):
  no se crea entrada; se agrega una línea `falló` a la lección original. La salida es
  `Hallazgo <ref> aprobado como reincidencia de <ref original>: <ruta de la entrada original>`.
- **Si el reflector se equivocó**, dos opciones que se pasan tal cual al CLI:
  - `--nueva`: no es reincidencia; ignora la marca y crea una entrada nueva.
    Ejemplo: `/hallazgo-ok ISR-110722/fase_1/h4 --nueva`
  - `--reincide <ref>`: sí es reincidencia, de esa otra lección (la haya marcado o no
    el reflector). Ejemplo: `/hallazgo-ok ISR-110722/fase_1/h4 --reincide ISR-110501/fase_2/h1`
  - Solo valen al aprobar, no juntas, y la lección tiene que estar **aprobada**.

#### `/hallazgo-editar <ref> "<lección corregida>"`

Aprueba el hallazgo con tu propia redacción. Úsalo cuando la señal es buena pero la
lección está mal dicha, es demasiado amplia o es demasiado específica.

- **Ejemplo:**
  `/hallazgo-editar ISR-110722/fase_1/h2 "Antes de cambiar la firma de un método, buscar todos sus llamadores"`
- **Corre:** `cli.py resolver-hallazgo --decision editar --id ISR-110722/fase_1/h2 --texto "..."`
- **Efecto:**
  - El hallazgo pasa a `aprobado` con tu texto en `lección`.
  - La propuesta del reflector se conserva en `lección original`, así queda visible
    qué corregiste.
  - La entrada va a `entradas/`.
- **Opciones:** admite `--nueva` y `--reincide <ref>`, igual que `/hallazgo-ok`.

#### `/hallazgo-no <ref> "<motivo>"`

Rechaza el hallazgo. El motivo es obligatorio porque el reflector lo lee, y así no
vuelve a proponer lo mismo.

- **Ejemplo:**
  `/hallazgo-no ISR-110722/fase_1/h3 "Fue un caso puntual del ticket, no un patrón"`
- **Corre:** `cli.py resolver-hallazgo --decision no --id ISR-110722/fase_1/h3 --motivo "..."`
- **Efecto:**
  - El hallazgo pasa a `rechazado`.
  - La entrada va a `rechazados/`.
  - Aparece en `INDEX.md` bajo "Rechazadas — no volver a proponer".

#### `/hallazgo "<lección>"`

Agrega una lección que viste tú y que ningún agente vio. Entra **ya aprobada**, con
`origen: humano`, y se cuelga de la fase activa con el siguiente id libre (`hN`).

- **Ejemplo:** `/hallazgo "En este proyecto los textos visibles van en el archivo de recursos, nunca en el código"`
- **Opcional:** indica la dimensión (`proceso` o `dominio`) y la pieza del harness que
  la corrige (`regla`, `check`, `skill`, `hook` o `agente`), y el agente los pasa al
  CLI. Por ejemplo:
  `/hallazgo "..." — dimensión dominio, componente regla`
- **Corre:** `cli.py hallazgo --texto "..." [--dimension ...] [--componente ...] [--ticket ... --fase ...]`
- **Entre tickets** (sin fase activa), di de qué fase es:
  `/hallazgo "..." — ticket ISR-110722, fase fase_2`, y el agente pasa
  `--ticket ISR-110722 --fase fase_2`. La fase tiene que haberse abierto alguna vez.

#### `/hallazgo-hecho <ref> "<nota>"`

Avisa que ya construiste la pieza del harness que pedía una lección aprobada: la
regla, el check, la skill, el hook o el texto del agente. Úsalo después de hacer la
pieza, no antes: el reporte distingue las lecciones con pieza de las que siguen siendo
deuda.

- **Ejemplo:**
  `/hallazgo-hecho ISR-110722/fase_1/h2 "regla no_firma_sin_llamadores en rules.json, commit 4f2a9c1"`
- **Corre:** `cli.py hallazgo-hecho --id ISR-110722/fase_1/h2 --nota "..."`
- **Efecto:** escribe en la entrada `- **implementada**: <fecha> · <nota>` y `INDEX.md`
  pasa a mostrar `(implementada <fecha>)`. Las líneas `falló` anteriores se conservan.
- **Salida:** `Lección <ref> implementada: <fecha> · <nota>`. Si ya estaba marcada, una
  segunda línea dice la marca que reemplazó.
- **Requisitos:** la referencia completa (un `h1` suelto no vale), una nota (di qué
  hiciste: un commit, un archivo) y una lección **aprobada**.
- **Con `--pieza <ruta>`** (repetible): registra la versión nueva de ese archivo con la
  lección como motivo, agrega `· <ruta> vN` a la nota e imprime
  `Pieza registrada: <ruta> vN (huella …)`. Si la ruta no es un archivo del proyecto,
  no marca nada.

Para ver todo lo que queda por decidir, en todos los tickets:

```bash
python3 "$HOME/.zcode/hooks/cli.py" hallazgos-pendientes
```

Después de aprobar o rechazar, haz commit de `.claude/biblioteca/` en el proyecto.

## Cómo leer el reporte

```bash
python3 "$HOME/.zcode/hooks/cli.py" report [--project <ruta>] [--json]
```

Solo lee: no escribe nada en el proyecto. Mira `.harness/tickets/` y
`.claude/biblioteca/`. Con `--json` imprime los mismos datos crudos, para otra
herramienta. Un proyecto sin datos no da error: cada sección dice `Sin datos todavía.`
Un archivo ilegible o mal formado no detiene el reporte: se nombra al final, en
"Archivos que no se pudieron leer", y sigue.

Las secciones van de lo que más dice sobre si el harness aprende a lo que menos.
Léelas en ese orden.

**Resumen.** Los contadores: tickets, fases, fases escaladas, lecciones aprobadas,
implementadas, las que fallaron estando implementadas y las que volvieron sin pieza.
Ojo: *volvieron sin pieza* es **histórico**. Cuenta las veces que una lección volvió a
fallar cuando no tenía pieza (una por reincidencia), aunque luego hayas construido la
pieza o la lección se haya retirado o fusionado en una curación, así que puede ser
mayor que lo que lista la Deuda. Curar no lo baja.

**Fallaron estando implementadas.** Cada lección que volvió a fallar *después* de
marcarla con `/hallazgo-hecho`, con su señal, su pieza y, por cada falla, la fecha, el
ticket y lo que debió hacerse. Junto a cada lección se muestra su marca `implementada`
actual (fecha y nota): una falla anterior a una marca nueva se lee como historia.
Es la sección más grave: **la pieza no funciona**.
Qué hacer:

1. Abre la lección y la falla, y averigua por qué la pieza no la atrapó: ¿el patrón
   no cubre este caso? ¿el check no corre en esta fase? ¿la instrucción se ignora?
2. Corrígela o súbela a una pieza más fuerte (de `skill` o `agente` a `check`, de
   `check` a `hook`; ver [dónde va cada corrección](docs/tecnico.md#dónde-va-cada-corrección)).
3. Cuando la pieza nueva esté, vuelve a correr `/hallazgo-hecho` con una nota nueva: la
   marca anterior se reemplaza y las fallas quedan en el historial.

**Deuda.** Lecciones aprobadas sin `implementada`, agrupadas por pieza
(`regla`, `check`, `skill`, `hook`, `agente`; las lecciones propias sin pieza, en su
grupo). Dentro de cada grupo van primero las que **volvieron sin pieza**, con
`costó otra vez N×` y, por cada vez, fecha, ticket y lo que debió hacerse. Ese N× es
tu orden de trabajo: **construye primero la pieza de la lección que más veces costó**.
Al terminar una, márcala con `/hallazgo-hecho`: sale de la deuda.

**Curación.** Las lecciones que ningún plan de este clon ancló, las que mencionan
rutas que git ya no rastrea, cuántas acciones de curación esperan tu decisión, cuándo
fue la última curación y cuántas lecciones se retiraron. Si hay alguna señal o
pendiente, sugiere `/biblioteca-curar`. Son pistas: ver
[Curar la biblioteca](#curar-la-biblioteca).

**Escéptico por modelo.** El escéptico juzga con un modelo distinto al que hizo la
fase (en Claude Code, Sonnet por defecto u Opus si el ejecutor ya es Sonnet; en ZCode,
el que se fijó al desplegar; el perfil puede fijarlo con `esceptico.modelo` en
`rules.json`). Por cada modelo: cuántas fases juzgó,
cuántas aprobó y rechazó, y cuántas **se le escaparon**: las aprobó y después la
prueba manual falló. Esa última cifra dice si el modelo alcanza; si crece, fija uno más
exigente para el proyecto. Los veredictos anteriores a esta versión salen como
`desconocido`.

**Hallazgos.** Cuántos se aprobaron tal cual, cuántos con edición, cuántos eran
reincidencias y cuántos son tuyos; los **propuestos sin resolver**, con su referencia
(decídelos con `/hallazgo-ok`, `/hallazgo-editar` o `/hallazgo-no`), y los rechazados
con su motivo. Muchos editados sugieren que el reflector redacta mal; muchos
rechazados, que propone lo que no es un patrón.

**Fases.** Intentos por fase (`usados/máximo` y estado), las fases escaladas, las que
reabriste después de escalar, el origen
de los fallos (`check`, `esceptico`, `probador`, `humano`), las reglas más violadas y las fases
que el escéptico rechazó en dos o más intentos, con sus razones. Una fase rechazada
varias veces por razones parecidas es candidata a un check determinista. Una regla muy
violada puede estar mal escrita o no llegarle a quien la necesita.

**Piezas.** Las piezas registradas y cómo están hoy (`v3`, o
`v3 + cambios sin registrar` si alguien editó el archivo sin registrarlo), y por cada
versión del agente ejecutor, cuántos intentos corrió y cuántos fallaron, por origen.
Compara una versión con la siguiente: si cambiaste el agente por una lección y los
fallos de ese origen no bajan, el cambio no sirvió y la lección pide una pieza más
fuerte. Solo cuentan los intentos que guardaron su foto (los de `run-checks` desde
esta versión).

**Archivos que no se pudieron leer.** Solo aparece si hubo alguno: JSON inválido,
bytes que no se pueden decodificar, un `hallazgos.json` fuera de contrato. El reporte
cuenta lo demás; arregla o borra esos archivos para que entren.

Ejemplo, con una lección que volvió a costar sin pieza:

```text
Deuda
  check
    ISR-110722/fase_1/h2 — Cambio de firma sin buscar llamadores — costó otra vez 2×
      02-11-2026 en ISR-111003/fase_2/h1: Buscar los llamadores antes de cambiar la firma
      05-11-2026 en ISR-111240/fase_1/h3: Buscar los llamadores antes de cambiar la firma
```

## Errores frecuentes

| Mensaje del CLI | Qué pasó |
|---|---|
| `el hallazgo '<ref>' no existe; ids válidos en …: h1, h2` | El id no está en esa fase. El mensaje lista los ids válidos |
| `el hallazgo <ref> ya está 'aprobado'` (o `'rechazado'`) | Ya se decidió. Los comandos no deshacen una decisión |
| `la fase '…' del ticket '…' no tiene hallazgos` | Esa fase todavía no tiene reflexión registrada |
| `no se sabe qué fase resolver: usa la referencia completa …` | Diste un `h1` suelto y no hay fase activa |
| `'…' no es un hallazgo: usa el id (h1) o la referencia completa …` | La referencia está mal escrita |
| `rechazar un hallazgo exige --motivo …` | `/hallazgo-no` sin motivo |
| `editar un hallazgo exige --texto …` | `/hallazgo-editar` sin la lección corregida |
| `no hay fase activa: corre 'open-fase'` | `/hallazgo` fuera de una fase |
| `N check(s) no pudieron correr: …` (exit 3) | Un check reventó o le faltó algo para correr (el compilador, su `.py`, la base de la fase). No es un fallo del código: no gasta intento y la fase no avanza. Arregla lo que le faltó y repite `run-checks`; si no se puede, tú decides seguir sin esa verificación con `/fase-sin-verificar <motivo>` (queda registrado y el escéptico lo ve) |
| `'…' es una decisión del humano: solo corre cuando él escribe /…` | El agente intentó aprobar el plan, dar por buena la prueba, seguir sin verificar, reabrir una fase escalada o decidir sobre una lección sin que tú lo pidieras en ese turno (solo Claude Code). Si quieres hacerlo, escribe tú el comando; vale para ese turno, no para el siguiente |
| `… lo escribe solo el CLI del harness` | El agente intentó editar a mano el estado (`fase_state.json`, `checks.json`, `veredicto.json`, las aprobaciones, la biblioteca). No hay nada que arreglar: el hook lo impidió |
| `la fase '…' es de solo lectura` | El plan no le dio `edit` a esa fase en `herramientas_permitidas` y el agente quiso modificar un archivo. Si la fase tenía que escribir, es un cambio de plan: se corrige y lo apruebas de nuevo |
| `la fase '…' está escalada (agotó sus N intentos)` | `/fase` sobre una fase que agotó sus intentos. No corre otro sola: decide tú con `/fase-reabrir "<qué cambia>"` |
| `solo se reabre una fase escalada` | `/fase-reabrir` sobre una fase que no escaló. Si está pausada, se retoma con `/fase fase_N` |
| `reabrir la fase … exige un motivo` | `/fase-reabrir` sin decir qué cambia en el intento que sigue |
| `ya van 3 ensayos en el intento N` | El ejecutor agotó los ensayos de checks de ese intento. Lo que sigue es entregar con `run-checks`, que sí cuenta |
| `Regla de parada: … falló en dos entregas seguidas` | El mismo check bloqueante hizo fallar dos entregas seguidas y la fase escaló aunque quedaban intentos. Mira el reporte del agente y decide: `/fase-reabrir "<qué cambia>"`, cambiar el plan o dejarla escalada |
| `el plan de '…' no está aprobado` | Nadie aprobó el plan todavía, o es un ticket abierto antes de esta versión. Léelo y corre `/plan-ok` |
| `este plan no pasó por el auditor` | El plan cambió después de la auditoría, o nunca se auditó (un ticket abierto antes de esta versión). Pídele al agente que lo audite, o apruébalo tú con `/plan-ok sin-auditar <motivo>` |
| `el anclaje '…' está marcado 'verificado' pero …` | El plan cita como leído un archivo o una línea que no existe. El planner corrige la referencia o lo marca `por_confirmar` |
| `tope de 3 rondas de auditoría alcanzado` | El planner y el auditor no se pusieron de acuerdo. Lee las objeciones en el resumen y decide: `/plan-ok`, pedir un cambio concreto o descartar el plan |
| `plan.json cambió después de que el humano lo aprobó` | El plan ya no es el que aprobaste (otro criterio de éxito, otros checks, sin prueba manual). No gasta intento. Si el cambio es tuyo o lo aceptas, `/plan-ok` de nuevo; si no, devuelve `plan.json` a como estaba |
| `el código cambió después de 'run-checks': <archivos>` | Alguien tocó el código entre los checks y el veredicto del escéptico. Se vuelven a correr los checks y el escéptico; no gasta intento |
| `el código cambió después de la verificación: <archivos>` | `/fase-ok` con el código distinto del que se verificó. Si el cambio no importa, repite `/fase-ok --aceptar-cambio "<motivo>"` (queda registrado); si importa, es `/fase-fallo` |
| `el veredicto se registra en 'en_verificacion'…` | Se quiso registrar el veredicto sin un `run-checks` limpio en este intento |
| `citas[N]: no aparece textual en ticket.md` | El plan parafraseó el requerimiento: una cita se copia de `ticket.md`, no se reescribe |
| `--nueva y --reincide se excluyen: elige una` | Pasaste las dos a `/hallazgo-ok` o `/hallazgo-editar` |
| `--nueva y --reincide solo valen al aprobar …` | Las pasaste con `/hallazgo-no` |
| `el hallazgo <ref> reincide en …` | La lección a la que reincide no está aprobada (rechazada, sin decidir o mal escrita). No se escribió nada |
| `--reincide '…' no tiene la forma TICKET/fase_N/hN` | La referencia está mal escrita |
| `--id '…' no tiene la forma TICKET/fase_N/hN: este comando solo acepta la referencia completa` | `/hallazgo-hecho` con un id suelto |
| `--nota no puede estar vacía …` | `/hallazgo-hecho` sin decir qué se hizo |
| `no se puede marcar … ` | Solo se marca una lección aprobada; esa no existe o no está aprobada |
