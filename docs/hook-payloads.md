# Payloads reales de los hooks

> Capturados con `harness/hooks/probe_hook.py`, una sonda temporal que guarda en
> `probe-out/` lo que el anfitrión le entrega a un hook. **Los hooks del harness deben
> usar estos nombres de campo, no los asumidos en el plan.**
>
> - **Claude Code**: el 28-07-2026, sobre Windows 11 con Python 3.12. El
>   `background_tasks` de `Stop`, el 27-11-2026.
> - **ZCode**: el 08-12-2026 (`Stop`, con y sin un subagente en vuelo) y el 09-12-2026
>   (`PostToolUse` de `Edit`), sobre macOS con ZCode 4.1.2 y Python 3.14.
>
> Cómo re-capturar si algo cambia en una versión futura: registrar `probe_hook.py`
> junto a los hooks del harness, para `PostToolUse` y `Stop`, en la configuración del
> anfitrión (`~/.claude/settings.json` o `~/.zcode/cli/config.json`); editar cualquier
> archivo, terminar un turno y leer `probe-out/`. En ZCode hay que abrir una sesión
> nueva después de tocar la configuración: no se recarga en caliente.

El harness registra los mismos dos hooks en los dos anfitriones: `check_rules.py` en
`PostToolUse` y `gate_phase.py` en `Stop`. Leen los mismos nombres de campo. En Claude
Code registra además `guard_state.py` en `PreToolUse` y `human_mark.py` en
`UserPromptSubmit`, cuyos payloads **todavía no están capturados**
([más abajo](#pretooluse-y-userpromptsubmit-sin-capturar)), y `session_start.py` en
`SessionStart`, [también sin capturar](#sessionstart-sin-capturar). Lo que
cambia es cómo se registran y cómo un hook le responde al modelo:
[los dos anfitriones, lado a lado](#los-dos-anfitriones-lado-a-lado).

## Claude Code (Windows 11, Python 3.12)

### `PostToolUse`

```json
{
  "session_id": "80ff9241-df53-46db-9660-bff846460605",
  "transcript_path": "C:\\Users\\<usuario>\\.claude\\projects\\<proyecto>\\<session>.jsonl",
  "cwd": "C:\\ruta\\al\\IA harness",
  "prompt_id": "2c14db29-7597-4918-b9fd-f9e8d89db210",
  "permission_mode": "acceptEdits",
  "effort": { "level": "medium" },
  "hook_event_name": "PostToolUse",
  "tool_name": "Write",
  "tool_input": {
    "file_path": "C:\\...\\disparo-sonda.txt",
    "content": "..."
  },
  "tool_response": {
    "type": "create",
    "filePath": "C:\\...\\disparo-sonda.txt",
    "content": "...",
    "structuredPatch": [],
    "originalFile": null,
    "userModified": false
  },
  "tool_use_id": "toolu_018Gda1c6TzKCx3wJ6QAevcm",
  "duration_ms": 41
}
```

Campos que usa `check_rules.py`:

| Campo | Uso |
|---|---|
| `tool_input.file_path` | Ruta absoluta del archivo tocado. **Confirmado.** |
| `cwd` | Directorio de la sesión. Ver desvío 1 abajo. |
| `hook_event_name`, `tool_name` | Solo informativos; el `matcher` de `settings.json` ya filtra por herramienta |

Notas:

- El payload es el **mismo objeto** para `Write`, `Edit` y `MultiEdit`; `tool_input`
  cambia de forma (`content` vs. `old_string`/`new_string`), pero `file_path` está en
  los tres. El harness solo lee `file_path` y el archivo en disco, así que esa
  diferencia no lo afecta.
- `tool_response.structuredPatch` traería el parche, pero el harness **no** lo usa:
  obtiene el cambio con `git diff`, que refleja el estado real del archivo
  independientemente de cuántas ediciones lo hayan tocado en el turno.
- Los hooks se aplican **sin reiniciar la sesión**: al guardar `settings.json` el
  siguiente evento ya los ejecuta. Esto vale para desarrollo del harness.
- Con exit 2, el **stderr** vuelve al modelo. Es el camino que usa `check_rules.py`
  para exigir la corrección.

### `Stop`

```json
{
  "session_id": "80ff9241-df53-46db-9660-bff846460605",
  "transcript_path": "C:\\Users\\<usuario>\\.claude\\projects\\...\\<session>.jsonl",
  "cwd": "C:\\ruta\\al\\IA harness",
  "prompt_id": "2c14db29-7597-4918-b9fd-f9e8d89db210",
  "permission_mode": "acceptEdits",
  "effort": { "level": "medium" },
  "hook_event_name": "Stop",
  "stop_hook_active": false,
  "last_assistant_message": "…texto completo del último mensaje del asistente…",
  "background_tasks": [],
  "session_crons": []
}
```

Campos que usa `gate_phase.py`:

| Campo | Uso |
|---|---|
| `stop_hook_active` | Indicador de reentrada. **Confirmado**, y con ese nombre exacto. Si es `true`, salir con 0 de inmediato o se produce un bucle |
| `cwd` | Único punto de partida disponible para resolver el proyecto: este payload **no** trae ninguna ruta de archivo |
| `background_tasks` | Si trae un subagente con `status: "running"`, el hook no bloquea. Ver abajo |
| `session_id` | Se compara con la sesión que conduce la fase (`sesion` en `.harness/current.json`). Si son distintas, el hook no bloquea. Ver abajo |

**Qué sesión conduce la fase.** Claude Code le pone a cada comando de shell la
variable `CLAUDE_CODE_SESSION_ID` (comprobado el 27-11-2026: su valor es el mismo
`session_id` que trae el payload de `Stop` de esa sesión). `open-fase` y `run-checks`
la anotan en `current.json`, así que conduce la fase la última sesión que corrió uno
de los dos. El hook solo le exige cerrar el ciclo a esa sesión: una segunda sesión
abierta en el mismo proyecto para consultar algo no tiene ciclo que cerrar, y si
corriera `run-checks` le pisaría la fase a la otra. Si falta cualquiera de los dos
datos (un CLI corrido fuera de Claude Code, un `current.json` anterior), bloquea como
siempre. La variable no está documentada: si una versión futura la quita, el hook
vuelve solo a ese comportamiento.

`background_tasks` con algo corriendo (capturado el 27-11-2026, una entrada por tarea):

```json
[
  { "id": "a1c6734a796fdfbd9", "type": "subagent", "status": "running",
    "description": "Espera de 90 segundos", "agent_type": "general-purpose" },
  { "id": "b322jltpk", "type": "shell", "status": "running",
    "description": "Wait 60 seconds", "command": "python -c \"import time; time.sleep(60)\"" }
]
```

Notas:

- Con un subagente en vuelo el turno termina igual y `Stop` se dispara, aunque el
  agente no tenga nada que hacer salvo esperar. Bloquear ahí solo gasta un turno:
  la sesión se reactiva sola cuando el subagente termina. Por eso `gate_phase.py`
  sale con 0 si alguna tarea es `type: "subagent"` y `status: "running"`.
- Una tarea `type: "shell"` **no** cuenta: una API levantada para la prueba puede
  quedar viva toda la sesión y apagaría el gate. No se capturó ningún otro valor de
  `status`; cualquier cosa distinta de `"running"` bloquea como siempre.

- `last_assistant_message` viene completo. **No usarlo:** juzgar el texto del modelo
  es exactamente el tipo de verificación blanda que el harness reemplaza por estado
  en disco.
- El evento se dispara al terminar el turno del agente principal. Un subagente no
  puede observar el `Stop` de su controlador — por eso la captura de este payload se
  hizo en la sesión principal y no se delegó.

### `PreToolUse` y `UserPromptSubmit` (sin capturar)

> **Esto sale de la documentación de hooks de Claude Code, leída el 11-12-2026, no de
> una captura.** Es la única parte de este archivo que no se comprobó con la sonda.
> Lo primero que hay que hacer tras desplegar es capturarlos y corregir lo que difiera.

Lo que usan `guard_state.py` y `human_mark.py`, y de dónde sale cada dato:

| Campo | Uso | Respaldo |
|---|---|---|
| `tool_name` | `Edit`, `Write`, `MultiEdit`, `NotebookEdit`, `Bash`, `PowerShell` | Capturado en `PostToolUse` para `Write`; el resto, documentación. `PowerShell` y `NotebookEdit` no están documentados: si el nombre fuera otro, esa herramienta quedaría sin guardia, no bloqueada |
| `tool_input.file_path` | El archivo que se va a editar | Capturado en `PostToolUse` |
| `tool_input.notebook_path` | Lo mismo para `NotebookEdit` | **Supuesto**, sin documentar |
| `tool_input.command` | El comando de `Bash` | Documentación |
| `session_id`, `cwd` | Con qué sesión se compara la marca; dónde está el proyecto | Capturados en `PostToolUse` y `Stop` |
| `prompt` (`UserPromptSubmit`) | La línea que tecleó el humano | Documentación: para un comando propio llega **como se tecleó** (`/plan-ok sin-auditar …`), no expandida |

Cómo responden:

- **`PreToolUse` niega la herramienta con exit 2**; el stderr es el motivo que ve el
  modelo. Con exit 0 y sin salida la llamada sigue su flujo normal de permisos. La
  forma JSON (`hookSpecificOutput.permissionDecision: "deny"`) es equivalente; el
  `decision: "block"` de arriba está en desuso para este evento.
- **`PreToolUse` también corre dentro de los subagentes** (ahí trae `agent_id` y
  `agent_type`, que el harness no usa).
- **`UserPromptSubmit` no admite `matcher`** y corre en cada mensaje. Lo que imprime
  por stdout entra al contexto del modelo: `human_mark.py` no imprime nada.
- **`UserPromptSubmit` no es prueba de que tecleó un humano.** También lo disparan
  las tareas programadas, las iteraciones de `/loop`, los avisos de subagentes en
  segundo plano y los mensajes entre sesiones. Ninguno de esos empieza por
  `/plan-ok` salvo que el humano lo haya dispuesto así; una skill que invoca el
  propio modelo **no** dispara este evento.
- **No documentado:** si `PreToolUse` corre y puede negar con la sesión en
  `bypassPermissions`. Si no corriera, en ese modo la guardia no existe.

Qué capturar para cerrar esto: un `PreToolUse` de `Edit`, de `Bash` y de `PowerShell`,
y un `UserPromptSubmit` de un comando propio con argumentos (`/plan-ok sin-auditar x`).
Si `/plan-ok` quedara bloqueado por una diferencia con lo escrito aquí, la marca se
apaga con `HARNESS_MARCA_HUMANA=off` mientras se corrige.

**ZCode:** admite los eventos `PreToolUse` y `UserPromptSubmit` (ver "La
configuración de los hooks"), pero no se capturó qué reciben ni cómo se niega una
herramienta: en `PostToolUse` un exit 2 corta el turno en vez de avisar. Por eso
`registrar_hooks.py` no registra allí estos dos hooks, y `doctor` avisa que en ZCode
el estado y las decisiones del humano se protegen solo por el prompt.

### `SessionStart` (sin capturar)

> **Esto también sale de la documentación de hooks de Claude Code, leída el
> 11-12-2026, no de una captura.** Hay que capturarlo tras desplegar, igual que los
> dos de arriba.

`session_start.py` imprime la hoja del subcomando `estado` cuando hay un ticket
activo. Lo que usa, y de dónde sale:

| Campo | Uso | Respaldo |
|---|---|---|
| `cwd` | Dónde está el proyecto | Capturado en `PostToolUse` y `Stop` |
| `session_id` | Saber si la fase en ciclo la conducía otra sesión | Capturado en `PostToolUse` y `Stop` |
| `source` | Cómo arrancó la sesión: `startup`, `resume`, `clear`, `compact` o `fork`. Con `compact` cambia la última línea de la hoja | Documentación |

Cómo responde:

- **El stdout con exit 0 entra al contexto del modelo** antes del primer mensaje. La
  forma JSON (`hookSpecificOutput.additionalContext`) es equivalente; el harness usa
  la primera.
- **Tope de 10.000 caracteres**: por encima, Claude Code guarda la salida en un
  archivo y deja una vista previa. La hoja recorta títulos y razones de fallo y queda
  muy por debajo.
- **No puede bloquear.** Con exit 2 la sesión arranca igual y el stderr lo ve solo el
  usuario. Por eso el hook, ante cualquier error, sale con 0 y sin texto.
- **El `matcher` casa con `source`.** Se registra con `""`, que casa con todos: corre
  al abrir, al reanudar, tras `/clear` y tras compactar.
- **No documentado:** si el usuario ve en la interfaz lo que el hook imprime, y si el
  evento corre dentro de los subagentes. Si corriera, el subagente recibiría la hoja
  de más: no cambia nada en disco.

Qué capturar para cerrar esto: un `SessionStart` con `source` `startup` y otro con
`compact`.

**ZCode:** admite el evento, pero no se capturó qué recibe ni cómo le llega al modelo
lo que imprime (en `PostToolUse` no es el stdout plano, es `additionalContext`). No se
registra allí: el estado se pide con el subcomando `estado`, que la skill manda a
correr al empezar una sesión.

## ZCode (macOS, ZCode 4.1.2)

Además de la sonda se leyó el CLI que trae la app (`zcode.cjs`, v0.18.3), porque
hay comportamientos que un payload no muestra. Lo que viene de ahí está marcado
**leído en el runtime**, con el nombre de la función que lo decide; lo demás se
capturó o se comprobó en vivo.

### `PostToolUse`

Capturado el 09-12-2026 después de un `Edit`, con los textos largos recortados:

```json
{
  "cwd": "/Volumes/…/harness-advance",
  "hookEventName": "PostToolUse",
  "mode": "guarded",
  "sessionId": "sess_bc06f21a-1812-431a-9d3b-307926a0ef5a",
  "timestamp": "2026-12-09T15:44:04.483Z",
  "toolCallId": "call_61f12cc48c1b4bc7974f1a78",
  "toolInput": {
    "file_path": "/Volumes/…/harness-advance/tests/test_hook_gate_phase.py",
    "old_string": "RAIZ = Path(__file__).resolve().parents[1]\n…",
    "new_string": "RAIZ = Path(__file__).resolve().parents[1]\n…",
    "replace_all": false
  },
  "toolName": "Edit",
  "toolResponse": {
    "filePath": "/Volumes/…/harness-advance/tests/test_hook_gate_phase.py",
    "oldString": "…",
    "newString": "…",
    "originalFile": "import json\nimport os\n…",
    "structuredPatch": [ { "oldStart": 9, "oldLines": 13, "newStart": 9, "newLines": 16,
                           "lines": ["…"] } ],
    "userModified": false,
    "replaceAll": false,
    "matchStrategy": "exact",
    "matchCandidateCount": 1
  },
  "toolResultPreview": "{\"filePath\": \"…\"}",
  "traceId": "8d3a3137-c8e4-4b31-b1e8-7cb6d394d1be",
  "turnId": "turn_1ab8323d-3c38-4fd3-9e6a-afd42740fbfd",
  "hook_event_name": "PostToolUse",
  "permission_mode": "guarded",
  "session_id": "sess_bc06f21a-1812-431a-9d3b-307926a0ef5a",
  "transcript_path": "/var/folders/…/T/zcode-hook-…/transcript.jsonl",
  "transcriptPath": "/var/folders/…/T/zcode-hook-…/transcript.jsonl",
  "tool_name": "Edit",
  "tool_input": { "…": "igual que toolInput" },
  "tool_use_id": "call_61f12cc48c1b4bc7974f1a78",
  "tool_response": { "…": "igual que toolResponse" }
}
```

Notas:

- Es el objeto interno de ZCode (`camelCase`: `toolName`, `toolInput`,
  `toolResponse`…) más, al final, los alias de Claude Code (`tool_input`, `tool_name`,
  `tool_use_id`, `tool_response`, `session_id`, `permission_mode`,
  `hook_event_name`, `transcript_path`). El harness lee los de siempre.
- `tool_input.file_path` llega absoluta. **Confirmado en vivo el 08-12-2026:** un
  archivo de `/tmp/harness-vivo` se juzgó con el perfil de ese proyecto aunque `cwd`
  era la carpeta del repo del harness (desvío 1).
- No trae `prompt_id`, `effort` ni `duration_ms`. Trae `timestamp`, `traceId` y
  `turnId`. `tool_use_id` tiene la forma `call_…`. `mode` / `permission_mode` valió
  `build` y `guarded`.
- **El `matcher` es una lista exacta de herramientas** cuando solo tiene letras,
  números, `_` y `|`; con otro carácter se trata como expresión regular (leído en el
  runtime, `matchesHookMatcher`). `Edit|Write|MultiEdit` cubre `Edit` y `Write`.
  ZCode cuenta además `ApplyPatch` como `Write` y `Edit` al evaluarlo
  (`hookMatcherToolNamesForTool`). **Confirmado en vivo:** con ese `matcher` el hook
  se disparó para un `Edit`.
- `transcript_path` es un temporario que se escribe para el hook y se borra al
  terminar: no sirve para leerlo después.

### `Stop`

Capturado el 08-12-2026 al terminar el turno **con un subagente (`Explore`) todavía
corriendo en segundo plano**:

```json
{
  "cwd": "/Volumes/…/harness-advance",
  "hookEventName": "Stop",
  "mode": "build",
  "responsePreview": "Subagente lanzado.",
  "responseText": "Subagente lanzado.",
  "sessionId": "sess_2d7ec12f-4a67-48be-b478-f7d39482e022",
  "stopHookActive": false,
  "timestamp": "2026-12-08T13:06:53.973Z",
  "toolCallCount": 1,
  "traceId": "b071910d-8bd7-47d3-81f8-c3ead2e3cdda",
  "turnId": "turn_5a78f0c1-7105-45a6-a141-65dfa8e65b91",
  "hook_event_name": "Stop",
  "permission_mode": "build",
  "session_id": "sess_2d7ec12f-4a67-48be-b478-f7d39482e022",
  "transcript_path": "/var/folders/…/T/zcode-hook-…/transcript.jsonl",
  "transcriptPath": "/var/folders/…/T/zcode-hook-…/transcript.jsonl",
  "last_assistant_message": "Subagente lanzado.",
  "stop_hook_active": false
}
```

Campos que usa `gate_phase.py`:

| Campo | Uso |
|---|---|
| `stop_hook_active` | Indicador de reentrada. Vale `true` en todo `Stop` que sigue a una continuación forzada por un hook dentro del mismo turno (leído en el runtime: `runStopHooks` recibe `stopHookContinuationCount > 0`). Mismo uso que en Claude Code |
| `cwd` | Directorio de la sesión. Única vía para ubicar el proyecto, igual que en Claude Code |
| `session_id` | El mismo id que `CLAUDE_CODE_SESSION_ID` deja en el shell del agente (**confirmado el 09-12-2026**, coinciden en la sesión en curso). Mismo uso que en Claude Code |
| `background_tasks` | **No existe.** El bundle entero no contiene esa cadena |

Notas:

- **`Stop` sí se dispara con un subagente en vuelo, y no dice cuál.** Las dos
  capturas del 08-12-2026 tienen las mismas claves: la de `Subagente lanzado.`, con el
  subagente corriendo, y la de `Subagente terminado.`, el turno que siguió a su aviso.
  En Claude Code `_subagente_en_vuelo` exime al que espera; aquí no tiene con qué, así
  que el gate bloquea y le suma al mensaje una línea: si el siguiente paso ya corre
  en un subagente en segundo plano, no relanzarlo. Terminar el turno ya no se bloquea,
  porque ese `Stop` llega con `stop_hook_active`. Cuesta un bloqueo por turno
  mientras se espera a un subagente (`anfitrion.stop_no_ve_subagentes`).
- Vienen los dos nombres de cada alias (`stop_hook_active` y `stopHookActive`,
  `session_id` y `sessionId`). El harness lee el de Claude Code.
- `last_assistant_message` viene completo. **No usarlo**, por la misma razón que en
  Claude Code.

### Cómo le responde un hook a ZCode

Leído en el runtime (`processHookExecutionResult`, `parseHookStdout`,
`createExitCodeBlockOutput`, `processHookOutput`). Lo que además se confirmó en vivo
está dicho.

- **Exit 0.** Un stdout vacío, o que no empieza con `{`, no hace nada. Un objeto JSON
  se valida contra el esquema de ZCode, y el que no lo pasa hace fallar al hook
  (`Hook stdout failed HookJSONOutput schema validation`). Las claves del esquema:
  `additionalContext`, `additional_context`, `continue`, `decision` (`approve` o
  `block`), `hookSpecificOutput`, `reason`, `stopReason`, `suppressOutput` y
  `systemMessage`.
- **El `additionalContext` de un `PostToolUse` le llega al modelo**, pegado al
  resultado de la herramienta como `PostToolUse:<herramienta> hook additional
  context: …`. **Confirmado en vivo el 08-12-2026:** el motivo que `check_rules.py`
  imprimió por stdout llegó entero al modelo de la sesión de prueba. Es el camino que
  usa el harness: `{"additionalContext": "…"}` y exit 0.
- **Exit 2.** En `Stop`, el turno no termina: el stderr, recortado a 4000 caracteres,
  vuelve al modelo como `Stop hook additional context: …`. En `PostToolUse`, el turno
  se corta con el stderr como error y **no** le llega al modelo como contexto: por
  eso `check_rules.py` no sale con 2 en ZCode. Que `gate_phase.py` sale con 2 se
  comprobó a mano; que ese motivo le llega al modelo está leído en el runtime, no
  capturado.
- **Tope de continuaciones.** Un hook de `Stop` fuerza a lo sumo 3 continuaciones por
  turno (`shouldContinueAfterStopHooks`, con `stopHookContinuationCount`). Después el
  turno termina aunque el hook siga saliendo con 2.
- **Límites de cada hook**: 60 segundos y 32 KB de salida, por defecto
  (`hooks.timeoutMs` y `hooks.maxOutputBytes` en la configuración).
- **Variables de entorno del hook**: ZCode fija en él `CLAUDE_CODE_SESSION_ID`,
  `CLAUDE_PROJECT_DIR`, `CLAUDE_SESSION_ID`, `ZCODE_PROJECT_DIR` y `ZCODE_SESSION_ID`.

### La configuración de los hooks

Vive en `~/.zcode/cli/config.json`. La escribe `registrar_hooks.py`, que fusiona las
dos entradas sin tocar el resto del archivo.

```json
{
  "hooks": {
    "enabled": true,
    "events": {
      "PostToolUse": [
        { "matcher": "Edit|Write|MultiEdit",
          "hooks": [ { "type": "process",
                       "command": "/ruta/absoluta/python3",
                       "args": ["/Users/<usuario>/.zcode/hooks/check_rules.py"] } ] }
      ],
      "Stop": [
        { "matcher": "",
          "hooks": [ { "type": "process",
                       "command": "/ruta/absoluta/python3",
                       "args": ["/Users/<usuario>/.zcode/hooks/gate_phase.py"] } ] }
      ]
    }
  }
}
```

- **No se recarga en caliente.** Se lee al crear la sesión. **Confirmado el
  08-12-2026:** tras agregar la sonda, la sesión que estaba abierta no la corrió; una
  sesión nueva sí.
- **`hooks.enabled` tiene que ser `true`.** ZCode trae los hooks apagados: sin esa
  clave no corre ninguno (leído en el runtime, `resolveWorkspaceHookRuntimeRoot`: solo
  cuenta un `enabled: true` explícito).
- **Los eventos admitidos son fijos.** Dentro de `hooks.events` solo valen
  `SessionStart`, `UserPromptSubmit`, `PreToolUse`, `PermissionRequest`,
  `PostToolUse`, `PostToolUseFailure` y `Stop`: otro nombre no pasa la validación
  (leído en el runtime).
- Con `type: "process"` el intérprete va aparte y por ruta absoluta, así que el hook
  no depende del `PATH` que herede.

## Los dos anfitriones, lado a lado

| | Claude Code | ZCode |
|---|---|---|
| Dónde se registra | `~/.claude/settings.json` | `~/.zcode/cli/config.json`, con `hooks.enabled: true` |
| Forma de la entrada | `{"type": "command", "command": "python \"…/hooks/x.py\""}` | `{"type": "process", "command": "<intérprete absoluto>", "args": ["…/hooks/x.py"]}` |
| Se recarga en caliente | Sí, al guardar | No: al abrir una sesión |
| `PostToolUse` le hace llegar la violación al modelo | stderr + exit 2 | stdout `{"additionalContext": …}` + exit 0 |
| `Stop` bloquea el turno | stderr + exit 2 | stderr + exit 2, o JSON `{"decision": "block", "reason": …}` |
| `background_tasks` | Sí | No |
| `stop_hook_active` | Sí | Sí |
| `prompt_id`, `effort`, `duration_ms` | Sí | No; trae `timestamp`, `traceId`, `turnId` |
| `transcript_path` | La transcripción de la sesión | Un temporario que se borra al terminar el hook |
| Subagentes | Informados en `Stop` mientras corren | Corren en segundo plano y `Stop` no los nombra |
| Guardia del estado y marca del humano (`PreToolUse`, `UserPromptSubmit`) | Registradas; payload de la documentación, sin capturar | No se registran |
| Estado del ticket al arrancar la sesión (`SessionStart`) | Registrado; payload de la documentación, sin capturar | No se registra: se pide con `estado` |

Lo que cambia entre los dos vive en `harness/hooks/lib/anfitrion.py`: el resto del
harness no sabe en cuál corre.

## Desvíos respecto del plan

Valen para los dos anfitriones.

### 1. El orden de resolución del proyecto estaba invertido (afecta a la Task 9)

El plan proponía `payload.get("cwd") or Path(file_path).parent`. La captura muestra
que **`cwd` es el directorio de la sesión, no el del archivo editado**: en la prueba
se editó un archivo bajo el scratchpad de temporales y `cwd` seguía siendo
la carpeta del repo del harness.

Con el orden del plan, un archivo de otro proyecto —o de fuera de todo proyecto— se
juzgaría con las reglas del proyecto donde arrancó la sesión: falsos positivos, o
peor, aplicar las reglas del stack equivocado.

**Orden correcto:** resolver primero desde el directorio del archivo, y caer a `cwd`
solo si el archivo no está bajo ningún perfil.

```python
raiz = harness.find_project_root(Path(ruta_archivo).parent)
if raiz is None and payload.get("cwd"):
    raiz = harness.find_project_root(payload["cwd"])
```

### 2. `gate_phase.py` no tiene alternativa a `cwd` (afecta a la Task 13)

El payload de `Stop` no incluye ninguna ruta de archivo, así que `cwd` es la única
vía para ubicar el proyecto. No es un problema: el hook `Stop` pregunta por el estado
de la fase activa de la sesión, y la sesión es precisamente lo que `cwd` identifica.
Queda documentado para que nadie intente "arreglarlo" con el desvío 1.
