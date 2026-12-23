# IA Harness — documentación técnica

Referencia para quien mantiene el harness o lo adapta: arquitectura, CLI, contratos,
perfiles y desarrollo. Para **usarlo** (instalar, abrir tickets, aprobar hallazgos, leer
el reporte), ve al [README](../README.md).

## Índice

- [Arquitectura: tres planos](#arquitectura-tres-planos)
- [Anfitriones: Claude Code y ZCode](#anfitriones-claude-code-y-zcode)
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
harness/                    → se despliega a ~/.claude/ o a ~/.zcode/    (genérico, cambia raro)
profiles/<proyecto>/        → se despliega a <proyecto>/.claude/         (todo lo del stack)
<proyecto>/.harness/        → estado de ejecución por ticket             (crece con cada ticket)
<proyecto>/.claude/biblioteca/ → lecciones aprobadas                     (crece, se versiona)
```

- **El harness genérico no conoce ningún stack.** Un test (`TestSeparacionDePlanos`)
  falla si `harness/` menciona términos como VB.NET, Web Forms o jQuery. Todo eso va
  al perfil.
- **Los hooks se registran una sola vez, globalmente** (`~/.claude/settings.json` o
  `~/.zcode/cli/config.json`), pero no hacen nada si el proyecto no tiene
  `.claude/rules.json`. Adoptar un proyecto nuevo es crearle un perfil.

## Anfitriones: Claude Code y ZCode

El harness corre en dos herramientas de agentes. Todo lo que cambia entre ellas vive
en `harness/hooks/lib/anfitrion.py`: el resto del código no sabe en cuál corre, y lo
que hace en Claude Code es lo que siempre hizo.

| | Claude Code | ZCode |
|---|---|---|
| Se instala en | `~/.claude/` | `~/.zcode/` |
| Hooks registrados en | `~/.claude/settings.json` | `~/.zcode/cli/config.json`, con `hooks.enabled: true` |
| `PostToolUse` le hace llegar la violación al modelo | stderr y exit 2 | stdout `{"additionalContext": …}` y exit 0 |
| `Stop` con un subagente en vuelo | No bloquea: el payload trae `background_tasks` | Bloquea una vez por turno: el payload no trae `background_tasks`, así que el bloqueo avisa que no se relance el subagente |
| Agentes del proyecto | `<proyecto>/.claude/agents/` | copia generada en `<proyecto>/.zcode/agents/` |
| Modelo del escéptico | se pasa al invocarlo | se fija en la definición del agente, al desplegar |
| Herramientas de búsqueda | `Grep`, `Glob` | no existen: se busca con `Bash` |
| La configuración de hooks | se recarga al guardar | se lee al abrir la sesión |

**Qué anfitrión corre.** `anfitrion.actual()` mira primero `HARNESS_ANFITRION`, para
que una prueba o un despliegue lo fijen sin instalar nada; si no, la carpeta donde
está instalado el harness (bajo `~/.zcode` es ZCode); si no se puede saber (el repo
fuente), Claude Code. Un valor de la variable que no es un anfitrión no cuenta.

**El perfil no se mueve.** `<proyecto>/.claude/` es la fuente para los dos: `rules.json`,
`agents/`, `checks/`, `prueba_asistida.json` y `biblioteca/`. ZCode carga los agentes
del proyecto desde otra carpeta, así que recibe copias:

- `.zcode/agents/<agente>.md` la genera `anfitrion.sincronizar_agentes` desde
  `.claude/agents/<agente>.md`: el mismo cuerpo, con el frontmatter traducido
  (`tools: Read, Grep, Glob` pasa a `tools: Read, Bash`), el modelo que fijó el
  despliegue y una marca de generado. La corren `deploy.py` y `open-ticket`. Un
  archivo de esa carpeta sin la marca es del humano y no se toca; una copia cuya fuente
  ya no existe se quita. La fuente es la que se edita: una lección que cambia un agente
  cambia `.claude/`.
- El probador con las herramientas prohibidas va a la carpeta de agentes del anfitrión
  (ver [Estado en disco y contratos](#estado-en-disco-y-contratos)).
- Las copias quedan fuera de la huella de la fase: son piezas que ya están por su
  fuente.

**Los prompts tienen una sola fuente.** Comandos y skills escriben la invocación del
CLI con un único literal, `python "$HOME/.claude/hooks/cli.py"`; al desplegar para
ZCode se reemplaza por `python3 "$HOME/.zcode/hooks/cli.py"` (`python` en Windows).
Un test vigila que no haya otra forma escrita, porque el reemplazo es exacto.

**El modelo del escéptico.** En Claude Code se pasa al invocar al subagente y lo elige
`modelo-esceptico`. ZCode no admite modelo en la invocación: juzga con el `model:` de
la definición del `skeptic` instalado, que escribe el despliegue. Allí `sonnet`,
`opus`, `haiku` o `inherit` significan "el de la sesión", así que al escéptico
conviene fijarle uno concreto (`proveedor/modelo`, con el nivel de razonamiento
opcional después de `$`). `modelo-esceptico` avisa si hereda o si juzga con la misma
familia que el ejecutor.

**Desplegar.** `deploy.py` corre en cualquier sistema y en los dos anfitriones
(`-Anfitrion claude` o `zcode`). `deploy.ps1` sigue siendo el de Claude Code en Windows
y no cambió: con `-Anfitrion claude`, `deploy.py` hace lo mismo.

```bash
# el harness genérico
python3 deploy.py -Anfitrion zcode -ModeloEsceptico <cuenta/modelo>
# el harness y el perfil en un proyecto
python3 deploy.py -Anfitrion zcode -Proyecto ~/proyectos/mi-api -Perfil <perfil> \
  -ModeloEjecutor <cuenta/modelo> -ModeloEsceptico <cuenta/modelo>
```

Para ZCode, además de copiar, reescribe la ruta del CLI en comandos y skills, adapta
el frontmatter de los agentes y genera los `.zcode/agents/` del proyecto. Registra los
hooks como `type: "process"`, con el intérprete por ruta absoluta, para que no dependan
del `PATH` que herede el hook.

**Límites en ZCode** (09-12-2026):

- **Solo lectura por prompt.** El reflector y el curador buscan con `Bash`, así que su
  "solo lectura" es una instrucción y no un bloqueo técnico.
- **El gate y los subagentes.** ZCode corre los subagentes en segundo plano y no los
  nombra en `Stop`: el gate bloquea una vez por turno mientras se espera a uno.
- **El escéptico es global.** El modelo se fija al desplegar. Un `esceptico.modelo` del
  perfil que no coincide con el instalado es un error con remedio, nunca se ignora.
- **El interruptor de emergencia.** No está verificado que `HARNESS_STOP=off` llegue
  al hook cuando ZCode se abre desde el Dock de macOS, donde la app no hereda el
  entorno de la terminal. Lo que sí funciona sin esa variable: `/fase-pausa` (una fase
  `pausada` no bloquea) y poner `hooks.enabled` en `false` en la configuración, que
  pide abrir una sesión nueva.

Los contratos de los hooks, con los payloads capturados en cada anfitrión, están en
[hook-payloads.md](hook-payloads.md).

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

`<CLI> <subcomando>`, donde `<CLI>` es `python "$HOME/.claude/hooks/cli.py"` en Claude
Code y `python3 "$HOME/.zcode/hooks/cli.py"` en ZCode (`python` en Windows). Todos
aceptan `--project <ruta>`; si no se indica, se usa el proyecto del directorio actual.

| Subcomando | Qué hace |
|---|---|
| `open-ticket --nroticket --desarrollador --fecha DD-MM-YYYY --perfil [--ticket-id]` | Crea el ticket y fija `ticket_context.json`. Sin `--ticket-id`, el id es `<prefijo_ticket>-<nroticket>`: el prefijo lo declara el perfil en `rules.json` (`"prefijo_ticket": "LON"`; `""` deja el número solo) y, si no lo declara, es `ISR`. Se rechaza si la fase activa está corriendo, incluso con el mismo id. Avisa, sin bloquear, si falta o es inválido `.claude/prueba_asistida.json`. En ZCode, regenera en `.zcode/agents/` los agentes del perfil |
| `resumen-plan` | Solo lectura. Lo que decide el plan del ticket activo en cada fase: los checks que corren (los `checks_obligatorios` del perfil más los que pide el plan), si lleva prueba manual, los reintentos y de qué depende; avisa de las fases que se cierran sin prueba manual o sin ningún check y de los anclajes `verificado` que no existen, trae lo que dijo la auditoría (sin auditar, sin objeciones, o las objeciones sin resolver) y dice si el plan está sin aprobar, aprobado o cambiado desde la aprobación |
| `record-auditoria --archivo` | Registra lo que dijo el `auditor` del plan del ticket activo, atado a la huella del plan que juzgó (`auditoria_plan.json`). Rechaza una auditoría que no cumple su contrato, la de otro ticket, una segunda auditoría del mismo plan y cualquiera pasado el tope de 3 rondas desde la última aprobación. Dice si hay que corregir y auditar de nuevo (y cuántas rondas quedan) o si el plan va al humano |
| `aprobar-plan [--sin-auditar <motivo>]` | El humano aprueba el plan del ticket activo (`/plan-ok`). Valida el plan, imprime el mismo resumen y agrega a `plan_aprobado.json` la huella del plan, la fecha y qué dijo la auditoría. Se rechaza con un anclaje `verificado` que no existe, y con un plan que el auditor no revisó salvo `--sin-auditar <motivo>`, que solo decide el humano. Aprobar un plan que no cambió no agrega nada |
| `open-fase --fase fase_N` | Abre una fase, o reanuda una `pausada` sin gastar intento. Una fase `escalado` no se abre: la reabre el humano con `reabrir-fase`. Rechaza la apertura si el plan no está aprobado o cambió desde que se aprobó. Rechaza la apertura si una fase de `depende_de` no está aprobada, o si otra fase está corriendo (hay que pausarla o cerrarla). Valida el plan, incluidas las `citas` contra `ticket.md`, e imprime la ruta del requerimiento. La primera vez escribe `base.json` (el commit de apertura y lo que ya estaba sin commitear) e imprime la base del cambio |
| `record-probador --archivo` | Registra lo que el probador vio en cada paso `agente` del guion (`{"pasos": [{numero, resultado, visto}]}`, con `resultado` en `pasa`, `falla`, `simulado`, `no ejecutado` o `bloqueado`). Solo en `esperando_humano` y con un guion que tenga pasos del probador. Rechaza, sin cambiar nada, si falta o sobra un paso o si una `falla` no dice qué se vio. Escribe `probador.json` en el intento. Con alguna `falla` registra el fallo con origen `probador` (paso, esperado y visto) y la fase pasa a `en_correccion` **sin gastar un intento del plan**: suma uno a `intento_actual` y uno a `max_reintentos`, así que nunca escala. Tope de 2 devoluciones por fase; pasado el tope la falla solo se imprime y decide el humano. Sin fallas la fase sigue en `esperando_humano`. Siempre sale con 0 si el archivo es válido |
| `pausar-fase [--motivo]` | Pausa la fase activa (solo desde `en_ejecucion`, `en_correccion` o `en_verificacion`) y guarda el motivo en `pausas`. No toca el intento ni el historial de fallos. En `pausada`, `record-veredicto` y `generar-prueba` se rechazan |
| `reabrir-fase [--fase fase_N] --motivo <texto> [--intentos N]` | El humano devuelve al ciclo una fase `escalado` (`/fase-reabrir`): suma `--intentos` (1 por defecto) a `max_reintentos`, abre el intento siguiente en `en_correccion` y anota fecha, motivo e intento en `reaperturas`. No toca el `historial_fallos`. Sin `--fase` reabre la fase activa. Se rechaza sin motivo, si la fase no está `escalado`, si otra fase está corriendo, o si el plan no está aprobado o cambió desde que se aprobó. Rearma `cierre.md` |
| `validate --contrato <nombre> --archivo <ruta>` | Valida un JSON contra su contrato (`plan`, `checks`, `veredicto`, `fase_state`, `ticket_context`, `hallazgos`, `prueba_asistida`). Con `plan`, si junto al archivo hay un `ticket.md`, cada cita de `fases[].citas` tiene que aparecer textual en él |
| `run-checks [--ensayo] [--aceptar-sin-verificar <motivo>]` | Corre los checks de la fase —los `checks_obligatorios` del perfil y los `checks_deterministas` del plan, cada uno una vez— y escribe `checks.json`. Se rechaza, sin gastar intento, si el plan cambió desde que se aprobó. Con errores bloqueantes registra el fallo (origen `check`), suma el intento o escala, y sale con 1. **Regla de parada:** si alguno de esos checks ya había hecho fallar la entrega del intento anterior, la fase escala aunque queden intentos, y la razón del fallo lo dice (`repite el fallo del intento anterior en: …`); el intento que abre una reapertura no se compara con el anterior. Con `--ensayo` corre lo mismo sin entregar: escribe `ensayo.json` en vez de `checks.json`, no toca el intento ni el estado, lista los fallos y avisa de los que repetirían; solo en `en_ejecucion` o `en_correccion`, hasta 3 por intento, y sale con 0, 1 o 3 igual que la entrega. Si ninguno falló pero alguno no pudo correr (`error_check`), el resultado es `no_verificado` y sale con 3, sin gastar intento ni avanzar, salvo que el humano pase `--aceptar-sin-verificar` con su motivo, que queda en `sin_verificar_aceptado`. Si no, deja la fase en `en_verificacion`. Guarda en `checks.json` la `huella_cambio` (los archivos del cambio de la fase, medido contra `base.json`, y el sha256 de cada uno) y el `base_commit`, y agrega un `warning` `verificacion_tocada` por cada pieza de verificación que la fase tocó sin que el plan la nombre. Cada regla declarativa que corrió y no encontró nada deja su línea `ok` (`sin hallazgos en N archivo(s) del cambio (grupo X)`): así `checks.json` dice qué se revisó y no solo qué falló. Al entregar, anota en los fallos del intento anterior qué cambió desde entonces (`correccion_aplicada`: `cambió: …; nuevo: …`), que es lo que `cierre.md` muestra como corrección |
| `record-veredicto --archivo [--modelo-esceptico]` | Registra el veredicto del escéptico; si rechaza, incrementa el intento. Se rechaza si el plan cambió desde que se aprobó. Solo en `en_verificacion` y con el `checks.json` del intento; si el código cambió desde `run-checks` lo rechaza nombrando los archivos, sin gastar intento. `--modelo-esceptico` guarda en `juicio_esceptico.modelo` qué modelo juzgó |
| `modelo-esceptico --ejecutor <modelo\|desconocido>` | Imprime con qué modelo debe juzgar el escéptico, para que quien juzga no comparta los puntos ciegos de quien hizo el trabajo. Manda el `esceptico` de `.claude/ajustes.json` si el humano lo fijó; si no, `esceptico.modelo` de `rules.json` (un alias de Claude o `proveedor/modelo`). Sin él: en Claude Code, `sonnet`, salvo que el ejecutor ya sea Sonnet (entonces `opus`); en ZCode, el `model:` del `skeptic` instalado, porque la invocación no admite modelo. En ZCode avisa si el escéptico hereda el de la sesión o juzga con la misma familia que el ejecutor, y es un error con remedio si el perfil fija un modelo que el instalado no usa |
| `modelo-agente <auditor\|probador\|reflector\|curador>` | Imprime el modelo que `.claude/ajustes.json` fija para ese subagente, para pasarlo en `model` al invocarlo; no imprime nada si vale el de su definición (lo dice por stderr). En ZCode nunca imprime: la invocación no admite modelo, y avisa si los ajustes piden uno. Con `esceptico` remite a `modelo-esceptico` |
| `ajustes [clave=valor ...] [--restablecer]` | Sin argumentos, muestra los topes del ciclo y el modelo de cada subagente con su valor vigente y el de fábrica. Con `clave=valor`, valida y escribe `.claude/ajustes.json`; `clave=defecto` quita uno y `--restablecer` los quita todos. Con un valor inválido no escribe nada. Cambiar es del humano: exige que haya tecleado esos mismos valores en `/harness-ajustes` |
| `generar-prueba --pasos-json` | Valida los pasos (`paso`, `esperado`, `quien` = `agente`\|`humano`; un `agente` lleva `esperado`; un `humano` explícito lleva `motivo`; sin `quien` es `humano`), escribe `prueba_manual.md` y `prueba_pasos.json`, y cuenta los pasos del probador. Avisa, sin rechazar, si hay pasos `agente` y falta el setup, el setup es inválido, o `prueba_asistida.json` dice `"navegador": null` (el probador corre entonces solo los de consulta o API) |
| `setup-prueba [--navegador <s> \| --sin-navegador] [--base <s> \| --sin-base] [--ambiente] [--prohibida <h>]...` | Sin opciones, muestra la configuración de la prueba asistida. Con ellas, exige decidir navegador **y** base, valida y escribe `.claude/prueba_asistida.json`. `--ambiente` y `--prohibida` solo con `--base`. Rechaza un proyecto sin `.claude/rules.json` |
| `record-manual --resultado ok\|fallo [--paso --observacion] [--aceptar-cambio <motivo>]` | Registra la prueba manual. Un `ok` se rechaza si el plan cambió desde que se aprobó, o si el código cambió desde `run-checks`, salvo que el humano pase `--aceptar-cambio` con su motivo, que queda en `prueba_manual.cambio_posterior`. Un `fallo` entra siempre. Con `ok`, avisa sin rechazar si el guion tenía pasos del probador y falta `prueba_asistida.md`, o si ese reporte tiene pasos `falla` |
| `doctor [--project] [--settings <ruta>] [--fuente <carpeta del harness>]` | Diagnóstico de solo lectura del anfitrión donde está instalado: Python, git, piezas instaladas, hooks en la configuración del anfitrión (`hooks.enabled` incluido en ZCode), perfil, checks estructurales declarados, `checks_obligatorios` (que existan; avisa si el perfil no declara ninguno), `rutas_de_verificacion` (avisa si el perfil no dice dónde están sus pruebas), cómo se llaman los tickets (`prefijo_ticket`), git y `.gitignore` del proyecto, prueba asistida y fase activa. Con `--fuente`, compara lo instalado con el repositorio del harness (en ZCode, contra la fuente tal como se instala allí). En ZCode revisa además que el escéptico no herede el modelo de la sesión y que los agentes del perfil estén generados en `.zcode/agents/`. Cada línea es `ok`, `aviso` o `falla` con su remedio; sale con 1 si hay alguna `falla` |
| `record-hallazgos --archivo [--ticket --fase]` | Registra la propuesta del reflector. Solo sobre una fase `aprobada` o `escalado`; con `--ticket --fase`, sobre una fase ya cerrada. Cada reapertura abre una ronda: los hallazgos que el humano ya resolvió en las rondas anteriores se conservan y los nuevos llevan su `ronda` |
| `resolver-hallazgo --id <hN\|TICKET/fase_N/hN> --decision ok\|no\|editar [--texto] [--motivo] [--nueva \| --reincide <ref>]` | Resuelve un hallazgo y lo escribe en la biblioteca. `--nueva` ignora el `reincide` del reflector; `--reincide` fija la lección a la que reincide. Solo valen con `ok` o `editar`, y no juntos. Una reincidencia aprobada no crea entrada: agrega una línea `falló` a la original |
| `hallazgo --texto [--dimension] [--componente] [--ticket --fase]` | Hallazgo humano, en la fase activa; entre tickets, en la fase de `--ticket --fase` (que debe haberse abierto) |
| `hallazgo-hecho --id <TICKET/fase_N/hN> --nota [--pieza <ruta>]...` | Marca una lección aprobada como implementada (`- **implementada**: <fecha> · <nota>`). Solo acepta la referencia completa; si ya estaba marcada, reemplaza la marca e imprime la anterior. Con `--pieza` registra además la versión nueva de cada archivo cambiado, con la lección como motivo, y la suma a la nota (`· <ruta> vN`). Una `--pieza` que no es un archivo del proyecto rechaza todo, sin marcar la lección |
| `registrar-pieza --pieza <ruta> --nota [--leccion <TICKET/fase_N/hN>]` | Registra en `.claude/piezas.json` el estado actual de una pieza (agente, `rules.json`, check) como versión nueva. Si el archivo no cambió desde la última versión no sube el número. Para cambios que no vienen de una lección; los que sí, van con `hallazgo-hecho --pieza` |
| `cierre [--ticket --fase]` | Rearma `cierre.md` de la fase activa, o de la indicada, y lo imprime. Vale también para una fase sin cerrar, que sale marcada como tal |
| `estado [--json]` | Dónde quedó el ticket activo y qué sigue, leído solo de `.harness/`: cómo está el plan (sin plan, sin auditar, con objeciones, auditado, cambiado tras aprobarse o aprobado), cada fase con su estado e intento, a quién le toca (`agente` o `humano`) y el siguiente paso; además el último fallo, el motivo de la pausa o de la reapertura, los ensayos gastados y cuántos hallazgos siguen sin resolver. No escribe nada y siempre sale con 0; un `plan.json` o un `fase_state.json` ilegible se dice en la hoja. Es lo que imprime el hook `SessionStart`, y `record-hallazgos` cierra con su línea `Siguiente paso:` |
| `hallazgos-pendientes` | Lista los hallazgos sin resolver de todos los tickets; siempre sale con 0 |
| `reconstruir-biblioteca` | Regenera `INDEX.md` desde las entradas |
| `senales-biblioteca [--json]` | Solo lectura. Por lección: `usos` (planes de este clon que la anclan; un ancla a una lección fusionada cuenta para su destino), `ultimo_uso`, `rutas_ausentes` (rutas de la señal y la lección que no coinciden por sufijo con ningún archivo del proyecto: los que git rastrea y los nuevos que no ignora, para que una ruta recién creada no cuente como ausente; `null` sin git), `fallas`, `implementada`; y `ultima_curacion` |
| `record-curacion --archivo <propuesta>` | Valida la propuesta del curador y la guarda en `.harness/curacion.json` (+ `curacion.md`). Rechaza refs fuera de `entradas/` (diciendo adónde fueron si se retiraron), una ref en dos acciones y fusiones que mezclan implementadas con no implementadas. Reemplaza las acciones `propuesto` anteriores, conserva las resueltas; los ids `cN` nunca se reutilizan. No exige ticket |
| `resolver-curacion --id <cN> --decision ok\|no\|editar [--texto] [--senal] [--quitar <ref>]... [--motivo]` | Aplica, corrige y aplica, o rechaza una acción. `no` exige `--motivo` y lo agrega a `biblioteca/curacion-rechazada.md`. `editar`: en una fusión `--texto`, `--senal` y `--quitar` (no el destino, y deben quedar 2 refs); en una retirada, `--motivo`. Falla sin escribir si una ref ya no está en `entradas/` o la ancla el plan del ticket de `current.json` mientras alguna de sus fases no esté aprobada |
| `consumo [--ticket] [--desde DD-MM-YYYY] [--hasta DD-MM-YYYY] [--json]` | Solo lectura. Tiempo, llamadas y tokens gastados hasta ahora, por ticket, tramo, papel, modelo y esfuerzo. Es el comando `/consumo`. Ver [Registro de consumo](#registro-de-consumo) |
| `report [--json]` | Reporte de solo lectura del proyecto: lecciones, hallazgos, fases y piezas. Sin `.harness/` ni biblioteca sale con 0 y cada sección dice que no hay datos. Cómo leerlo: [Cómo leer el reporte](../README.md#cómo-leer-el-reporte) |

## Estado en disco y contratos

```
<proyecto>/.harness/
├── current.json                       ticket y fase activos
└── tickets/ISR-110722/
    ├── ticket.md                      el requerimiento
    ├── ticket_context.json            nroticket, desarrollador, fecha, perfil
    ├── plan.md / plan.json            el plan (humano / máquina)
    ├── auditoria_plan.json            rondas del auditor: huella del plan juzgado y objeciones
    ├── plan_aprobado.json             aprobaciones del plan: huella, fecha y auditoría de cada una
    └── fase_1/
        ├── fase_state.json            estado, intento_actual, max_reintentos, historial_fallos, pausas
        ├── base.json                  commit de apertura y lo que ya estaba sin commitear
        ├── base_sucios/               copia de esos archivos, tal como estaban al abrir
        ├── hallazgos.json / .md       propuestas del reflector y decisiones
        ├── cierre.md                  hoja derivada: encontrado, corregido, aprendido, piezas
        └── intento_1/
            ├── resultado.md           lo que hizo el ejecutor, con evidencia
            ├── ensayo.json            el último ensayo de checks del ejecutor (no cuenta)
            ├── ensayos.json           todos los ensayos del intento: lo que se corrigió antes de entregar
            ├── checks.json            hechos de los scripts
            ├── piezas.json            con qué versión del agente, reglas y checks corrió
            ├── cambio.diff            el diff de la fase, escrito por run-checks
            ├── prueba_manual.md       guion de clics
            ├── prueba_pasos.json      los mismos pasos, con su quien, para el probador
            ├── prueba_asistida.md     lo que corrió el probador, paso por paso
            ├── probador.json          el resultado por paso, registrado por record-probador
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
el despliegue copia el perfil encima de `.claude/` y lo pisaría; lo vigila un test.

Las `prohibidas` son además un bloqueo técnico. `setup-prueba` genera el probador del
proyecto en la carpeta de agentes del anfitrión
(`<proyecto>/.claude/agents/probador.md` en Claude Code,
`<proyecto>/.zcode/agents/probador.md` en ZCode): el probador genérico con las
`prohibidas` sumadas a `disallowedTools` y una marca de generado. El anfitrión prefiere
el agente del proyecto al global del mismo nombre, así que el despliegue, que pisa el
global, no quita el bloqueo. `open-ticket` lo regenera si falta o quedó distinto del
genérico (por ejemplo, tras un despliegue). Sin `prohibidas` el archivo generado se
borra. Un `probador.md` del proyecto sin la marca es del humano: no se toca y se avisa.
Cada prohibida es un nombre de herramienta, sin comas ni espacios. Ningún perfil trae
un `agents/probador.md`, por la misma razón que el JSON.

### La evidencia va atada al cambio

`run-checks` guarda en `checks.json` la `huella_cambio`: un objeto
`{archivo: sha256}` con cada archivo del cambio de la fase, incluidos los nuevos sin
rastrear (`null` si el proyecto no tiene git; entonces no se compara nada).
`record-veredicto` y `record-manual --resultado ok` la recalculan y rechazan si
cambió, nombrando los archivos: lo que juzgó el escéptico y lo que probó el humano
tiene que ser el mismo código que pasó los checks. No cuentan como cambio de la fase
`.harness/`, `.claude/biblioteca/`, `.claude/prueba_asistida.json`, `.claude/ajustes.json`,
`.claude/agents/probador.md` ni, en ZCode, `.zcode/agents/`: los dos últimos son
copias que el harness escribe con la fase abierta. Por eso los archivos de trabajo del
ciclo van dentro de `.harness/`.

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
`error_check` `base_de_fase` y mide contra HEAD: sale `no_verificado`, porque lo
commiteado desde entonces quedó sin revisar. Una fase abierta antes de que
existiera `base.json` también se mide contra HEAD. El hook `PostToolUse` sigue
comparando contra HEAD: es autocorrección mientras se edita, no la verificación.

### El plan se aprueba y queda congelado

`plan.json` decide las perillas de la verificación de cada fase: qué checks pide
además de los obligatorios, si lleva prueba manual (`prueba_manual.requerida`) y
cuántos reintentos tiene. Lo escribe el planner, así que no se ejecuta hasta que el
humano lo aprueba: `aprobar-plan` (`/plan-ok`) guarda en
`tickets/<id>/plan_aprobado.json` la huella del plan y la fecha, y `open-fase`
rechaza un plan sin aprobar.

```json
{ "aprobaciones": [ { "sha256": "<huella del plan>", "fecha": "02-12-2026",
                      "auditoria": "aprobada", "rondas_auditoria": 2 } ] }
```

`auditoria` es lo que el humano tenía delante al aprobar: `aprobada`,
`con_objeciones` o `sin_auditar` (y entonces también `sin_auditar_motivo`).

Vale la última aprobación, y solo para el plan tal como está. Si `plan.json` cambia
después —un `criterio_exito` más fácil tras un rechazo, una prueba manual que
desaparece, más reintentos—, `open-fase`, `run-checks`, `record-veredicto` y
`record-manual --resultado ok` lo rechazan sin gastar intento, hasta que el humano lo
apruebe de nuevo o el archivo vuelva a como estaba. Un `record-manual --resultado
fallo` entra siempre. La lista conserva todas las aprobaciones: es la historia de
cuántas veces cambió el plan.

La huella (`harness/hooks/lib/plan_aprobado.py`) es el sha256 del contenido en forma
canónica: reescribir el JSON con otra sangría u otro orden de claves no es un cambio.
Un ticket abierto antes de esta versión no tiene aprobación ni auditoría: se aprueba
una vez con `/plan-ok sin-auditar <motivo>` y sigue.

### El plan se audita antes de llegar al humano

Dos controles, uno barato y uno caro, antes de `/plan-ok`:

**Los anclajes `verificado` existen.** `verificado` quiere decir "lo leí en el
código". `harness/hooks/lib/anclajes.py` comprueba cada uno: `ref` es
`archivo[:línea[-línea]]` desde la raíz del proyecto, el archivo tiene que existir y
tener esa línea. Lo revisan `validate --contrato plan`, `resumen-plan` y
`aprobar-plan`. No se revisan los anclajes `por_confirmar` ni los de una fase que ya
se abrió: su código ya cambió. Que exista no prueba que diga lo que el plan supone;
eso es del auditor.

**Un auditor sin el historial del planner.** El subagente `auditor`
(`harness/agents/auditor.md`, solo lectura) recibe rutas —`ticket.md`, `plan.json`,
`plan.md`, `rules.json`, la raíz del proyecto— y nunca la conversación ni el
razonamiento de quien planificó. Devuelve objeciones con evidencia:

```json
{ "ticket_id": "TK-1042", "aprobado": false, "objeciones": [
  { "fase_id": "fase_1", "tipo": "requerimiento_sin_cubrir",
    "detalle": "Ninguna fase muestra el mensaje de error del campo vacío",
    "evidencia": "ticket.md: \"Si se guarda vacío mostrar…\"" } ] }
```

`tipo` es uno de `requerimiento_sin_cubrir`, `fuera_de_alcance`,
`criterio_no_verificable`, `anclaje_no_sostiene`, `supuesto_sin_marcar`,
`verificacion_insuficiente` u `orden_de_fases`; `fase_id` es una fase del plan o
`plan`. Aprueba solo con la lista vacía.

`record-auditoria` guarda cada ronda en `tickets/<id>/auditoria_plan.json` con la
huella del plan que juzgó (`harness/hooks/lib/auditoria_plan.py`). De ahí salen tres
reglas que no dependen de ningún prompt:

- **Un plan que cambia vuelve a estar sin auditar**: la ronda vale para su huella.
- **El mismo plan no se audita dos veces**: repetir hasta que apruebe no es auditar.
- **El ir y venir tiene tope**: 3 rondas (`MAX_RONDAS`; el proyecto puede fijar otro
  con `rondas_auditoria` en sus ajustes) desde la última aprobación
  del humano. Al llegar, el planner deja de corregir y las objeciones que queden van
  al humano en `resumen-plan`.

El auditor no aprueba el plan: lo aprueba el humano, que puede hacerlo con objeciones
sin resolver (queda `"auditoria": "con_objeciones"`). Lo que `aprobar-plan` no acepta
es un plan que nadie auditó, salvo que el humano lo diga con
`/plan-ok sin-auditar <motivo>`; es lo que necesita, una vez, un ticket abierto antes
de esta versión.

### Lo que protege un mecanismo y no el prompt

Tres cosas que antes solo pedían las skills las aplica, en Claude Code, el hook
`guard_state.py` (`PreToolUse` de `Edit`, `Write`, `MultiEdit`, `NotebookEdit`, `Bash` y
`PowerShell`). Las reglas viven en `harness/hooks/lib/guardia.py`. Bloquea con exit 2
y el motivo por stderr, que es lo que el modelo lee.

**1. El estado lo escribe solo el CLI.** No se editan a mano, ni se pisan desde la
terminal (una redirección, `sed -i`, `rm`, `mv`, `tee`, `Set-Content`, un
`write_text`…): `current.json`, `humano.json`, `ticket_context.json`,
`ticket_state.json`, `plan_aprobado.json`, `auditoria_plan.json`, `fase_state.json`,
`base.json`, `base_sucios/`, `hallazgos.json`, `curacion.json`, `cierre.md`, `marcas.jsonl`, `consumo.json`,
`checks.json`, `ensayo.json`, `ensayos.json`, `probador.json`, `piezas.json`, `cambio.diff` y `veredicto.json`, dentro de `.harness/`;
todo `.claude/biblioteca/`, y `.claude/ajustes.json`. `ticket.md` queda protegido desde que su plan está
aprobado. Lo que el agente escribe para entregarle algo al CLI tiene otro nombre
(`*_entrada.json`, `propuesta_*.json`, `plan.json`, `resultado.md`) y no se toca.

En la terminal la guardia mira **a dónde apunta la escritura**, no si el comando nombra
el archivo. Bloquea cuando un archivo de estado es el destino de una redirección, un
argumento de un comando que escribe, borra o mueve (también dentro de `bash -c "…"`), o
una ruta entre comillas en un comando con código que escribe. Leer el estado, copiarlo
a otro lado o citarlo en un texto no se bloquea. Si el destino sale de una variable
(`> $f`, `xargs rm`) no se puede saber a dónde apunta, y entonces basta con que el
comando nombre un archivo de estado.

**2. Las decisiones del humano las toma el humano.** `human_mark.py`
(`UserPromptSubmit`) reescribe `.harness/humano.json` en cada mensaje del humano: la
sesión y, si el mensaje es un comando con barra, su nombre y sus argumentos. Un
mensaje que no es un comando deja la marca vacía, así que una aprobación vale para
ese turno y no para el siguiente. Antes de dejar correr uno de estos subcomandos, la
guardia exige la marca de la misma sesión:

| Subcomando del CLI | Lo tuvo que teclear el humano |
|---|---|
| `aprobar-plan` | `/plan-ok` (con `--sin-auditar`, `/plan-ok sin-auditar …`) |
| `record-manual --resultado ok` | `/fase-ok` |
| `run-checks --aceptar-sin-verificar` | `/fase-sin-verificar` |
| `reabrir-fase` | `/fase-reabrir` (con `--intentos`, `/fase-reabrir … --intentos N`) |
| `resolver-hallazgo --decision ok\|no\|editar` | `/hallazgo-ok`, `/hallazgo-no`, `/hallazgo-editar` |
| `resolver-curacion --decision ok\|no\|editar` | `/curacion-ok`, `/curacion-no`, `/curacion-editar` |
| `hallazgo --texto`, `hallazgo-hecho` | `/hallazgo`, `/hallazgo-hecho` |
| `ajustes clave=valor …`, `ajustes --restablecer` | `/harness-ajustes` con **esos mismos** `clave=valor` (o `--restablecer`) entre sus argumentos |

Un `record-manual --resultado fallo`, ver los ajustes (`ajustes` a secas) y el resto
del ciclo no necesitan marca.

**3. Una fase de solo lectura no modifica el proyecto.** Con la fase en
`en_ejecucion` o `en_correccion`, si sus `herramientas_permitidas` no incluyen `edit`
(o `write`), la guardia no deja editar archivos del proyecto. Los de `.harness/` sí.

**El escéptico y el auditor solo leen**: su frontmatter lleva
`tools: Read, Grep, Glob`.

**Los límites, dichos de frente.** Esto cierra el camino fácil —editar el archivo,
redirigir una salida, correr el subcomando—, que es el que toma un agente apurado. No
es una caja fuerte: un script arbitrario todavía puede escribir en `.harness/`, y un
comando ofuscado puede esconder el subcomando. En ZCode no se registra ninguno de los
dos hooks (ver `docs/hook-payloads.md`) y `doctor` lo avisa. Si la marca fallara
(por ejemplo, una versión del anfitrión que cambie lo que recibe `UserPromptSubmit`) y
tus propios `/plan-ok` quedaran bloqueados, se apaga con la variable de entorno
`HARNESS_MARCA_HUMANA=off`, fijada antes de abrir la sesión; la guardia del estado
sigue activa.

### Ajustes del proyecto

`<proyecto>/.claude/ajustes.json` guarda lo que el proyecto cambia respecto del valor
de fábrica. Lo escribe solo `ajustes`; ningún perfil lo trae, porque el despliegue
copia el perfil sin borrar y lo pisaría. Sin archivo, o con uno inválido, vale lo de
fábrica; uno inválido es `falla` en `doctor` y lo dice `ajustes`.

```json
{"limites": {"ensayos": 5, "devoluciones_probador": 1, "rondas_auditoria": 2},
 "modelos": {"esceptico": "opus", "auditor": "sonnet"}}
```

| Clave | De fábrica | Rango | Dónde se lee |
|---|---|---|---|
| `limites.ensayos` | 3 (`contracts.MAX_ENSAYOS`) | 1–10 | `run-checks --ensayo`, `estado` |
| `limites.devoluciones_probador` | 2 (`contracts.MAX_DEVOLUCIONES_PROBADOR`) | 0–5 | `record-probador`, el guion de `generar-prueba` |
| `limites.rondas_auditoria` | 3 (`auditoria_plan.MAX_RONDAS`) | 1–5 | `record-auditoria`, `resumen-plan`, `estado` |
| `modelos.<rol>` | el `model:` del agente | alias de Claude o `proveedor/modelo` | `modelo-agente`, `modelo-esceptico` |

- **Se leen en cada paso**, no al abrir la fase: un cambio vale desde el siguiente
  subcomando. No cuentan como cambio de la fase, así que tocarlos con una fase abierta
  no invalida los checks ni el veredicto.
- **El modelo es por invocación.** En Claude Code el orquestador pregunta
  `modelo-agente <rol>` (o `modelo-esceptico`) antes de invocar al subagente y pasa lo
  que imprima en `model`; los `.md` instalados no se tocan, así que `doctor --fuente`
  no ve diferencias. En ZCode la invocación no admite modelo: sale de la definición
  del agente, que se fija al desplegar.
- **Por qué no se preguntan al iniciar la sesión**: el reporte cruza rechazos por
  modelo y fases entre sí. Un valor que cambia de una sesión a otra sin quedar escrito
  deja esa comparación sin sentido.
- **El esfuerzo de razonamiento no es un ajuste**: con `proveedor/modelo` va en el
  nombre (`$low`, `$high`, `$max`); con los alias de Claude el harness no lo fija.
- **El ejecutor no está**: es un agente del perfil, y su `model:` vive en el proyecto.

### El estado está en disco

Una sesión larga arrastra la conversación de las fases anteriores, y una que compacta
se queda con un resumen. Ninguna de las dos cosas hace falta para seguir: el plan
aprobado, el estado y el historial de fallos de cada fase, los checks, los veredictos y
los cierres están en `.harness/`. `harness/hooks/lib/situacion.py` lo junta en una
hoja corta —plan, fases, a quién le toca, siguiente paso— que sale por tres lados:

- el subcomando `estado` (y el comando `/estado`), en los dos anfitriones;
- el hook `session_start.py` (`SessionStart`), solo en Claude Code: la imprime al
  abrir, al reanudar, tras `/clear` y tras compactar, y Claude Code la agrega al
  contexto. Calla si no hay ticket activo. Al arrancar la hoja dice que es contexto y
  no una orden; tras compactar, que manda sobre lo que el modelo recuerde;
- `record-hallazgos`, que al cerrar del todo una fase imprime el siguiente paso: si
  hay otra fase, abrirla en una sesión nueva.

El texto del siguiente paso para una fase en ciclo es el mismo que cita el hook
`Stop` al bloquear. Si la fase en ciclo la conducía otra sesión, la hoja lo avisa: la
sesión nueva no la toma hasta que corre un paso del ciclo (`/fase fase_N`).

En ZCode el hook no se registra (ver `docs/hook-payloads.md`): la skill manda a correr
`estado` al empezar una sesión, que es una instrucción y no un mecanismo.

### El requerimiento va por referencia

`ticket.md` se guarda tal cual y el ejecutor y el escéptico reciben su ruta, no un
resumen. Cada fase de `plan.json` puede llevar `citas`: frases del ticket copiadas
literalmente (nombres, mensajes, valores, ejemplos). `validate` y `open-fase`
rechazan el plan si una cita no aparece textual en `ticket.md`; solo se perdonan
espacios y saltos de línea. El campo es opcional: los planes anteriores siguen
siendo válidos.

### Registro de consumo

Cada paso del ciclo agrega una línea a `.harness/tickets/<id>/marcas.jsonl`: hora, paso,
tramo que queda abierto, sesión y herramienta. Los tramos son `plan`, `fase_N` y
`reflexion fase_N`. En cada marca se recalcula `consumo.json`, así que una fase
abandonada conserva sus cifras. Solo se guardan números, nunca texto de la conversación.

Hay dos tiempos: **reloj**, lo que duró el tramo sin las pausas (sale de las marcas, con
las esperas incluidas), y **activo**, sumando los huecos de hasta 5 minutos entre llamadas
al modelo. Las llamadas, el modelo, el esfuerzo y los tokens los da un lector por
herramienta. Hoy hay uno, el de Claude Code (`lib/lector_claude.py`), que lee los registros
de `~/.claude/projects/` (o de `CLAUDE_CONFIG_DIR`); Claude Code los borra a los 30 días y
lo ya guardado se conserva. **ZCode no tiene lector:** mide el reloj y el resto sale "sin
datos". Un fallo al leer nunca frena un paso del ciclo.

El gasto de una fase aparece al cerrarla (en la salida y en `cierre.md`), el del ticket al
cerrar su última fase, y `report` suma el proyecto. Lo que se converse de otra cosa en la
misma sesión con un tramo abierto se le suma.

El dinero es opcional: con `<proyecto>/.claude/precios.json` se agrega el costo estimado.

```json
{ "modelos": { "nombre-del-modelo": {
    "entrada": 3.0, "cache_escrita": 3.75, "cache_leida": 0.3, "salida": 15.0 } } }
```

Son precios por millón de tokens (los de arriba son de ejemplo) y el nombre es el que
muestra el informe. Un modelo sin precio queda sin costo.

### Una fase no debilita lo que la verifica

`run-checks` agrega un `warning` `verificacion_tocada` por cada archivo de
verificación que la fase modificó sin que el plan lo nombre (en `titulo`, `pasos`,
`anclajes` o `criterio_exito`, por ruta o por nombre de archivo). Siempre cuentan
`.claude/rules.json` y `.claude/checks/*`. Los tests del proyecto los declara el
perfil en `rules.json`, con patrones tipo glob relativos al proyecto:

```json
"rutas_de_verificacion": ["tests/*", "*.Tests/*"]
```

Un perfil que no las declara deja a los tests del proyecto sin esa vigilancia, y
`doctor` lo avisa. Es un aviso y no un bloqueo: un script no distingue un test corregido de uno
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
  primeros 12 caracteres del sha256 del archivo, igual con LF que con CRLF. La de un
  check cubre también sus datos: los archivos vecinos con su mismo nombre y otra
  extensión (`normas.py` y `normas.dat`). Cambiar los datos cambia el check, así que
  queda como `vN + cambios sin registrar` hasta que se registre; la foto los lista en
  `datos`.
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
`record-hallazgos`, `resolver-hallazgo`, `hallazgo` y `hallazgo-hecho` de esa fase, y
con `reabrir-fase`, que deja escrito el motivo de cada reapertura. Un
archivo ausente o ilegible no lo detiene: esa parte sale sin datos. Si no se puede
escribir, el comando avisa y termina igual, porque el estado ya quedó guardado.

### Estados de una fase

Una fase pasa por: `pendiente` → `en_ejecucion` → `en_verificacion` →
`esperando_humano` → `aprobada`, con `en_correccion` entre intentos y `escalado` al
agotar los reintentos. Desde cualquier estado en ciclo (`en_ejecucion`,
`en_correccion`, `en_verificacion`) se puede pasar a `pausada` y volver al estado
de antes; `pausada` no bloquea el hook `Stop`.

`escalado` tampoco lo bloquea: ahí el turno tiene que volver al humano, y un `Stop`
que lo impidiera sería un bucle. Lo que frena la fase es el CLI: en `escalado` no se
abre (`open-fase`), no corre checks, no se aprueba, y las fases que dependen de ella
no arrancan. La única salida es `reabrir-fase`, que es decisión del humano
(`/fase-reabrir <motivo>`): devuelve la fase a `en_correccion` con los intentos que él
dé, sin borrar el historial. Si esos intentos también se agotan, vuelve a escalar.

Una fase también escala antes de agotar los intentos cuando el mismo check
bloqueante hace fallar dos entregas seguidas: lo decide `run-checks` comparando los
ids contra el `checks.json` del intento anterior. Para que eso no castigue un
descuido, el ejecutor puede ensayar antes de entregar (`run-checks --ensayo`), que
no cuenta. Que no cuente como intento no lo borra: cada ensayo queda en
`intento_N/ensayos.json`, el escéptico y el reflector lo reciben como evidencia, `cierre.md` lista lo
"atrapado ensayando" con cómo quedó al entregar, y `report` cuenta lo corregido así,
en total y por versión del agente. Sin eso, una fase que entrega limpia porque
ensayó antes no dejaría de qué aprender. Los rechazos del escéptico y de la prueba manual no se comparan así: su
razón es texto, y ahí la regla de parada sigue siendo criterio del orquestador.

Los contratos están en `harness/hooks/lib/contracts.py` y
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
  "checks_obligatorios": ["sintaxis_web", "mi_build"],
  "grupos": { "sintaxis_web": ["no_fetch"] },
  "esceptico": { "modelo": "opus" }
}
```

`checks_obligatorios` lista los checks o grupos que corren en **toda** fase. El plan
los elige el mismo modelo cuyo trabajo se verifica, así que solo puede agregar checks
(`checks_deterministas`), nunca quitar uno de estos. Un nombre que no existe es un
`error_check` en `run-checks` y una `falla` en `doctor`, que también avisa si el
perfil no declara ninguno.

`prefijo_ticket` es opcional y dice cómo se llaman los tickets del proyecto:
`open-ticket` arma el id como `<prefijo_ticket>-<número>` (con `""`, el número solo).
Un perfil que no lo declara usa `ISR`, el prefijo con el que nació el harness, para
que los proyectos ya desplegados no cambien de ids.

`esceptico.modelo` es opcional y fija el modelo del escéptico para el proyecto: un
alias de Claude (`haiku`, `sonnet`, `opus` o `fable`) o `proveedor/modelo`, con el
nivel de razonamiento opcional después de `$`. Sin él, en Claude Code juzga Sonnet, u
Opus si el ejecutor ya es Sonnet. En ZCode el modelo sale de la definición del agente:
el valor tiene que coincidir con el del `skeptic` instalado, y si no, `modelo-esceptico`
falla diciendo con cuál desplegar de nuevo (ver
[Anfitriones](#anfitriones-claude-code-y-zcode)).

Severidad: `error` bloquea; `warning` se reporta en `checks.json` y el escéptico
decide si importa. Un check nuevo conviene que entre como `warning` y se promueva a
`error` cuando se confirme que no da falsos positivos.

**Check estructural**: un `.py` en `checks/` que expone
`run(project_root, archivos_modificados, ctx) -> list[dict]`. Cada resultado es
`{"id", "resultado": "ok"|"fallo", "severidad": "error"|"warning", "detalle"}`. Si el
check revienta, se registra como `error_check`: un bug del harness no debe parecer un
bug del código, así que no gasta intento. Un check que `rules.json` declara pero cuyo
`.py` no existe también es `error_check`: pasar en silencio haría creer que se verificó.

**Un check que no corrió no es un "ok".** Si no hay fallos bloqueantes pero sí algún
`error_check`, `checks.json` sale con `resultado: "no_verificado"` y `run-checks`
termina con **exit 3**: la fase se queda donde estaba y no se gasta intento. Se
arregla lo que le impidió correr (el compilador que falta, el `.py` sin desplegar, la
base de la fase) y se repite. Si no se puede, lo decide el humano con
`/fase-sin-verificar <motivo>`:
`run-checks --aceptar-sin-verificar "<motivo>"` deja la fase en `en_verificacion` y
guarda `sin_verificar_aceptado: {"motivo", "checks"}` en `checks.json`, que el
escéptico lee: lo que ese check debía comprobar sigue sin comprobar. La opción no
tapa un fallo bloqueante.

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
de la solución si la fase tocó el backend). El perfil `lonja` trae tres más cortos, en
Python puro: `pruebas.py` (corre `unittest`), `aceptacion.py` (juega partidas y compara
la salida con la esperada; sabe qué ticket es por `ctx["nroticket"]`) y
`normas_casa.py` (revisa convenciones del proyecto, un hallazgo por violación; su
lógica va empaquetada porque la prueba necesita que no se pueda leer desde el proyecto).

**Agente ejecutor**: un `.md` con frontmatter `name` y `description` que conoce los
patrones del stack. Si el perfil tiene varios, cada fase del plan dice cuál la
ejecuta (`agente_ejecutor`).

## Usarlo con otro modelo que no sea Claude

El harness ya corre en **ZCode** sin adaptador (ver
[Anfitriones](#anfitriones-claude-code-y-zcode)). Los caminos de abajo siguen valiendo
para Claude Code con modelos que no son Claude y para cualquier otra herramienta.

El harness tiene dos capas, y solo una depende de Claude Code:

| Capa | Archivos | ¿Depende de Claude Code? |
|---|---|---|
| **Núcleo determinista** | `harness/hooks/cli.py`, `harness/hooks/lib/`, `rules.json`, `checks/`, contratos JSON | **No.** Es Python 3.12 sin dependencias; lo puede invocar cualquier agente o una persona |
| **Prompts** | `harness/agents/*.md`, `harness/skills/*/SKILL.md`, `harness/commands/*.md`, agentes del perfil | **No en su contenido.** Son instrucciones en Markdown que sirven como *system prompt* de cualquier modelo. El frontmatter (`model: opus`, `tools:`) sí es de Claude Code |
| **Cableado** | Registro de hooks en la configuración del anfitrión, subagentes con contexto aislado, comandos `/…`, carga de skills | **Sí.** Es lo que hay que reproducir en la otra herramienta; ZCode ya lo trae |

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
- En ZCode, o con `HARNESS_ANFITRION=zcode`, responde al revés: exit 0 y el motivo en
  un JSON `{"additionalContext": …}` por stdout, que es lo único que ese anfitrión le
  hace llegar al modelo (`docs/hook-payloads.md`).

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
documentos apuntan al lugar donde despliegues `harness/hooks/`; ajústalas si usas otro
(`deploy.py -Anfitrion zcode` ya las reescribe para ZCode).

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
- La misma orden corre sola en GitHub Actions (`.github/workflows/tests.yml`) en cada
  pull request y en `main`, sobre Windows, Linux y macOS con Python 3.12. Un test que
  arma una ruta con `/`, fija `python3` o busca una ruta de Windows dentro de un JSON
  (donde las barras van duplicadas) pasa en un sistema y falla en otro: ahí es donde
  se ve.
- El harness no se valida a sí mismo: los hooks detectan el repo fuente y salen en silencio.

Tests que protegen el diseño:

- `TestSeparacionDePlanos`: `harness/` no menciona ningún stack.
- `TestReferenciasDelHarness`: toda skill, subagente, subcomando y comando nombrado en
  `harness/**/*.md` existe.
- `test_ningun_perfil_trae_biblioteca`: el despliegue nunca puede pisar la biblioteca
  de un proyecto.
- `test_documentacion`: el README menciona cada comando de `harness/commands/`, este
  documento cada subcomando de `cli.py`, ningún encabezado `## ` se repite entre los
  dos, los dos README dicen cómo se instala en cada anfitrión, y la estructura de este
  documento nombra lo que hay en el repo, y solo eso.
- `test_anfitrion` y `test_deploy`: lo que cambia entre Claude Code y ZCode vive en
  `lib/anfitrion.py`; `deploy.py` instala en cada anfitrión y, con Claude Code, deja
  los mismos archivos que `deploy.ps1`. Comandos y skills escriben la invocación del
  CLI de una sola forma, para que el despliegue pueda reescribirla.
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
| `docs/hook-payloads.md` | Payloads reales de los hooks en cada anfitrión, capturados con una sonda, y cómo responde cada uno a lo que un hook devuelve |
| `docs/superpowers/specs/2026-11-02-reporte-y-aprendizaje-design.md` | Reincidencia, lección implementada y reporte: qué se decidió y por qué |
| `docs/superpowers/plans/2026-11-02-reporte-y-aprendizaje.md` | Plan de esa versión (8 tareas) |

## Estructura del repositorio

```
├── harness/                  harness genérico → ~/.claude/ (Claude Code) o ~/.zcode/ (ZCode)
│   ├── agents/               skeptic.md, auditor.md, reflector.md, curador.md, probador.md
│   ├── commands/             los /comandos: /ticket-abrir, /fase…, /harness-setup, /harness-ajustes, /harness-doctor
│   ├── hooks/                check_rules.py (PostToolUse), gate_phase.py (Stop), cli.py, report.py,
│   │                         guard_state.py (PreToolUse), human_mark.py (UserPromptSubmit) y
│   │                         session_start.py (SessionStart), solo en Claude Code
│   │   └── lib/              estado, contratos, checks, doctor y anfitrion.py
│   └── skills/               ticket-loop, task-planner
├── profiles/                 un perfil por proyecto → <proyecto>/.claude/
│   ├── crud-api/             API CRUD en .NET
│   └── lonja/                juego de cartas en Python: el perfil de la prueba del harness
├── tests/                    suite unittest del harness
├── docs/                     tecnico.md, hook-payloads.md, spec y planes
│   └── pruebas/lonja/        la prueba con Lonja: plan, bitácora, reglas, referencia y tickets
├── README.md                 guía de uso, en español
├── README-english.md         guía de uso, en inglés
├── task-plannerv2.md         fuente del planner v3
├── registrar_hooks.py        fusiona los hooks en la configuración del anfitrión; lo llaman deploy.py y deploy.ps1, no se despliega
├── deploy.py                 despliegue en cualquier sistema: Claude Code o ZCode
└── deploy.ps1                despliegue a ~/.claude y al proyecto (Claude Code en Windows)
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

7. **ZCode** (08 y 09-12-2026): el harness corre en ZCode. Verificado en vivo: el
   `additionalContext` de `check_rules.py` le llega al modelo, el `matcher` de
   `PostToolUse` se dispara al editar, `Stop` llega sin `background_tasks` con un
   subagente en vuelo, y `CLAUDE_CODE_SESSION_ID` coincide con `session_id`. Sin ver en
   vivo todavía: que el motivo de `gate_phase.py` (exit 2 en `Stop`) le llegue al
   modelo, que `HARNESS_STOP=off` llegue al hook con ZCode abierto desde el Dock, y un
   ticket real de punta a punta. Los límites de hoy están en
   [Anfitriones](#anfitriones-claude-code-y-zcode). Queda para después: fijar el modelo
   del escéptico por proyecto en ZCode, hoy es global, y probar `permissionMode: plan`
   para que la solo lectura del reflector y del curador sea un bloqueo técnico.
