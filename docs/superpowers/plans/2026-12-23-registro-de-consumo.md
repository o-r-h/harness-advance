# Registro de consumo — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que el harness registre y muestre tiempo, tokens, modelo y esfuerzo por ticket y por fase.

**Architecture:** El CLI anota una marca en cada paso del ciclo, y cada marca dice qué tramo queda abierto. Un lector por herramienta aporta las llamadas al modelo de esas sesiones; el núcleo las reparte por tramo, las guarda y las muestra.

**Tech Stack:** Python 3.12, biblioteca estándar, `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-23-registro-de-consumo-design.md`

## Global Constraints

- Solo biblioteca estándar. Cada prueba se escribe primero y se ve fallar.
- Ningún módulo salvo `lector_claude.py` conoce el formato de Claude Code. El núcleo no nombra modelos ni proveedores.
- Un dato que no hay es `null` y se muestra "sin datos", nunca 0.
- Se guardan cifras, nunca texto de las conversaciones.
- Ningún fallo del consumo cambia el código de salida ni frena un paso del ciclo.
- Rama `feat/registro-de-consumo`; los commits de cada tarea necesitan permiso del humano. No agregar las imágenes borradas o nuevas que hay sin commit en la raíz.
- Nada se despliega a `~/.claude`.

## Review Focus

1. Una línea a medio escribir o ilegible en un registro o en `marcas.jsonl`: se salta y lo demás se cuenta (tareas 1 y 2).
2. Un paso corrido fuera de una sesión (terminal a mano): mide reloj, tokens "sin datos" (tarea 3).
3. Respuestas sintéticas o sin `usage` en el registro: no cuentan como llamada (tarea 2).
4. `precios.json` mal formado o con un precio que falta: informe sin esa cifra y con el motivo (tarea 5).
5. Tickets abiertos antes de este cambio, sin marcas: `/consumo` y `report` dicen "sin datos" y no fallan (tarea 5).

## Archivos

| Archivo | Responsabilidad |
|---|---|
| `harness/hooks/lib/marcas.py` | Escribir, leer y convertir marcas en intervalos |
| `harness/hooks/lib/lector_claude.py` | Llamadas al modelo a partir de los registros de Claude Code |
| `harness/hooks/lib/consumo.py` | Repartir llamadas por tramo, sumar, guardar y dar el texto |
| `harness/hooks/cli.py` | Marcar tras cada paso, mostrar al cerrar, subcomando `consumo` |
| `harness/hooks/lib/{cierre,guardia}.py`, `harness/hooks/report.py` | Sección de consumo y protección |
| `harness/commands/consumo.md` | El comando `/consumo` |

---

### Task 1: Marcas e intervalos

**Files:** Create `harness/hooks/lib/marcas.py`; Test `tests/test_marcas.py`

**Interfaces — Produces:**
- `ARCHIVO = "marcas.jsonl"`
- `anotar(raiz: Path, ticket: str, paso: str, tramo: str | None, sesion: str | None, herramienta: str, hora: datetime | None = None) -> dict` — agrega a `.harness/tickets/<ticket>/marcas.jsonl` la línea `{"hora","ticket","paso","tramo","sesion","herramienta"}`; `hora` en ISO UTC.
- `leer(raiz: Path) -> list[dict]` — las de todos los tickets, ordenadas por hora.
- `intervalos(marcas: list[dict], ahora: datetime) -> list[dict]` — `{"ticket","tramo","sesion","herramienta","inicio","fin","abierto": bool}`.

Regla: cada marca con `tramo` no nulo abre un intervalo, que termina en la primera marca posterior **de la misma sesión** (de cualquier ticket) **o del mismo (ticket, tramo)**. Sin ninguna, termina en `ahora` y es `abierto`.

- [ ] **Step 1: Pruebas que fallan**, con marcas construidas con horas fijas:
  - `test_un_intervalo_termina_en_la_siguiente_marca_de_la_sesion`: A(plan, s1, 10:00), B(None, s1, 10:05) → un intervalo de 300 s.
  - `test_otra_sesion_no_cierra_el_intervalo`: fase_1 en s1 y fase de otro ticket en s2 → dos intervalos que se solapan.
  - `test_retomar_en_otra_sesion_cierra_el_anterior`: (T, fase_1, s1, 10:00), (T, fase_1, s2, 11:00) → el primero acaba a las 11:00.
  - `test_nunca_hay_dos_tramos_abiertos_en_una_sesion`: fase_1, luego otro ticket, misma sesión → el primero cerrado.
  - `test_sin_marca_posterior_queda_abierto_hasta_ahora`.
  - `test_una_linea_ilegible_se_salta`: se escribe `{roto` en el archivo; `leer` devuelve las demás.
- [ ] **Step 2:** `python -B -m unittest tests.test_marcas` → FAIL (no existe el módulo).
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Misma orden → OK.
- [ ] **Step 5:** Commit `feat(consumo): marcas del ciclo e intervalos`.

### Task 2: Lector de Claude Code

**Files:** Create `harness/hooks/lib/lector_claude.py`; Test `tests/test_lector_claude.py`

**Interfaces — Produces:**
- `class SinDatos(Exception)` — su texto es el motivo.
- `llamadas(sesion: str, carpeta: Path | None = None) -> list[dict]` — `{"id","hora","papel","modelo","esfuerzo","entrada","cache_escrita","cache_leida","salida"}`. `carpeta` por omisión: `$CLAUDE_CONFIG_DIR` o `~/.claude`.

Lee `<carpeta>/projects/*/<sesion>.jsonl` y `…/<sesion>/subagents/*.jsonl`. Cuenta las líneas `type == "assistant"` con `message.usage`; `hora` = `timestamp`, `modelo` = `message.model`, `esfuerzo` = `effort`; `entrada/cache_escrita/cache_leida/salida` = `input_tokens / cache_creation_input_tokens / cache_read_input_tokens / output_tokens`. `papel` = `agentType` del `.meta.json` vecino (sin él, `subagente`); en el archivo principal, `orquestador`. Varias líneas con el mismo `message.id` son una llamada: vale la última.

- [ ] **Step 1: Pruebas que fallan**, con registros escritos en una carpeta temporal:
  - `test_una_respuesta_en_varias_lineas_cuenta_una_vez`
  - `test_el_papel_sale_del_tipo_de_subagente` (`skeptic` y `orquestador`)
  - `test_lo_que_no_viene_queda_en_null`: sin `effort` ni `cache_read_input_tokens` → `None`.
  - `test_las_respuestas_sinteticas_y_sin_usage_no_cuentan`: `model == "<synthetic>"` y sin `usage`.
  - `test_una_linea_a_medio_escribir_se_salta`
  - `test_sin_registro_de_la_sesion_dice_el_motivo`: lanza `SinDatos` con el id en el texto.
- [ ] **Step 2:** `python -B -m unittest tests.test_lector_claude` → FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** → OK.
- [ ] **Step 5:** Commit `feat(consumo): lector de los registros de Claude Code`.

### Task 3: Calcular y guardar

**Files:** Create `harness/hooks/lib/consumo.py`; Modify `harness/hooks/lib/guardia.py` (`SOLO_CLI`); Test `tests/test_consumo.py`, `tests/test_hook_guard_state.py`

**Interfaces:**
- Consumes: tareas 1 y 2.
- Produces: `ARCHIVO = "consumo.json"`, `HUECO_ACTIVO_S = 300`
- `calcular(raiz: Path, ticket: str, ahora: datetime) -> dict` — `{"tramos": {tramo: {"reloj_s": int, "activo_s": int | None, "en_curso": bool, "sin_datos": [str]}}, "llamadas": {id: llamada + "tramo"}}`
- `guardar(raiz: Path, ticket: str, ahora: datetime | None = None) -> dict` — calcula y escribe `consumo.json`, conservando las llamadas ya guardadas que el lector ya no devuelve.

Una llamada es del intervalo de su sesión que contiene su hora. `activo_s` suma, por intervalo, los huecos entre llamadas seguidas que no pasan de `HUECO_ACTIVO_S`. Lector según `herramienta` de la marca: `claude` → `lector_claude`; otra → `sin_datos: ["sin lector para <herramienta>"]`.

- [ ] **Step 1: Pruebas que fallan:**
  - `test_cada_llamada_cae_en_un_solo_tramo` (dos tickets, una sesión; la suma de ambos = total del registro)
  - `test_reloj_suma_los_intervalos_sin_las_pausas`
  - `test_activo_ignora_los_huecos_largos`: llamadas a 0, 60 y 1000 s → 60.
  - `test_una_llamada_guardada_no_se_pierde_si_el_registro_desaparece`
  - `test_sin_sesion_hay_reloj_y_no_hay_tokens`: `activo_s is None` y motivo en `sin_datos`.
  - `test_zcode_dice_que_no_tiene_lector`
  - `test_no_guarda_texto_de_la_conversacion`: un texto marcador en el registro no aparece en `consumo.json`.
  - En la guardia: editar `marcas.jsonl` y `consumo.json` se bloquea.
- [ ] **Step 2:** `python -B -m unittest tests.test_consumo tests.test_hook_guard_state` → FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** → OK.
- [ ] **Step 5:** Commit `feat(consumo): reparto por tramo y consumo.json`.

### Task 4: El ciclo deja marcas y muestra el gasto

**Files:** Modify `harness/hooks/cli.py` (`main`, función nueva `_tras_el_paso`), `harness/hooks/lib/cierre.py` (`datos`, `render`), `harness/skills/ticket-loop/references/cerrar-fase.md`; Test `tests/test_cli_consumo.py`

**Interfaces:**
- Consumes: `marcas.anotar`, `consumo.guardar`, `anfitrion.actual()`, `harness.sesion_actual()`.
- Produces: `consumo.texto_de_fase(datos: dict, fase_id: str) -> str`, `consumo.texto_de_ticket(datos: dict) -> str`

`_tras_el_paso(args, codigo)` corre tras `args.func` si `codigo == 0` (para `run-checks`, también 1 y 3), dentro de un `try` que traga todo. Tramo que deja cada paso:

| Paso | Tramo que queda abierto |
|---|---|
| `open-ticket` | ticket nuevo: `plan`; ya abierto: el último tramo no nulo del ticket |
| `record-auditoria`, `resumen-plan` | `plan` |
| `aprobar-plan` | el que había antes de `plan`, si era de una fase; si no, ninguno |
| `open-fase`, `reabrir-fase`, `run-checks`, `record-veredicto`, `generar-prueba`, `record-probador`, `record-manual` | según `fase_state`: `aprobada` o `escalado` → `reflexion fase_N`; si no, `fase_N` |
| `pausar-fase` | ninguno |
| `record-hallazgos` | ninguno, si el abierto en la sesión es esa reflexión; si es otro, ese sigue |
| el resto | no marca |

Tras marcar se guarda el consumo de ese ticket y el del ticket cuyo intervalo se cerró. Si el paso cerró o escaló la fase, o fue `record-hallazgos`, se rearma `cierre.md` (sección `## Consumo`); si la cerró o escaló, se imprime `texto_de_fase`, y si todas las fases del plan están `aprobada`, además `texto_de_ticket`.

- [ ] **Step 1: Pruebas que fallan** (CLI por subprocess, repo temporal, `CLAUDE_CONFIG_DIR` y `CLAUDE_CODE_SESSION_ID` en el entorno):
  - `test_el_ciclo_completo_deja_los_tramos_plan_fase_y_reflexion`
  - `test_un_paso_rechazado_no_marca`
  - `test_al_cerrar_la_fase_el_cierre_y_la_salida_traen_el_consumo`
  - `test_al_cerrar_la_ultima_fase_sale_el_total_del_ticket`
  - `test_un_registro_roto_no_cambia_el_codigo_de_salida`: `marcas.jsonl` es una carpeta.
  - `test_reabrir_suma_un_intervalo_a_la_misma_fase`
- [ ] **Step 2:** `python -B -m unittest tests.test_cli_consumo` → FAIL.
- [ ] **Step 3:** Implementar. En `cerrar-fase.md`, mostrar al humano la tabla que imprimió el CLI.
- [ ] **Step 4:** `python -B -m unittest tests.test_cli_consumo tests.test_cierre tests.test_punta_a_punta tests.test_presupuesto_de_prompts` → OK.
- [ ] **Step 5:** Commit `feat(consumo): el ciclo marca cada paso y muestra el gasto al cerrar`.

### Task 5: `consumo`, precios y reporte

**Files:** Modify `harness/hooks/lib/consumo.py`, `harness/hooks/cli.py`, `harness/hooks/report.py`; Test `tests/test_cli_consumo.py`, `tests/test_report.py`

**Interfaces — Produces:**
- `consumo.resumen(raiz: Path, ticket: str | None = None, desde: date | None = None, hasta: date | None = None, ahora: datetime | None = None) -> dict` — `{"tickets": {...}, "por_papel": [...], "por_modelo": [...], "sin_datos": [...]}`
- `consumo.leer_precios(raiz: Path) -> tuple[dict, str]` — (precios, problema). Forma: `{"modelos": {"<modelo>": {"entrada", "cache_escrita", "cache_leida", "salida"}}}`, por millón de tokens.
- `consumo.render(datos: dict) -> str`
- CLI: `consumo [--project] [--ticket ID] [--desde DD-MM-YYYY] [--hasta DD-MM-YYYY] [--json]`

Columnas: papel, modelo, esfuerzo, llamadas, entrada, caché escrita, caché leída, salida, y costo solo si hay precios. `desde`/`hasta` incluyen el día entero en hora local y filtran por la hora de cada llamada; el reloj se recorta al periodo. Calcula sin escribir nada.

- [ ] **Step 1: Pruebas que fallan:**
  - `test_consumo_sin_argumentos_da_una_linea_por_ticket_y_los_totales`
  - `test_consumo_de_un_ticket_va_tramo_por_tramo_y_marca_en_curso`
  - `test_desde_hasta_solo_suma_ese_periodo`; `test_fecha_mal_escrita_es_error` (sale 1)
  - `test_con_precios_muestra_costo`: 1 000 000 de salida a 10 → `10.00`.
  - `test_un_modelo_sin_precio_no_tiene_costo`; `test_precios_mal_formados_dan_el_motivo`
  - `test_un_proyecto_sin_marcas_dice_sin_datos`
  - `test_consumo_no_escribe_nada`
  - En el reporte: `test_la_seccion_consumo_suma_por_papel_y_modelo`
- [ ] **Step 2:** `python -B -m unittest tests.test_cli_consumo tests.test_report` → FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** → OK.
- [ ] **Step 5:** Commit `feat(consumo): subcomando consumo, precios opcionales y reporte`.

### Task 6: `/consumo` y documentación

**Files:** Create `harness/commands/consumo.md`; Modify `README.md`, `docs/tecnico.md`; Test `tests/test_documentos_del_harness.py`

- [ ] **Step 1: Prueba que falla** `TestComandoConsumo`: el comando invoca `cli.py" consumo`, traduce `ISR-6` a `--ticket` y `desde=`/`hasta=` a `--desde`/`--hasta`, y manda mostrar la salida tal cual y terminar el turno.
- [ ] **Step 2:** `python -B -m unittest tests.test_documentos_del_harness` → FAIL.
- [ ] **Step 3:** Escribir `consumo.md` (máximo 40 líneas, con la forma de `estado.md`). En `tecnico.md`: subcomando, marcas, tramos, `precios.json`, ZCode sin lector. En `README.md`: qué se mide y `/consumo`.
- [ ] **Step 4:** `python -B -m unittest tests.test_documentos_del_harness tests.test_documentacion tests.test_referencias_harness tests.test_presupuesto_de_prompts tests.test_deploy` → OK.
- [ ] **Step 5:** Suite completa como el CI (copia limpia, sin `-B`) → OK.
- [ ] **Step 6:** Commit `docs(consumo): comando /consumo y documentación`.
