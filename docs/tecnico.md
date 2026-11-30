# IA Harness — documentación técnica

Referencia para quien mantiene el harness o lo adapta: arquitectura, CLI, contratos,
perfiles y desarrollo. Para **usarlo** (instalar, abrir tickets, aprobar hallazgos, leer
el reporte), ve al [README](../README.md).

## Índice

- [Arquitectura: tres planos](#arquitectura-tres-planos)
- [Dónde va cada corrección](#dónde-va-cada-corrección)
- [Referencia del CLI](#referencia-del-cli)
- [Estado en disco y contratos](#estado-en-disco-y-contratos)
- [Crear el perfil de un proyecto nuevo](#crear-el-perfil-de-un-proyecto-nuevo)
- [Usarlo con otro modelo que no sea Claude](#usarlo-con-otro-modelo-que-no-sea-claude)
- [Desarrollo del propio harness](#desarrollo-del-propio-harness)
- [Estructura del repositorio](#estructura-del-repositorio)
- [Pendientes conocidos](#pendientes-conocidos)

---

## Arquitectura: tres planos

Separados por frecuencia de cambio:

```
harness/                    → se despliega a ~/.claude/            (genérico, cambia raro)
profiles/<proyecto>/        → se despliega a <proyecto>/.claude/   (todo lo del stack)
<proyecto>/.harness/        → estado de ejecución por ticket       (crece con cada ticket)
<proyecto>/.claude/biblioteca/ → lecciones aprobadas               (crece, se versiona)
```

- **El harness genérico no conoce ningún stack.** Un test (`TestSeparacionDePlanos`)
  falla si `harness/` menciona términos como VB.NET, Web Forms o jQuery. Todo eso va
  al perfil.
- **Los hooks se registran una sola vez, globalmente**, pero no hacen nada si el
  proyecto no tiene `.claude/rules.json`. Adoptar un proyecto nuevo es crearle un perfil.


## Dónde va cada corrección

Cada hallazgo (ver [Hallazgos y biblioteca de lecciones](../README.md#hallazgos-y-biblioteca-de-lecciones))
nombra la pieza del harness que corrige el fallo. De la más barata a la más cara, se
elige la primera que lo corrige:

| Lo que muestra la evidencia | `componente` |
|---|---|
| Un fallo mecánico que un patrón detecta en las líneas agregadas | `regla` (entrada de `rules.json`) |
| Un fallo mecánico que exige cruzar archivos o correr una herramienta | `check` (check estructural del perfil) |
| Un procedimiento de varios pasos con un disparador claro | `skill` |
| Evidencia **repetida** de que una instrucción escrita se ignora | `hook` |
| Orden normal del trabajo, o un dato corto que vale para toda fase | `agente` (texto siempre cargado; si se agrega algo, se recorta otro) |

## Referencia del CLI

`python ~/.claude/hooks/cli.py <subcomando>`. Todos aceptan `--project <ruta>`; si no
se indica, se usa el proyecto del directorio actual.

| Subcomando | Qué hace |
|---|---|
| `open-ticket --ticket-id --nroticket --desarrollador --fecha DD-MM-YYYY --perfil` | Crea el ticket y fija `ticket_context.json`. Se rechaza si la fase activa está corriendo, incluso con el mismo id. Avisa, sin bloquear, si falta o es inválido `.claude/prueba_asistida.json` |
| `open-fase --fase fase_N` | Abre una fase, o reanuda una `pausada` sin gastar intento. Rechaza la apertura si una fase de `depende_de` no está aprobada, o si otra fase está corriendo (hay que pausarla o cerrarla). Valida el plan, incluidas las `citas` contra `ticket.md`, e imprime la ruta del requerimiento. La primera vez escribe `base.json` (el commit de apertura y lo que ya estaba sin commitear) e imprime la base del cambio |
| `pausar-fase [--motivo]` | Pausa la fase activa (solo desde `en_ejecucion`, `en_correccion` o `en_verificacion`) y guarda el motivo en `pausas`. No toca el intento ni el historial de fallos. En `pausada`, `record-veredicto` y `generar-prueba` se rechazan |
| `validate --contrato <nombre> --archivo <ruta>` | Valida un JSON contra su contrato (`plan`, `checks`, `veredicto`, `fase_state`, `ticket_context`, `hallazgos`, `prueba_asistida`). Con `plan`, si junto al archivo hay un `ticket.md`, cada cita de `fases[].citas` tiene que aparecer textual en él |
| `run-checks` | Corre los checks de la fase y escribe `checks.json`. Con errores bloqueantes registra el fallo (origen `check`), suma el intento o escala, y sale con 1; si no, deja la fase en `en_verificacion`. Guarda en `checks.json` la `huella_cambio` (los archivos del cambio de la fase, medido contra `base.json`, y el sha256 de cada uno) y el `base_commit`, y agrega un `warning` `verificacion_tocada` por cada pieza de verificación que la fase tocó sin que el plan la nombre |
| `record-veredicto --archivo [--modelo-esceptico]` | Registra el veredicto del escéptico; si rechaza, incrementa el intento. Solo en `en_verificacion` y con el `checks.json` del intento; si el código cambió desde `run-checks` lo rechaza nombrando los archivos, sin gastar intento. `--modelo-esceptico` guarda en `juicio_esceptico.modelo` qué modelo juzgó |
| `modelo-esceptico --ejecutor <modelo\|desconocido>` | Imprime el modelo de Claude con el que debe juzgar el escéptico: `esceptico.modelo` de `rules.json` si está; si no, `sonnet`, salvo que el ejecutor ya sea Sonnet (entonces `opus`). Así quien juzga no comparte los puntos ciegos de quien hizo el trabajo |
| `generar-prueba --pasos-json` | Valida los pasos (`paso`, `esperado`, `quien` = `agente`\|`humano`; un `agente` lleva `esperado`; un `humano` explícito lleva `motivo`; sin `quien` es `humano`), escribe `prueba_manual.md` y `prueba_pasos.json`, y cuenta los pasos del probador. Avisa, sin rechazar, si hay pasos `agente` y falta el setup, el setup es inválido, o `prueba_asistida.json` dice `"navegador": null` (el probador corre entonces solo los de consulta o API) |
| `setup-prueba [--navegador <s> \| --sin-navegador] [--base <s> \| --sin-base] [--ambiente] [--prohibida <h>]...` | Sin opciones, muestra la configuración de la prueba asistida. Con ellas, exige decidir navegador **y** base, valida y escribe `.claude/prueba_asistida.json`. `--ambiente` y `--prohibida` solo con `--base`. Rechaza un proyecto sin `.claude/rules.json` |
| `record-manual --resultado ok\|fallo [--paso --observacion] [--aceptar-cambio <motivo>]` | Registra la prueba manual. Un `ok` se rechaza si el código cambió desde `run-checks`, salvo que el humano pase `--aceptar-cambio` con su motivo, que queda en `prueba_manual.cambio_posterior`. Un `fallo` entra siempre. Con `ok`, avisa sin rechazar si el guion tenía pasos del probador y falta `prueba_asistida.md`, o si ese reporte tiene pasos `falla` |
| `doctor [--project] [--settings <ruta>] [--fuente <carpeta del harness>]` | Diagnóstico de solo lectura: Python, git, piezas instaladas, hooks en `settings.json`, perfil, checks estructurales declarados, git y `.gitignore` del proyecto, prueba asistida y fase activa. Con `--fuente`, compara lo instalado con el repositorio del harness. Cada línea es `ok`, `aviso` o `falla` con su remedio; sale con 1 si hay alguna `falla` |
| `record-hallazgos --archivo [--ticket --fase]` | Registra la propuesta del reflector. Solo sobre una fase `aprobada` o `escalado`; con `--ticket --fase`, sobre una fase ya cerrada |
| `resolver-hallazgo --id <hN\|TICKET/fase_N/hN> --decision ok\|no\|editar [--texto] [--motivo] [--nueva \| --reincide <ref>]` | Resuelve un hallazgo y lo escribe en la biblioteca. `--nueva` ignora el `reincide` del reflector; `--reincide` fija la lección a la que reincide. Solo valen con `ok` o `editar`, y no juntos. Una reincidencia aprobada no crea entrada: agrega una línea `falló` a la original |
| `hallazgo --texto [--dimension] [--componente] [--ticket --fase]` | Hallazgo humano, en la fase activa; entre tickets, en la fase de `--ticket --fase` (que debe haberse abierto) |
| `hallazgo-hecho --id <TICKET/fase_N/hN> --nota [--pieza <ruta>]...` | Marca una lección aprobada como implementada (`- **implementada**: <fecha> · <nota>`). Solo acepta la referencia completa; si ya estaba marcada, reemplaza la marca e imprime la anterior. Con `--pieza` registra además la versión nueva de cada archivo cambiado, con la lección como motivo, y la suma a la nota (`· <ruta> vN`). Una `--pieza` que no es un archivo del proyecto rechaza todo, sin marcar la lección |
| `registrar-pieza --pieza <ruta> --nota [--leccion <TICKET/fase_N/hN>]` | Registra en `.claude/piezas.json` el estado actual de una pieza (agente, `rules.json`, check) como versión nueva. Si el archivo no cambió desde la última versión no sube el número. Para cambios que no vienen de una lección; los que sí, van con `hallazgo-hecho --pieza` |
| `cierre [--ticket --fase]` | Rearma `cierre.md` de la fase activa, o de la indicada, y lo imprime. Vale también para una fase sin cerrar, que sale marcada como tal |
| `hallazgos-pendientes` | Lista los hallazgos sin resolver de todos los tickets; siempre sale con 0 |
| `reconstruir-biblioteca` | Regenera `INDEX.md` desde las entradas |
| `senales-biblioteca [--json]` | Solo lectura. Por lección: `usos` (planes de este clon que la anclan; un ancla a una lección fusionada cuenta para su destino), `ultimo_uso`, `rutas_ausentes` (rutas de la señal y la lección que no coinciden por sufijo con nada de `git ls-files`; `null` sin git), `fallas`, `implementada`; y `ultima_curacion` |
| `record-curacion --archivo <propuesta>` | Valida la propuesta del curador y la guarda en `.harness/curacion.json` (+ `curacion.md`). Rechaza refs fuera de `entradas/` (diciendo adónde fueron si se retiraron), una ref en dos acciones y fusiones que mezclan implementadas con no implementadas. Reemplaza las acciones `propuesto` anteriores, conserva las resueltas; los ids `cN` nunca se reutilizan. No exige ticket |
| `resolver-curacion --id <cN> --decision ok\|no\|editar [--texto] [--senal] [--quitar <ref>]... [--motivo]` | Aplica, corrige y aplica, o rechaza una acción. `no` exige `--motivo` y lo agrega a `biblioteca/curacion-rechazada.md`. `editar`: en una fusión `--texto`, `--senal` y `--quitar` (no el destino, y deben quedar 2 refs); en una retirada, `--motivo`. Falla sin escribir si una ref ya no está en `entradas/` o la ancla el plan del ticket de `current.json` mientras alguna de sus fases no esté aprobada |
| `report [--json]` | Reporte de solo lectura del proyecto: lecciones, hallazgos, fases y piezas. Sin `.harness/` ni biblioteca sale con 0 y cada sección dice que no hay datos. Cómo leerlo: [Cómo leer el reporte](../README.md#cómo-leer-el-reporte) |

## Estado en disco y contratos

```
<proyecto>/.harness/
├── current.json                       ticket y fase activos
└── tickets/ISR-110722/
    ├── ticket.md                      el requerimiento
    ├── ticket_context.json            nroticket, desarrollador, fecha, perfil
    ├── plan.md / plan.json            el plan (humano / máquina)
    └── fase_1/
        ├── fase_state.json            estado, intento_actual, max_reintentos, historial_fallos, pausas
        ├── base.json                  commit de apertura y lo que ya estaba sin commitear
        ├── base_sucios/               copia de esos archivos, tal como estaban al abrir
        ├── hallazgos.json / .md       propuestas del reflector y decisiones
        ├── cierre.md                  hoja derivada: encontrado, corregido, aprendido, piezas
        └── intento_1/
            ├── resultado.md           lo que hizo el ejecutor, con evidencia
            ├── checks.json            hechos de los scripts
            ├── piezas.json            con qué versión del agente, reglas y checks corrió
            ├── cambio.diff            el diff de la fase, escrito por run-checks
            ├── prueba_manual.md       guion de clics
            ├── prueba_pasos.json      los mismos pasos, con su quien, para el probador
            ├── prueba_asistida.md     lo que corrió el probador, paso por paso
            ├── evidencia/             capturas del probador (NN-descripcion.png)
            └── veredicto.json         escéptico + prueba manual
```

`<proyecto>/.claude/prueba_asistida.json` (lo escribe `setup-prueba`,
`contracts.validate_prueba_asistida`) dice qué usa el probador. Las dos claves son
obligatorias y `null` significa "no hay":

```json
{ "navegador": "<servidor del navegador>",
  "base": { "servidor": "<servidor de la base>", "ambiente": "dev",
            "prohibidas": ["<herramienta que cambia de ambiente>"] } }
```

`ambiente` es opcional (sin él, el que esté activo). Ningún perfil trae el archivo:
`deploy.ps1` copia el perfil con `-Force` y lo pisaría; lo vigila un test.

Las `prohibidas` son además un bloqueo técnico. `setup-prueba` genera
`<proyecto>/.claude/agents/probador.md`: el probador genérico con las `prohibidas`
sumadas a `disallowedTools` y una marca de generado. Claude Code prefiere el agente
del proyecto al global del mismo nombre, así que el deploy, que pisa el global, no
quita el bloqueo. `open-ticket` lo regenera si falta o quedó distinto del genérico
(por ejemplo, tras un deploy). Sin `prohibidas` el archivo generado se borra. Un
`probador.md` del proyecto sin la marca es del humano: no se toca y se avisa. Cada
prohibida es un nombre de herramienta, sin comas ni espacios. Ningún perfil trae un
`agents/probador.md`, por la misma razón que el JSON.

### La evidencia va atada al cambio

`run-checks` guarda en `checks.json` la `huella_cambio`: un objeto
`{archivo: sha256}` con cada archivo del cambio de la fase, incluidos los nuevos sin
rastrear (`null` si el proyecto no tiene git; entonces no se compara nada).
`record-veredicto` y `record-manual --resultado ok` la recalculan y rechazan si
cambió, nombrando los archivos: lo que juzgó el escéptico y lo que probó el humano
tiene que ser el mismo código que pasó los checks. No cuentan como cambio de la fase
`.harness/`, `.claude/biblioteca/`, `.claude/prueba_asistida.json` ni
`.claude/agents/probador.md`, que el harness escribe con la fase abierta. Por eso los
archivos de trabajo del ciclo van dentro de `.harness/`.

El cambio de la fase se mide contra **la base de la fase**, no contra HEAD.
`open-fase` la escribe una sola vez en `fase_N/base.json` (reabrir, reanudar o
reintentar no la mueven):

```json
{ "commit": "<HEAD al abrir la fase, o null sin commits>",
  "sucios": { "<archivo que ya estaba sin commitear>": "<sha256>" } }
```

Un archivo es del cambio si difiere del `commit` de la base —esté o no commiteado
ya— o no está rastreado, salvo que aparezca en `sucios` con el mismo contenido que
tenía al abrir. De ahí salen dos garantías:

- **Un commit a mitad de fase no esconde el cambio ni mueve la huella.** Los checks
  siguen revisando lo agregado desde la base, y `checks.json` anota el commit en
  `base_commit`.
- **Lo que dejó sin commitear una fase anterior no se le cuenta a la siguiente**,
  mientras siga igual. `open-fase` avisa cuántos archivos había y guarda una copia
  de cada uno en `fase_N/base_sucios/` (hasta 2 MB por archivo). Si la fase vuelve a
  tocar uno, entra en la huella, pero las líneas agregadas y el diff se miden contra
  esa copia: solo cuenta lo que la fase agregó. Sin copia (archivo más grande), se
  mide contra el commit y entra entero.

**El diff de la fase lo escribe el CLI.** `run-checks` deja en
`intento_N/cambio.diff` el diff unificado de cada archivo de la huella contra cómo
estaba al abrir la fase (su copia en `base_sucios/`, o el commit de la base). Un
archivo nuevo sale completo y uno borrado, entero en rojo. Es lo que lee el
escéptico: `ticket-loop` le pasa la ruta y no arma ni recorta un diff propio, así lo
que se juzga es exactamente el cambio que midió la huella.

Si el commit de la base ya no existe (un rebase, un clon nuevo), `run-checks` deja un
`error_check` `base_de_fase` y mide contra HEAD. Una fase abierta antes de que
existiera `base.json` también se mide contra HEAD. El hook `PostToolUse` sigue
comparando contra HEAD: es autocorrección mientras se edita, no la verificación.

### El requerimiento va por referencia

`ticket.md` se guarda tal cual y el ejecutor y el escéptico reciben su ruta, no un
resumen. Cada fase de `plan.json` puede llevar `citas`: frases del ticket copiadas
literalmente (nombres, mensajes, valores, ejemplos). `validate` y `open-fase`
rechazan el plan si una cita no aparece textual en `ticket.md`; solo se perdonan
espacios y saltos de línea. El campo es opcional: los planes anteriores siguen
siendo válidos.

### Una fase no debilita lo que la verifica

`run-checks` agrega un `warning` `verificacion_tocada` por cada archivo de
verificación que la fase modificó sin que el plan lo nombre (en `titulo`, `pasos`,
`anclajes` o `criterio_exito`, por ruta o por nombre de archivo). Siempre cuentan
`.claude/rules.json` y `.claude/checks/*`. Los tests del proyecto los declara el
perfil en `rules.json`, con patrones tipo glob relativos al proyecto:

```json
"rutas_de_verificacion": ["tests/*", "*.Tests/*"]
```

Es un aviso y no un bloqueo: un script no distingue un test corregido de uno
debilitado. Lo decide el escéptico, que lo trata como rechazo salvo que el plan lo
pida.

La biblioteca (`<proyecto>/.claude/biblioteca/`) es estado de proyecto, no de ticket:
`entradas/` (aprobadas), `rechazados/`, `retiradas/` (salieron por una curación),
`curacion-rechazada.md` (curaciones rechazadas, una línea cada una) e `INDEX.md`,
derivado de las entradas. El estado de una curación en curso vive en
`.harness/curacion.json`, que no se versiona.

### Contrato de curación

La propuesta del curador (`contracts.validate_propuesta_curacion`) es
`{"acciones": [...]}`, lista que puede ir vacía. Cada acción es
`{"tipo": "retirar", "ref", "motivo"}` o
`{"tipo": "fusionar", "refs" (2 o más, sin repetir), "destino" (una de refs), "leccion", "senal"?, "motivo"}`.
En `.harness/curacion.json` (`contracts.validate_curacion`) cada acción suma `id`
(`cN`), `estado` (`propuesto`, `aprobado`, `rechazado`), `fecha_propuesta`,
`fecha_resuelta` al resolverse y `motivo_rechazo` si se rechazó.

Aplicar una **retirada** mueve la entrada a `retiradas/` y le agrega la línea
`retirada`. Aplicar una **fusión** reemplaza la `lección` (y la `señal`, si viene) del
destino, guarda la anterior como `lección original` si no tenía una, copia las líneas
`falló` de las absorbidas (y sus propias líneas `fusionada`, para que una fusión en cadena siga contando los usos) y les agrega una línea `fusionada` a cada una; después las
absorbidas se retiran con motivo `fusionada en <destino>`.

### Contrato de hallazgos y `reincide`

`hallazgos.json` y la propuesta del reflector comparten contrato
(`contracts.validate_hallazgos`). Además de `senal`, `leccion`, `evidencia`,
`confianza`, `dimension` y `componente`, un hallazgo puede traer el campo opcional
**`reincide`**: la referencia `TICKET/fase_N/hN` de una lección aprobada que ya debía
evitar este error. La parte del ticket es `[A-Za-z0-9][A-Za-z0-9_-]*`
(`contracts.RE_REFERENCIA`).

- `record-hallazgos` rechaza la propuesta si `reincide` no tiene forma de referencia o
  si no existe una entrada **aprobada** con esa referencia en `entradas/`. No escribe
  nada.
- `resolver-hallazgo` con `ok` o `editar` y un `reincide` (el del hallazgo o el de
  `--reincide`) no crea entrada nueva: agrega a la original una línea `falló`. Con
  `--nueva` se ignora el `reincide` y se crea entrada, como un hallazgo normal. Con
  `no` se rechaza como siempre.
- Una referencia a una lección rechazada o inexistente se rechaza con error claro y no
  escribe ni `hallazgos.json` ni la biblioteca.

### Líneas de una entrada de la biblioteca

Además de los campos del hallazgo (`señal`, `lección`, `evidencia`, `confianza`,
`dimension`, `componente`, `origen`, `lección original`), una entrada aprobada
lleva líneas que escribe solo el CLI (`harness/hooks/lib/biblioteca.py`):

| Línea | Quién la escribe | Significado |
|---|---|---|
| `- **aprobada**: <fecha>` | `resolver-hallazgo` y `hallazgo`, al crear la entrada | Cuándo se aprobó. Las entradas anteriores a esta versión no la tienen y siguen siendo válidas |
| `- **implementada**: <fecha> · <nota>[ · <ruta> vN]...` | `hallazgo-hecho` | La pieza que pedía la lección ya existe. Una sola línea: marcar de nuevo la reemplaza. Con `--pieza`, la nota termina con la versión que quedó registrada de cada archivo |
| `- **falló**: <fecha> · <ref nueva> · implementada\|sin pieza — <lección>` | `resolver-hallazgo` al aprobar una reincidencia | La lección volvió a fallar. Guarda su estado **en ese momento**, así "falló estando implementada" no depende de fechas ni del estado de hoy. Puede haber varias |
| `- **fusionada**: <fecha> · <ref absorbida>[ · implementada <fecha> · <nota>]` | `resolver-curacion`, en el destino de una fusión | Esa lección se fusionó en esta. Una por absorbida; las señales siguen esta línea para contar los usos |
| `- **lección reemplazada**: <fecha> · <lección>` | `resolver-curacion`, en el destino de una fusión que ya tenía `lección original` | La lección que la fusión reemplaza, para no perder la que el humano aprobó antes (por otra fusión o al editar) |
| `- **retirada**: <fecha> · <motivo>` | `resolver-curacion`, al retirar o al absorber | La lección salió de `entradas/`. Va en el archivo de `retiradas/` |

Las líneas que el código no conoce (agregadas a mano, o con CRLF tras un checkout de
git) se conservan intactas. `INDEX.md` marca cada lección con `(implementada <fecha>)` y
`(falló N×)`, solo con las marcas que tenga; el planner y el reflector lo leen.

### Versión de las piezas

Una lección se implementa cambiando una pieza del perfil: el agente ejecutor
(`.claude/agents/<agente>.md`), `rules.json` o un check. Para saber si el cambio
sirvió hay que poder decir con qué versión corrió cada intento
(`harness/hooks/lib/piezas.py`).

- **El registro**, `<proyecto>/.claude/piezas.json`, se versiona con el proyecto.
  Por cada pieza guarda la lista de sus versiones:

  ```json
  { "piezas": { ".claude/agents/agent-api.md": { "cambios": [
      { "version": 2, "fecha": "02-12-2026", "huella": "9f2c41d07a1b",
        "nota": "todo listado paginado lleva X-Total-Count",
        "lecciones": ["ISR-300/fase_1/h1"] } ] } } }
  ```

  Lo escriben `hallazgo-hecho --pieza` y `registrar-pieza`. La `huella` son los
  primeros 12 caracteres del sha256 del archivo, igual con LF que con CRLF.
- **La foto**, `intento_N/piezas.json`, la escribe `run-checks`: el agente de
  `agente_ejecutor`, `rules.json` y cada check de `.claude/checks/`, cada uno con su
  `version`, su `huella` y `registrada` (si el archivo sigue igual que en esa versión).

Una pieza se lee como `vN`, como `vN + cambios sin registrar` si el archivo cambió
desde la última versión, o como `sin versión` si nunca se registró. La versión no
vive dentro del archivo: un agente carga su `.md` entero y un historial ahí gastaría
su contexto. `.claude/piezas.json` no cuenta como cambio de la fase: está fuera de la
huella, igual que `.claude/biblioteca/`.

### Cierre de fase

`cierre.md` es una hoja derivada, como `INDEX.md`: el CLI la rearma desde el estado de
la fase (`harness/hooks/lib/cierre.py`) y no es fuente de nada. Dice hechos, no una
redacción:

| Sección | De dónde sale |
|---|---|
| Encontrado | `historial_fallos`: por intento, quién lo atrapó (los checks con su id, el escéptico con su modelo, o el humano con el paso de la prueba manual) y la razón |
| Corregido | La `huella_cambio` de un intento contra la del siguiente: archivos que cambiaron, nuevos y los que dejaron de ser parte del cambio. Enlaza el `resultado.md` del intento |
| Aprendido | `hallazgos.json`: cada hallazgo con su estado y, si está aprobado, si su pieza ya está implementada |
| Piezas | La foto de cada intento, y las versiones registradas por lecciones de esta fase |

Se escribe cuando la fase queda `aprobada` o `escalado` (`run-checks`,
`record-veredicto` y `record-manual` dicen dónde quedó), y se rearma con cada
`record-hallazgos`, `resolver-hallazgo`, `hallazgo` y `hallazgo-hecho` de esa fase. Un
archivo ausente o ilegible no lo detiene: esa parte sale sin datos. Si no se puede
escribir, el comando avisa y termina igual, porque el estado ya quedó guardado.

### Estados de una fase

Una fase pasa por: `pendiente` → `en_ejecucion` → `en_verificacion` →
`esperando_humano` → `aprobada`, con `en_correccion` entre intentos y `escalado` al
agotar los reintentos. Desde cualquier estado en ciclo (`en_ejecucion`,
`en_correccion`, `en_verificacion`) se puede pasar a `pausada` y volver al estado
de antes; `pausada` no bloquea el hook `Stop`. Los contratos están en `harness/hooks/lib/contracts.py` y
documentados en la spec, §6.

`fase_state.pausas` es una lista que nunca se borra, con un elemento por pausa:
`{"desde": <estado en ciclo>, "fecha": "dd-mm-aaaa", "motivo": str}`. Reanudar vuelve
al `desde` de la última. El interruptor `HARNESS_STOP=off` (solo ese valor, sin
distinguir mayúsculas ni espacios) apaga el hook `Stop`.

## Crear el perfil de un proyecto nuevo

```
profiles/<perfil>/
├── rules.json          reglas declarativas (obligatorio: es lo que activa el harness)
├── agents/<nombre>.md  el agente ejecutor del proyecto (uno o varios)
└── checks/<id>.py      checks estructurales opcionales
```

**`rules.json`**: reglas que se verifican sobre las líneas agregadas, sin escribir código.

```json
{
  "perfil": "mi-proyecto",
  "audit_comments": { "requerido": false, "severidad": "warning" },
  "prohibido": [
    { "id": "no_fetch", "archivos": [".js"], "severidad": "error",
      "patron": "\\bfetch\\s*\\(", "mensaje": "Usar el cliente HTTP del proyecto",
      "excluir": ["tests/"] }
  ],
  "no_new_deps": { "vigilar": ["package.json"], "severidad": "error",
                   "mensaje": "Ninguna dependencia nueva sin aprobación" },
  "checks_estructurales": ["mi_build"],
  "grupos": { "sintaxis_web": ["no_fetch"] },
  "esceptico": { "modelo": "opus" }
}
```

`esceptico.modelo` es opcional (`haiku`, `sonnet`, `opus` o `fable`): fija el modelo del
escéptico para el proyecto. Sin él, juzga Sonnet, u Opus si el ejecutor ya es Sonnet.

Severidad: `error` bloquea; `warning` se reporta en `checks.json` y el escéptico
decide si importa. Un check nuevo conviene que entre como `warning` y se promueva a
`error` cuando se confirme que no da falsos positivos.

**Check estructural**: un `.py` en `checks/` que expone
`run(project_root, archivos_modificados, ctx) -> list[dict]`. Cada resultado es
`{"id", "resultado": "ok"|"fallo", "severidad": "error"|"warning", "detalle"}`. Si el
check revienta, se registra como `error_check` y no bloquea la fase: un bug del
harness no debe parecer un bug del código. Un check que `rules.json` declara pero cuyo
`.py` no existe también es `error_check`: pasar en silencio haría creer que se verificó.

Al escribir uno:

- Se ejecuta dentro de `cli.py`, así que puede hacer `from lib import gitdiff, harness`.
  Lee los archivos con `gitdiff.read_text` (respeta el BOM, UTF-8 → cp1252) y limita
  lo que reporta a `gitdiff.added_lines`, igual que los checks declarativos.
- El módulo se carga sin registrarse en `sys.modules`: `@dataclass` falla ahí; usa una
  clase normal.
- Su configuración va en `rules.json` bajo una clave propia, no en el código: rutas,
  carpetas o umbrales, en orden de prioridad, con rutas relativas a la raíz del
  proyecto, absolutas o con `%VARIABLES%` de entorno.

Ejemplo: `profiles/crud-api/checks/dotnet_build.py` (compila y corre las pruebas
de la solución si la fase tocó el backend).

**Agente ejecutor**: un `.md` con frontmatter `name` y `description` que conoce los
patrones del stack. Si el perfil tiene varios, cada fase del plan dice cuál la
ejecuta (`agente_ejecutor`).

## Usarlo con otro modelo que no sea Claude

El harness tiene dos capas, y solo una depende de Claude Code:

| Capa | Archivos | ¿Depende de Claude Code? |
|---|---|---|
| **Núcleo determinista** | `harness/hooks/cli.py`, `harness/hooks/lib/`, `rules.json`, `checks/`, contratos JSON | **No.** Es Python 3.12 sin dependencias; lo puede invocar cualquier agente o una persona |
| **Prompts** | `harness/agents/*.md`, `harness/skills/*/SKILL.md`, `harness/commands/*.md`, agentes del perfil | **No en su contenido.** Son instrucciones en Markdown que sirven como *system prompt* de cualquier modelo. El frontmatter (`model: opus`, `tools:`) sí es de Claude Code |
| **Cableado** | Registro de hooks en `settings.json`, subagentes con contexto aislado, comandos `/…`, carga de skills | **Sí.** Es lo que hay que reemplazar |

Hay tres caminos, de menos a más trabajo.

### Opción A — Claude Code con otro modelo, vía un gateway

Claude Code puede apuntar a un *LLM gateway* que hable la API de Anthropic y
traduzca a otros proveedores, por ejemplo [LiteLLM](https://docs.litellm.ai/docs/tutorials/claude_non_anthropic_models).
Así el harness funciona sin cambios: hooks, subagentes, skills y comandos incluidos.

```powershell
$env:ANTHROPIC_BASE_URL   = "http://localhost:4000"   # tu proxy LiteLLM
$env:ANTHROPIC_AUTH_TOKEN = "<clave del proxy>"
$env:ANTHROPIC_MODEL      = "<modelo definido en el proxy>"
claude
```

- Los agentes del harness piden `model: opus` (y el escéptico `model: sonnet`) en su frontmatter. Mapea ese alias
  al modelo que quieras en la configuración del gateway, o con las variables de
  alias de modelo de tu versión de Claude Code (por ejemplo
  `ANTHROPIC_DEFAULT_OPUS_MODEL`). Verifica el nombre exacto en la documentación de
  tu versión.
- Anthropic documenta el mecanismo de gateway
  ([LLM gateway](https://docs.claude.com/en/docs/claude-code/llm-gateway)), pero
  **no da soporte oficial a modelos que no sean Claude**. El uso de herramientas y
  el seguimiento de instrucciones largas varían según el modelo.
- El harness compensa una parte de esa variación: el estado lo escribe el CLI, los
  JSON se validan y los hooks bloquean. Aun así, prueba primero con un ticket chico.

### Opción B — Otro agente de programación (adaptador)

Para usarlo desde otra herramienta de agentes, reproduce cuatro piezas de cableado:

**1. Validación en vivo (equivale a `PostToolUse`).** Después de cada archivo que
el agente escriba, corre:

```bash
echo '{"tool_input": {"file_path": "C:/ruta/absoluta/al/archivo"}, "cwd": "C:/ruta/del/proyecto"}' \
  | python ~/.claude/hooks/check_rules.py
```

- Exit 0: todo bien.
- Exit 2: hubo violaciones. El **stderr** trae el mensaje; devuélveselo al modelo
  para que corrija antes de seguir.

Si tu herramienta no tiene eventos de post-escritura, pídele al agente en su prompt
que lo corra él mismo, o confía en `run-checks` (punto 3), que revisa todo el diff de
la fase.

**2. Puerta de cierre (equivale a `Stop`).** Antes de dar el turno por terminado:

```bash
echo '{"cwd": "C:/ruta/del/proyecto", "stop_hook_active": false}' \
  | python ~/.claude/hooks/gate_phase.py
```

Exit 2 significa que la fase está a medio ciclo: el stderr dice cuál es el siguiente
paso y el agente no debe cerrar el turno. Los payloads completos de los dos hooks
están en `docs/hook-payloads.md`.

**3. Orquestación.** Usa `harness/skills/ticket-loop/SKILL.md` como instrucciones del
agente principal, y el CLI tal cual. Las rutas `$HOME/.claude/hooks/cli.py` de los
documentos apuntan al lugar donde despliegues `harness/hooks/`; ajústalas si usas otro.

**4. Subagentes con contexto aislado.** El escéptico y el reflector deben correr como
**conversaciones nuevas**, con `harness/agents/skeptic.md` o
`harness/agents/reflector.md` como *system prompt* y solo las entradas que piden.
Nunca les pases la conversación del ejecutor. Si la herramienta no tiene subagentes,
haz una llamada aparte al modelo, en una conversación nueva.

- Para el reflector, da acceso **solo de lectura**: no debe poder correr el CLI ni
  escribir en la biblioteca.
- Su salida es JSON. Guárdala en archivo y regístrala con `record-veredicto` o
  `record-hallazgos`: el CLI la rechaza si no cumple el contrato.

Los comandos `/fase-ok`, `/hallazgo-ok`, etc. son atajos de un CLI: el humano puede
correr directamente `cli.py record-manual --resultado ok` o
`cli.py resolver-hallazgo --decision ok --id <ref>`.

### Opción C — Sin herramienta de agentes (modo manual)

Con cualquier chat (incluso un modelo local), el desarrollador hace de orquestador:

1. `cli.py open-ticket …`, pega el requerimiento y el prompt de `task-planner` en el
   chat, guarda el `plan.json` que devuelva y corre `cli.py validate --contrato plan`.
2. `cli.py open-fase --fase fase_1`, pega en el chat el agente del perfil más la fase
   del plan, y aplica los cambios.
3. `cli.py run-checks`.
4. En un chat **nuevo**, pega `skeptic.md`, el diff y `checks.json`; guarda el JSON y
   corre `cli.py record-veredicto`.
5. Haz la prueba manual y corre `cli.py record-manual`.
6. En otro chat nuevo, pega `reflector.md` con la evidencia de la fase y registra con
   `cli.py record-hallazgos`.

Es más lento, pero conserva lo esencial: el estado, los límites de reintento, los
contratos y la biblioteca no dependen del modelo.

## Desarrollo del propio harness

```bash
python -m unittest discover -s tests -q
```

- Solo stdlib y `unittest`.
- Cada cambio entra con su test, escrito primero.
- El harness no se valida a sí mismo: los hooks detectan el repo fuente y salen en silencio.

Tests que protegen el diseño:

- `TestSeparacionDePlanos`: `harness/` no menciona ningún stack.
- `TestReferenciasDelHarness`: toda skill, subagente, subcomando y comando nombrado en
  `harness/**/*.md` existe.
- `test_ningun_perfil_trae_biblioteca`: `deploy.ps1` nunca puede pisar la biblioteca
  de un proyecto.
- `test_documentacion`: el README menciona cada comando de `harness/commands/`, este
  documento cada subcomando de `cli.py`, y ningún encabezado `## ` se repite entre los dos.
- `test_presupuesto_de_prompts`: ninguna skill pasa de 200 líneas ni un agente de 230,
  y todo archivo de `references/` existe y está nombrado en su `SKILL.md`. Lo que solo
  hace falta en una situación (plantillas, ejemplos, el cierre de fase) vive en
  `references/` y se lee cuando toca; si el test falla, se mueve texto, no se sube el
  límite.
- `test_registrar_hooks`: nada ajeno de `settings.json` cambia (hooks de otros, otras
  claves, orden, acentos) y un JSON roto no se escribe.
- `test_report`: el reporte, con datos sembrados por sección; no escribe nada en el
  proyecto y no revienta con archivos ilegibles.
- `test_punta_a_punta`: dos tickets completos con un modelo falso (respuestas fijas del
  planner, ejecutor, escéptico y reflector) sobre el CLI, los hooks, git y el reporte
  reales. El primero falla checks, escéptico y prueba manual, escala y deja una lección
  que se aprueba y se implementa; en el segundo el error vuelve y el reporte lo muestra
  como "falló estando implementada". Atrapa lo que se rompe entre piezas.

Documentos de diseño:

| Documento | Contenido |
|---|---|
| `docs/superpowers/specs/2026-07-28-ia-harness-engineering-design.md` | La spec: decisiones D1–D13, contratos, ciclo, verificación |
| `docs/superpowers/plans/harness-advance.md` | Plan de esta versión: origen en Harness² y decisiones DA1–DA9 |
| `docs/hook-payloads.md` | Payloads reales de los hooks, capturados con una sonda |
| `docs/superpowers/specs/2026-11-02-reporte-y-aprendizaje-design.md` | Reincidencia, lección implementada y reporte: qué se decidió y por qué |
| `docs/superpowers/plans/2026-11-02-reporte-y-aprendizaje.md` | Plan de esa versión (8 tareas) |

## Estructura del repositorio

```
├── harness/                  harness genérico → ~/.claude/
│   ├── agents/               skeptic.md, reflector.md, curador.md
│   ├── commands/             /ticket-abrir, /fase, /fase-pausa, /fase-ok, /fase-fallo, /hallazgo*, /hallazgo-hecho,
│   │                         /biblioteca-curar, /curacion-ok, /curacion-no, /curacion-editar
│   ├── hooks/                check_rules.py (PostToolUse), gate_phase.py (Stop), cli.py, report.py, lib/
│   └── skills/               ticket-loop, task-planner
├── profiles/                 un perfil por proyecto → <proyecto>/.claude/
│   └── crud-api/
├── tests/                    suite unittest del harness
├── docs/                     spec, planes y payloads de hooks
├── historico/                archivos de partida, ya migrados
├── task-plannerv2.md         fuente del planner v3
├── registrar_hooks.py        fusiona los hooks en settings.json; lo llama deploy.ps1, no se despliega
└── deploy.ps1                despliegue a ~/.claude y al proyecto
```

## Pendientes conocidos

Menores abiertos:

- La sección Fases del reporte es larga con datos reales: lista todas las fases, las
  razones del escéptico van sin recortar y "reglas más violadas" mezcla warnings con
  errores.

Límites conocidos de los checks y del diff (revisión del paso 4, 03-11-2026):

Orden acordado de lo que sigue (hechos: el paso 1, el reporte y las reincidencias; el
paso 2, el test de punta a punta, que destapó que `run-checks` no registraba sus fallos;
el paso 3, el registro de hooks por `deploy.ps1` y `HARNESS_STOP=off`; el paso 4, los
checks estructurales del primer perfil de proyecto, ajustados contra su repo real; y
el paso 5, la curación de la biblioteca con señales, curador y
aprobación humana. Sin caducidad por fecha, a propósito: la señal es el uso, y la
decisión, humana):

6. **Backlog** (03-11-2026): hechos los menores que afectaban la verificación y el
   escéptico con otro modelo de Claude (solo hay
   Claude: Sonnet por defecto, Opus si el ejecutor es Sonnet). Tickets en paralelo se
   descartó por ahora: no ocurre en el trabajo diario (hay un solo `current.json` por
   proyecto).
