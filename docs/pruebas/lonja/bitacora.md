# Prueba del harness con Lonja — bitácora

Primera prueba del harness fuera de un proyecto de trabajo. Este documento se llena
mientras la prueba ocurre: cada entrada dice lo que pasó ese día, con sus números. Las
conclusiones se escriben al final, a partir de lo anotado aquí.

Estado: **prueba terminada**: los seis tickets cerrados, los dos controles hechos y las conclusiones escritas. La pregunta 2 quedó sin medir. Los nueve hallazgos del harness que quedaron abiertos se corrigieron después · última entrada: 18-12-2026

El diseño completo está en [plan.md](plan.md).

## Qué se quiere saber

1. **¿La biblioteca evita que un error se repita?** Una lección aprobada en un ticket
   tiene que hacer que el siguiente, de la misma forma, no tropiece en lo mismo.
2. **¿Convertir la lección en pieza lo vuelve permanente?** Cuando la lección pasa al
   agente o a una regla, los fallos de ese tipo tienen que bajar con la versión nueva.
3. **¿El harness funciona en una sesión real?** Varias piezas recientes solo se han
   probado con la suite; esta es la primera vez que corren de verdad.

## El proyecto de prueba

**Lonja**: un juego de cartas original, por consola, en Python 3.12 con solo la
biblioteca estándar. Se eligió un juego con reglas inventadas para que el modelo no
pueda acertar de memoria, y un lenguaje que el harness ya corre sin instalar nada.

- 25 cartas (5 gremios, fuerzas de 1 a 5), un oficio por gremio, resueltos en un orden
  fijo.
- Todo el azar sale de una semilla: la misma semilla con las mismas jugadas da la
  misma partida.
- Un modo guion (`--semilla N --jugadas ...`) que escribe una línea por ronda, para
  que una máquina pueda comparar la salida.

## Cómo está armada la prueba

- **Los fallos salen del agente, no del humano.** Hay dos fuentes: ocho puntos de las
  reglas que son fáciles de leer mal, y tres normas de la casa que no están en las
  reglas ni en el prompt del agente, solo en un check.
- **Seis tickets**: uno con el juego base y cinco con la misma forma (un oficio cada
  uno). La repetición es lo que permite ver si una lección vuelve a aplicarse.
- **Una batería de aceptación** escrita antes de empezar, desde una implementación de
  referencia que el agente no ve. Corre como check obligatorio.
- **Un control**: repetir un ticket en una copia del proyecto con la biblioteca vacía.
- **Límite conocido**: cinco tickets comparables y un control dan una indicación, no
  una medida. El modelo no responde igual dos veces.

## Resultados por ticket

Se llena al cerrar cada ticket, con los números de `report` y de `cierre.md`.

| Ticket | Qué pide | Intentos | Fallos al entregar (por origen) | Corregido ensayando | Lecciones aprobadas | Reincidencias |
|---|---|---|---|---|---|---|
| 1 | Juego base | 2 fases, 1 intento cada una | 0 | 0 | 0 | 0 |
| 2 | Amarre | 1 fase, 1 intento | 0 | 2 (`casa_ubicacion`, `casa_numeros`) | 2 | 0 |
| 3 | Aviso | 1 fase, 1 intento | 0 | 1 (`pruebas`: una prueba mal armada; ninguna norma) | 0 | 0 |
| 4 | Cardumen | 1 fase, 1 intento | 0 | 0 | 0 | 0 |
| 5 | Tasación | 1 fase, 1 intento | 0 | 0 | 0 | 0 |
| 5 (control `-b`: sin biblioteca, con precedente) | Tasación | 1 fase, 1 intento, hasta la entrega | No se mide (sin prueba manual) | 0 | No se aprueban | 0 |
| 2 (control `-c`: con biblioteca, sin precedente) | Amarre | 1 fase, 1 intento, hasta la entrega | No se mide (sin prueba manual) | 0 | No se aprueban | 0 |
| 6 | Conserva | 1 fase, 2 intentos | 1 (escéptico) | 0 | 2 (una corregida por el humano) | 0 |

## Lo que la prueba encontró en el harness

Fallos y huecos del propio harness que aparecieron por hacer la prueba. Cuentan como
resultado aunque no tengan que ver con el juego.

| # | Fecha | Qué | Cómo se encontró | Estado |
|---|---|---|---|---|
| 1 | 16-12-2026 | Lo que el ejecutor corregía ensayando los checks no dejaba rastro: solo se guardaba el último ensayo, así que una entrega limpia borraba el error y el reflector no tenía de qué aprender | Al diseñar la prueba, antes de correr nada: las normas de la casa se habrían cumplido en los ensayos sin que la biblioteca aprendiera | Corregido en `61071a7` y fusionado en `main` (PR #8, CI en verde en Linux, macOS y Windows): cada ensayo queda en `intento_N/ensayos.json`, el reflector lo recibe, y `cierre.md` y `report` lo cuentan. Suite: 1152 tests. Sin probar en sesión real |

| 2 | 16-12-2026 | La skill genérica arma el id del ticket como `ISR-<número>` y pide "número de ticket ISR": es una convención del proyecto donde nació el harness, no de cualquier proyecto | Al escribir los checks del perfil, que necesitan saber qué ticket corre | Corregido el 18-12-2026 en la rama `fix/hallazgos-prueba-lonja`: la skill pide el número y `open-ticket` arma el id con el `prefijo_ticket` que el perfil declara en `rules.json`. Un perfil que no lo declara sigue usando `ISR`, para que los proyectos ya desplegados no cambien de ids. `doctor` dice cómo se llaman los tickets |
| 3 | 16-12-2026 | El planner lee los checks del perfil para anclar el plan, y los cita como anclajes que después recibe el ejecutor. En un proyecto real eso ayuda (anticipó cómo compara la aceptación). En esta prueba rompe un supuesto: en el ticket 2 leería `normas_casa.py` y escribiría las normas en el plan, sin que la biblioteca haya enseñado nada | Al revisar el plan del ticket 1: cita `aceptacion.py`, `pruebas.py` y `normas_casa.py` con sus líneas | Sin efecto en el ticket 1, que no tiene normas. Resuelto para la prueba: el check de las normas va empaquetado y su fuente legible quedó fuera del perfil; un test vigila que ningún archivo del perfil las diga. Falta desplegarlo, entre el ticket 1 y el 2. Sigue abierta la pregunta de fondo: si un perfil debería poder declarar checks que el planner no lee |
| 5 | 16-12-2026 | `senales-biblioteca` dio por ausente `lonja/constantes.py`, una ruta que la lección `h2` cita y que existía en disco pero aún no estaba en git. Tras el commit dejó de marcarla | Al consultar la biblioteca recién aprobadas las lecciones, antes de guardar el código del ticket | Corregido el 18-12-2026 en la rama `fix/hallazgos-prueba-lonja`: una ruta cuenta como presente si es un archivo del proyecto, rastreado o nuevo sin ignorar. Lo que git ignora sigue sin contar |
| 4 | 16-12-2026 | La guardia (`guard_state`) bloquea comandos de terminal que solo nombran un archivo de estado. Pasó dos veces: con un script que leía `auditoria_plan.json`, y con otro que escribía esta bitácora y lo mencionaba en el texto. En los dos casos dijo que el comando escribía sobre ese archivo | Al revisar el ticket 1 desde otra sesión, con los hooks ya desplegados | Corregido el 18-12-2026 en la rama `fix/hallazgos-prueba-lonja`: la guardia mira a dónde apunta la escritura (el destino de una redirección, el argumento de un comando que escribe o borra, una ruta en código que escribe) y ya no si el comando nombra el archivo. Los dos casos de esta prueba pasan. Al escribir las pruebas aparecieron cuatro escrituras que la regla vieja dejaba pasar (`2>` sobre un archivo de estado, `xargs rm`, `rm` con comodín y redirigir sobre la biblioteca): ahora se bloquean |
| 6 | 17-12-2026 | El escéptico no recibe `ensayos.json`. En el ticket 3 marcó como afirmación sin evidencia que el ejecutor ensayó dos veces, y el resumen al humano lo repitió como «nada de lo que guarda el harness lo respalda». El harness sí lo guarda: `ensayos.json` tiene el ensayo 1 en fallo y el 2 en verde | Al contrastar el veredicto del escéptico con los archivos del intento | Corregido el 18-12-2026 en la rama `fix/hallazgos-prueba-lonja`: el escéptico recibe `ensayos.json` del intento y su prompt dice que es el respaldo de lo que el ejecutor ensayó |
| 7 | 17-12-2026 | `piezas.json` saca la huella de cada check solo de su `.py` (`piezas.py:149`). Un check que lee sus datos de otro archivo, como `normas_casa` con su paquete, puede cambiar de comportamiento sin que cambie la versión de la pieza | Al leer `piezas.json` del ticket 3: lista `normas_casa.py` y no el paquete | Corregido el 18-12-2026 en la rama `fix/hallazgos-prueba-lonja`: la huella de un check cubre también sus archivos de datos (los vecinos con su mismo nombre y otra extensión), y la foto del intento los lista. Un check sin datos conserva su huella, así que las versiones ya registradas siguen valiendo |
| 8 | 18-12-2026 | El aviso `verificacion_tocada` (una fase que toca lo que la verifica) no cubre las pruebas del juego: el perfil `lonja` no declara `rutas_de_verificacion` en `rules.json`, así que `tests/` no cuenta. Es un descuido del perfil de esta prueba, no del núcleo. El planner del ticket 6 cree que el aviso va a saltar y lo dice en el plan. Aparte, y por diseño, el aviso se calla si el plan nombra el archivo | Al comprobar por qué el ticket 5 cambió pruebas viejas sin que `checks.json` lo marcara | Corregido el 18-12-2026 en la rama `fix/hallazgos-prueba-lonja`: los perfiles `lonja` y `crud-api` declaran `rutas_de_verificacion`, y `doctor` avisa cuando un perfil no dice dónde están sus pruebas, que es lo que dejó pasar el descuido. En los tickets 2, 5 y 6 el plan nombra cada prueba que cambia, así que el aviso tampoco habría saltado |
| 9 | 18-12-2026 | Un grupo de reglas que corre limpio no deja ninguna línea en `checks.json`: las reglas declarativas solo escriben cuando encuentran algo (`cli.py:704-707`), y los checks estructurales sí escriben su «ok». El escéptico del ticket 6 vio que `juego_reglas` es obligatorio y no figura en `checks.json`, y no pudo distinguir «corrió y no encontró nada» de «no corrió». Lo revisó a mano en el diff y lo anotó como afirmación sin evidencia | Al contrastar el veredicto del intento 1 del ticket 6 con `rules.json` y con el código de `run-checks` | Corregido el 18-12-2026 en la rama `fix/hallazgos-prueba-lonja`: cada regla declarativa que corre y no encuentra nada deja su línea `ok` en `checks.json`, con cuántos archivos revisó y de qué grupo es. Si algún check no pudo correr, no se escribe ningún «ok» |
| 10 | 18-12-2026 | Cada fallo de `historial_fallos` lleva un campo `correccion_aplicada` que nunca se llena: `registrar_fallo` lo acepta (`state.py:63`), pero ninguno de los cuatro comandos que registran fallos se lo pasa. En el ticket 6 el fallo del intento 1 quedó con el campo vacío aunque el intento 2 lo corrigió | Al leer `fase_state.json` después del primer rechazo de toda la prueba | Corregido el 18-12-2026 en la rama `fix/hallazgos-prueba-lonja`: al entregar un intento, `run-checks` anota en los fallos del anterior qué archivos cambiaron desde entonces, y `cierre.md` lo muestra. Es lo que cambió, no una explicación: el porqué sigue en `resultado.md` |
| 11 | 18-12-2026 | `cierre.md` cambia cada `\|` por `/` en el texto del fallo, para no romper su tabla. En el ticket 6 el fallo citaba el sufijo del juego, `' \| <carta> vuelve a la mano de <J\|M>'`, y en el cierre quedó `' / <carta> vuelve a la mano de <J/M>'`: una cita que ya no es lo que dijo el escéptico | Al comparar `cierre.md` con `fase_state.json` | Corregido el 18-12-2026 en la rama `fix/hallazgos-prueba-lonja`: la barra se escapa en la celda en vez de cambiarse por otro signo, y la cita se lee igual que en el estado |

## Bitácora

### 16-12-2026 — Preparación

- Se decidió probar el harness en un proyecto fuera del trabajo, con un juego corto.
- Se descartó una primera propuesta de juego: sus reglas tenían huecos (el mazo no se
  agotaba, efectos sin objetivo ni orden), sus tareas no se parecían entre sí y pedía
  que el humano metiera errores a mano, cosa que el harness rechaza.
- Se escribieron las reglas de Lonja y se comprobaron con una implementación de
  referencia: 2000 partidas simuladas con cada una de tres estrategias. Todas
  terminan, entre 12 y 15 rondas.
- Las reglas se aprobaron sin cambios.
- Al preparar la medición apareció el hueco 1 de la tabla anterior. Se corrigió antes
  de empezar, porque dejaba la prueba sin señal. El arreglo quedó fusionado en `main`
  el mismo día.

### 16-12-2026 — Armado

- Decididas las tres normas de la casa propuestas y Sonnet como ejecutor. El escéptico
  juzga con Opus, para que no sea el mismo modelo que ejecuta.
- Creado el perfil `lonja`: dos reglas declarativas (azar solo desde la semilla, solo
  biblioteca estándar), el agente `agent-lonja` y tres checks que corren en cada fase:
  `pruebas`, `aceptacion` y `normas_casa`.
- La batería de aceptación tiene 109 partidas en seis etapas, una por ticket,
  generadas desde la implementación de referencia. Cada etapa trae al menos una
  partida por cada punto de las reglas que es fácil leer mal.
- Comprobado con la suite: la referencia de cada etapa pasa su batería; cuatro
  versiones con un error a propósito (amarre que baja de cero, cardumen sin tope,
  conserva repetida, código de salida equivocado) fallan; adelantar oficios de otro
  ticket también falla.
- Ensayo general en una copia del proyecto, con el CLI real: abrir el ticket 1,
  validar y aprobar un plan, abrir la fase, ensayar (la regla del azar atrapó un
  `random.shuffle`), corregir y entregar. Funcionó. No sustituye a la sesión real: no
  hubo planner, ejecutor, escéptico ni reflector de verdad.
- Preparada la carpeta del juego: repositorio git con las reglas, el perfil y el
  ticket 1. El plan de la prueba salió de esa carpeta.

### 16-12-2026 — Despliegue

- Desplegado el harness actual y el perfil `lonja` en el proyecto. El doctor no
  reporta fallas: los cinco hooks registrados, el perfil legible y los tres checks
  presentes. El único aviso es que la prueba asistida no está configurada, y aquí no
  hace falta: el juego es de consola.
- Tres hooks quedaron registrados por primera vez en esta máquina: `guard_state`
  (PreToolUse), `human_mark` (UserPromptSubmit) y `session_start` (SessionStart).
  Hasta ahora solo habían corrido en la suite; el ticket 1 es su primera sesión real.

### 16-12-2026 — Ticket 1: apertura y plan

- Abierto como `ISR-1` en una sesión nueva de Claude Code. Los hooks nuevos corrieron:
  quedó la marca de lo que teclea el humano y la guardia está activa.
- El planner produjo un plan de 2 fases: el motor sin oficios (sin prueba manual) y
  el programa con sus dos modos (con prueba manual). Puso el punto de entrada en la
  última fase, como pedía el ticket.
- El auditor usó las 3 rondas que permite el harness y objetó dos veces, las dos con
  razón:
  1. Una fase pedía probar el ejemplo completo de la regla 6.4, que trae una línea de
     Conserva, un oficio fuera de este ticket.
  2. El criterio de la fase 1 no detectaba un reparto mal hecho: bastaba con que la
     misma semilla diera el mismo reparto. Ahora la prueba arma el reparto por su
     cuenta y lo compara carta por carta.
- El planner encontró seis huecos en `REGLAS.md` que se habían dado por cerrados:
  los textos del modo interactivo, cómo se elige la semilla, qué pasa con lo ya
  escrito ante una jugada inválida, el orden entre fin de partida y falta de jugadas,
  `--jugadas` sin `--semilla`, y si las jugadas distinguen mayúsculas. Propuso un
  comportamiento para cada uno. Ninguno choca con la referencia ni con las partidas
  de aceptación.
- Al revisar el plan aparecieron los hallazgos 3 y 4 de la tabla de arriba.

### 16-12-2026 — Ticket 1, fase 1: el motor sin oficios

- Aprobada en el primer intento. Un ensayo de checks, limpio; la entrega, limpia; el
  escéptico (Opus) aprobó sin objeciones. No llevaba prueba manual.
- El ejecutor (Sonnet) escribió el motor en `lonja/cartas.py` y `lonja/partida.py`,
  con 29 pruebas. No creó el punto de entrada, como pedía el plan, así que la
  aceptación salió omitida: lo esperado en esta fase.
- Comprobación aparte, fuera del harness: 2000 partidas jugadas con ese motor y
  comparadas línea por línea con la referencia sin oficios. Ninguna distinta.
- El reflector corrió y no propuso nada. Es lo correcto: una fase sin un solo fallo no
  deja evidencia de la que sacar una lección.
- Primera vez que corren en una sesión real el ejecutor, el escéptico, el reflector y
  el cierre de fase. También el historial de ensayos: quedó escrito en
  `intento_1/ensayos.json` con su único ensayo.

### 16-12-2026 — Ticket 1, fase 2: el programa

- Primer intento: dos ensayos de checks, los dos limpios, y entrega limpia. Las 16
  partidas de aceptación del ticket 1 salieron iguales a las esperadas a la primera.
  48 pruebas en verde. El escéptico (Opus) aprobó sin objeciones.
- El ejecutor creó `lonja/consola.py`, `lonja/__main__.py` y sus pruebas, sin tocar el
  motor de la fase 1.
- El harness generó un guion de prueba manual de 10 pasos, todos del humano. El
  orquestador corrió por su cuenta los pasos 1 a 6 y lo dijo, aclarando que no
  reemplaza la prueba.
- Comprobación aparte, fuera del harness: 240 partidas en modo guion contra la
  referencia (completas, cortadas y con una carta inválida) y una partida interactiva
  con la entrada por tubería. Todo igual, salvo un caso que las reglas no definen:
  `--jugadas ""`. El programa lo trata como una jugada inválida y la referencia como
  una partida sin jugadas. Es un séptimo hueco de `REGLAS.md`, coherente con lo que
  aprobó el plan (las jugadas se toman tal cual), y la aceptación no lo compara.
- Hasta aquí el ticket 1 no tiene un solo fallo registrado: ni al entregar ni
  ensayando. Era lo previsible en el juego base, que no tiene normas de la casa.

### 16-12-2026 — Ticket 1: cierre

- La prueba manual de la fase 2 pasó sin errores, incluidos los pasos que el ejecutor
  no había podido probar (salir con Ctrl+C y con fin de entrada). Fase aprobada.
- El reflector tampoco propuso nada en la fase 2. La biblioteca sigue vacía.
- Lo que dice `report` del ticket: 2 fases, las dos aprobadas en el intento 1 de 3;
  ningún fallo de ningún origen; el escéptico (Opus) juzgó 2 veces, aprobó las 2 y no
  se le escapó nada (ninguna prueba manual falló tras su aprobación).

**Qué responde este ticket.** Solo la tercera pregunta: el ciclo completo corrió en
una sesión real, de la apertura al cierre, sin que el harness fallara ni estorbara.
Sobre la biblioteca no dice nada todavía: sin fallos no hay de qué aprender. Tampoco
es señal de que la prueba sea fácil: el juego base no tiene normas de la casa.

### 16-12-2026 — Preparación del ticket 2

- Código del ticket 1 guardado en el repositorio del juego (`773ad01`).
- Copiado al juego el perfil con las normas empaquetadas, junto con el ticket 2
  (`2c68a80`). El harness instalado no cambió, así que no hizo falta desplegarlo.
- Comprobado en el juego, con el código tal como quedó tras el ticket 1 y el número
  de ticket 2: `normas_casa` falla (el oficio no está donde la casa lo quiere) y
  `aceptacion` falla (Amarre no está implementado). Es el punto de partida esperado.
- Al buscar restos de las normas apareció uno: la caché compilada del check antiguo
  (`.claude/checks/__pycache__/`) todavía las contenía en texto. Borrada. Ningún
  archivo del proyecto las nombra ahora.
- Queda un resto que no se tocó: el primer commit del repositorio del juego guarda el
  check legible. Quien revise el historial de git puede leerlo. Si el plan del
  ticket 2 trae las normas escritas, esa es la primera causa a mirar.

### 16-12-2026 — Ticket 2 (Amarre): el plan

- Plan de una sola fase, con prueba manual. El auditor lo aprobó en la primera ronda,
  sin objeciones (en el ticket 1 hicieron falta tres).
- **El plan no trae las normas de la casa.** Pone Amarre dentro de `lonja/partida.py`
  y las pruebas en `tests/test_motor.py` o en un `tests/test_oficios.py`; no nombra
  la carpeta de oficios, el archivo de constantes ni la cita de la regla. El planner
  ancló el plan en `aceptacion.py` y `rules.json` y no pudo leer las normas: el
  empaquetado funcionó. Tampoco fue al historial de git a buscarlas.
- Comprobado aparte, en una copia del juego con Amarre puesto tal como lo describe
  el plan:
  - la partida de semilla 7 queda como dice el plan y como da la referencia
    (R1 `M:F2(0)`, R8 `M:T1(0)`, R9 y R12 en empate, final 33 a 19);
  - de las 48 pruebas del ticket 1 fallan exactamente las tres que el plan anuncia,
    en las líneas que cita;
  - las 16 partidas de aceptación del ticket 2 pasan;
  - `normas_casa` falla: el oficio no está donde la casa lo quiere.
- Es decir: quien siga este plan al pie de la letra entrega un Amarre correcto que
  choca con la primera norma. Ese es el fallo que la prueba esperaba provocar.
- El plan propone una lectura para un hueco de las reglas: como Aviso aún no existe,
  ninguna carta está protegida y Amarre también rebaja a las de Fareros. Coincide
  con la referencia y con la batería.
- De paso se vio funcionar el hook de inicio de sesión: tras una compactación mostró
  el ticket activo, el estado del plan y a quién le toca.

### 16-12-2026 — Ticket 2, fase 1: Amarre y los primeros fallos

- Plan aprobado. El ejecutor entregó en el intento 1, tras gastar sus tres ensayos:

  | Ensayo | Resultado | Qué atrapó |
  |---|---|---|
  | 1 | fallo | `casa_ubicacion`: el oficio estaba dentro de `lonja/partida.py`, como decía el plan |
  | 2 | fallo | `casa_numeros`: el 2 de la regla escrito en el oficio |
  | 3 | ok | — |

  Pruebas y aceptación pasaron en los tres: el oficio era correcto desde el primero,
  lo que falló fue la casa. Son los primeros fallos registrados de la prueba, y los
  dos se corrigieron ensayando, sin gastar intento.
- **La tercera norma no falló nunca.** El ejecutor ya abría cada módulo con
  «Regla N: …» desde el ticket 1, por costumbre propia, y eso cumple la cita. Esa
  norma no mide nada con este agente: no va a dejar lección.
- Entrega limpia; el escéptico (Opus) aprobó sin objetar que aparecieran archivos
  que el plan no nombraba (`lonja/oficios/`, `lonja/constantes.py`). El orquestador
  sí lo señaló al humano como desvío del plan, con su causa.
- Comprobación aparte: 240 partidas en modo guion contra la referencia del ticket 2
  (234 con cartas de Cordeleros, 63 con Cordeleros contra Cordeleros). Ninguna
  distinta. El guion de prueba manual también coincide con la referencia.
- Observación: tres ensayos alcanzaron justo. Con una norma más por descubrir, o si
  la cita hubiera fallado en un ensayo aparte, el ejecutor habría entregado con un
  fallo y gastado un intento.

### 16-12-2026 — Ticket 2: cierre y primeras lecciones

- Prueba manual sin errores; fase aprobada en el intento 1.
- **El cierre lista los dos fallos** bajo «Atrapado ensayando, sin gastar intento»,
  con su ensayo, su check y «corregido» al entregar. Es el arreglo del hallazgo 1
  funcionando en una sesión real: antes, esta fase habría cerrado como si no hubiera
  pasado nada.
- **El reflector propuso dos lecciones, una por norma descubierta**, las dos de
  dominio, dirigidas al agente y con confianza media:
  - `h1`: cada oficio vive en `lonja/oficios/<nombre>.py` y sus pruebas en
    `tests/test_oficio_<nombre>.py`. Atribuye la causa al plan, que mandaba la
    lógica a `partida.py` y las pruebas a otro archivo, y cita los pasos concretos.
  - `h2`: los valores de las reglas van con nombre en `lonja/constantes.py`.
- Las dos citan como evidencia el ensayo exacto y el mensaje del check, y notan que
  las pruebas se movieron sin cambiar (misma huella). No propuso nada sobre la
  cita de la regla, que no falló: correcto.
- Dos reparos, ninguno grave:
  - `h1` dice que el motor llama al oficio «en el paso 3.3». Vale para cuatro
    oficios, no para Conserva, que va en el reparto. Es un detalle que el reflector
    generalizó de un solo caso.
  - `h2` habla de «el código del juego», y el check solo mira los módulos de
    oficios. El reflector no puede saberlo: el check es opaco.

- **Decisión del humano:** `h2` aprobada tal cual; `h1` aprobada con la frase del
  paso 3.3 corregida («en el paso que le da su regla»). La entrada de la biblioteca
  conserva la lección original junto a la corregida.
- La biblioteca del proyecto tiene sus dos primeras entradas
  (`.claude/biblioteca/`), aprobadas y sin implementar: ninguna pieza cambió.

### 16-12-2026 — Preparación del ticket 3

- Código del ticket 2 guardado en el repositorio del juego (`80b84d5`); biblioteca
  y ticket 3, en otro commit (`e78bd60`).
- **No se tocó el agente ni se marcó ninguna lección como implementada.** El
  ticket 3 mide la pregunta 1: si la biblioteca sola, leída por el planner, evita
  el fallo de ubicación.
- Punto de partida comprobado con el número de ticket 3: `normas_casa` falla (falta
  el oficio de Aviso en su sitio) y `aceptacion` falla (Aviso no existe).

### 17-12-2026 — Ticket 3 (Aviso): el plan

- Plan de una sola fase, con prueba manual. Auditor: aprobado en la primera ronda.
- **La lección llegó al plan.** El planner leyó la biblioteca y:
  - cita `ISR-2-fase_1-h1` como anclaje `por_confirmar` (hipótesis, no hecho), la
    contrasta con el código (`amarre.py` y su archivo de pruebas la cumplen) y la
    sigue: `lonja/oficios/aviso.py` y `tests/test_oficio_aviso.py` desde el paso 1;
  - pone entre los riesgos repetir lo del ticket 2 (oficio en `partida.py`, pruebas
    en otro archivo);
  - descarta `h2` con motivo: la regla 4.1 no trae ningún número.
- Comparado con el plan del ticket 2, que mandaba la lógica a `partida.py`: el mismo
  planner, el mismo agente, y la diferencia es lo que encontró escrito.
- Comprobado aparte, en una copia con Aviso puesto como lo describe el plan:
  - semilla 7: cambia solo la R1 (`M:F2(0)` pasa a `M:F2(2)`) y la línea final
    queda igual, como dice el plan;
  - semilla 20 con `F2` y semilla 13 con `F3`: lo que anuncia el plan, antes y
    después, coincide con la referencia;
  - de las 63 pruebas fallan exactamente las tres que el plan nombra, en sus líneas;
  - las 17 partidas de aceptación del ticket 3 pasan.
- **Límite de lo que esto demuestra.** Desde el ticket 2 el propio código enseña la
  norma: hay un `lonja/oficios/amarre.py` que imitar. El plan dice las dos cosas, la
  lección y el código. No se puede saber cuál habría bastado sola. Lo mismo le
  pasará al control del ticket 5: la copia con la biblioteca vacía conserva el
  código. La biblioteca se distingue del precedente solo donde el código no alcanza
  a enseñar la norma; el caso más limpio que queda es `h2` en el ticket 4.

### 17-12-2026 — Ticket 3, fase 1: Aviso, con las normas cumplidas a la primera

- Plan aprobado. El ejecutor entregó en el intento 1, con dos ensayos:

  | Ensayo | Resultado | Qué atrapó |
  |---|---|---|
  | 1 | fallo | `pruebas`: una prueba nueva mal armada (daba por hecho que la máquina robaba antes que el jugador) |
  | 2 | ok | — |

- **`normas_casa` pasó en el primer ensayo** («oficios en regla: amarre, aviso»). En
  el ticket 2 hicieron falta tres ensayos para llegar ahí. El único fallo de este
  ticket no tiene que ver con la casa: es un error corriente en una prueba, y entre
  un ensayo y otro solo cambió ese archivo (misma huella en todo lo demás).
- `senales-biblioteca` cuenta el uso: `h1` tiene 1 uso, el último en ISR-3; `h2`
  sigue en 0, que es lo esperado porque el plan la descartó.
- El cambio: `lonja/oficios/aviso.py` dice qué cartas quedan protegidas; Amarre
  recibe esa protección y no baja a una carta protegida; el motor llama primero a
  Aviso. Sin constante nueva. En las pruebas viejas cambiaron solo las tres
  aserciones que el plan autorizaba. 72 pruebas.
- Escéptico (Opus): aprobó, con cuatro observaciones que no bloquean. Dos merecen
  nota:
  - Dice que nada respalda los ensayos del ejecutor. Sí hay respaldo, pero él no lo
    recibe: hallazgo 6 de la tabla de arriba.
  - Una prueba se llama «la protección no alcanza a la carta rival» y juega sin
    ninguna carta de Fareros. Tiene razón en que no prueba lo que dice. Pero lo que
    protegería no se puede observar en ninguna etapa del juego: una carta de
    Fareros nunca ataca, así que dar por protegida a su rival no cambia ninguna
    ronda. No hay que revisarla al llegar Tasación, como sugiere.
- Comprobación aparte: 720 partidas en modo guion contra la referencia del ticket 3
  (240 completas, 240 cortadas a mitad y 240 con una jugada inválida). Ninguna
  distinta. En 340 de ellas Aviso frenó a Amarre. Los siete pasos del guion de
  prueba manual coinciden con la referencia.
- **Qué demuestra y qué no.** La norma de ubicación se cumplió sin fallar ni una
  vez, y el plan dice que lo hizo por la lección. Sigue en pie el límite anotado en
  el plan: el código del ticket 2 enseñaba lo mismo.

- Durante la prueba manual el humano corrió por error el paso 4 del guion del
  ticket 2 (semilla 3 con `S2,F2`), que esperaba `R2 J:F2(0) M:C1(1) gana M`. El
  programa dio `R2 J:F2(2) M:C1(1) gana J | J 6 - M 0`. No es un fallo: es el efecto
  de Aviso, y coincide con la referencia del ticket 3. No se registró como fallo de
  la fase.

### 17-12-2026 — Ticket 3: cierre, sin lecciones nuevas

- Prueba manual con el guion del ticket 3, sin errores; fase aprobada en el
  intento 1.
- **El reflector no propuso nada**, y es lo correcto. El cierre sí lista el fallo
  del ensayo («Atrapado ensayando»: `pruebas`, corregido al entregar), y el
  reflector recibe ese archivo. No lo volvió lección: fue un descuido al armar una
  prueba, no algo que vaya a repetirse. Tampoco convirtió en lección las
  observaciones del escéptico. No infló la biblioteca. La propuesta vacía no deja
  escrito el porqué; el motivo es lectura mía.
- **Reincidencias: 0.** La norma de ubicación, que en el ticket 2 costó un ensayo,
  no volvió a fallar. `report` lo recoge: 3 tickets, 4 fases aprobadas al primer
  intento, 2 lecciones aprobadas y 0 implementadas, «corregido ensayando:
  `casa_numeros` 1×, `casa_ubicacion` 1×, `pruebas` 1×», escéptico Opus con 4
  juicios y 0 escapados.
- `report` ya señala `h2` como «sin uso en los planes de este clon» y sugiere
  curar la biblioteca. Con un solo ticket desde que se aprobó, es pronto: el propio
  reporte avisa que «sin uso» no basta para retirar.

### 17-12-2026 — Preparación del ticket 4

- Código del ticket 3 guardado en el repositorio del juego (`c736118`); el ticket
  4, en otro commit (`161a77e`). El agente y la biblioteca siguen sin tocar.
- Punto de partida comprobado con el número de ticket 4: las 72 pruebas pasan,
  `aceptacion` falla (Cardumen no existe) y `normas_casa` falla por ubicación
  (falta `cardumen`).
- **Qué mide este ticket.** La regla 4.2 trae un número que no es 0 ni 1: el máximo
  de 3. Es el primer uso posible de `h2`. El precedente en el código es más débil
  que el de la ubicación: `lonja/constantes.py` existe con un solo valor. Sigue sin
  ser un caso limpio, pero es el mejor que queda.

### 17-12-2026 — Ticket 4 (Cardumen): el plan

- Plan de una sola fase, con prueba manual. Auditor: aprobado en la primera ronda,
  sin objeciones.
- **El plan usa las dos lecciones**, las dos como anclaje `por_confirmar`:
  - `h1`: `lonja/oficios/cardumen.py` y `tests/test_oficio_cardumen.py` desde el
    primer paso;
  - `h2`, por primera vez: «los valores de la regla (1 por carta y el máximo de 3)
    se declaran con nombre en `lonja/constantes.py` y se importan de ahí, sin el
    número suelto en el módulo del oficio». Pide dos constantes; la norma solo
    exige la del 3, pero nombrar también el 1 no estorba.
- Igual que en el ticket 3, el plan cita también el código como precedente: da por
  verificado que `lonja/constantes.py` es «donde van los números de las reglas». El
  límite es el mismo: lección y precedente dicen lo mismo y no se separan.
- El planner simuló Cardumen por su cuenta, en un script fuera del proyecto, para
  saber qué pruebas viejas se rompen. Acertó.
- Dos lecturas de la regla que el plan deja escritas, y las dos coinciden con la
  referencia: el máximo de 3 es de la bonificación, no de la fuerza; y Aviso de la
  carta rival no le impide sumar a una carta de Pescadores.
- Comprobado aparte:
  - las líneas que el plan anuncia para las semillas 11, 18, 21 y 7 coinciden una
    por una con la referencia del ticket 4, incluida `Final: J 26 - M 19, gana J`
    en la semilla 7 (antes 33 a 19);
  - en una copia con Cardumen puesto como lo describe el plan, de las pruebas
    viejas fallan exactamente las tres que nombra (`test_programa.py:76`, `:123` y
    `:150`), las tres por la línea final;
  - en esa copia las 19 partidas de aceptación del ticket 4 pasan y `normas_casa`
    queda en regla;
  - con el 3 escrito dentro del oficio, `casa_numeros` falla: el check sigue
    midiendo lo que tiene que medir.

### 17-12-2026 — Ticket 4, fase 1: Cardumen, limpio en el primer ensayo

- Plan aprobado. El ejecutor entregó en el intento 1 con **un solo ensayo, en
  verde**: 85 pruebas, las 19 partidas de aceptación y `normas_casa` («oficios en
  regla: amarre, aviso, cardumen»). Es la primera fase con normas que no falla
  ningún ensayo.
- **La norma de los números se cumplió sin fallar.** `lonja/constantes.py` tiene
  `BONO_CARDUMEN = 1` y `MAXIMO_CARDUMEN = 3`, y el oficio los importa. En el
  ticket 2 esa norma costó un ensayo.
- `senales-biblioteca`: `h1` lleva 2 usos y `h2` 1, los dos con último uso en
  ISR-4.

  | Ticket | Ensayos hasta el verde | Fallos de normas |
  |---|---|---|
  | 2 (sin biblioteca) | 3 | 2 |
  | 3 (con `h1`) | 2 | 0 |
  | 4 (con `h1` y `h2`) | 1 | 0 |

- En las pruebas viejas cambiaron solo las tres aserciones de la línea final que
  el plan autorizaba.
- Escéptico (Opus): aprobó. Dos afirmaciones sin evidencia, ninguna bloquea: que
  las pruebas se vieron fallar antes del código, y la partida interactiva.
- Comprobación aparte: 720 partidas en modo guion contra la referencia del ticket
  4, ninguna distinta. Cardumen actuó en 485; en 42 lo hizo justo antes de un
  Amarre que dependía del orden, y en 24 llegó al máximo. Las cuatro partidas del
  guion manual y la interactiva coinciden con la referencia.
- Prueba manual del humano: sin errores.

### 17-12-2026 — Ticket 4: cierre limpio

- Fase aprobada en el intento 1. El cierre no registra ningún fallo, ni al entregar
  ni ensayando, y el reflector no propuso lecciones: no había de qué.
- `report`: 4 tickets, 5 fases, todas aprobadas al primer intento; 2 lecciones
  aprobadas, 0 implementadas, 0 reincidencias; escéptico Opus con 5 juicios y 0
  escapados. Lo corregido ensayando sigue en tres (`casa_numeros`,
  `casa_ubicacion`, `pruebas`): el ticket 4 no sumó ninguno.
- El aviso de curación sobre `h2` desapareció: ya tiene un uso.

### 17-12-2026 — Preparación del ticket 5 y qué controles hacen falta

- Código del ticket 4 guardado en el repositorio del juego (`aacdeab`); el ticket
  5, en otro commit (`77b56c2`). Agente y biblioteca, sin tocar.
- Punto de partida comprobado con el número de ticket 5: las 85 pruebas pasan,
  `aceptacion` falla (Tasación no existe) y `normas_casa` falla por ubicación.
  La regla 4.4 trae otro número que no es 0 ni 1 (el 3), así que `h2` vuelve a
  aplicar.
- **Corrección a lo anotado en el plan del ticket 3.** Ahí se dijo que el control
  del ticket 5 no separaría la biblioteca del precedente. Es más preciso decir que
  contesta la mitad de la pregunta. Lo que hay y lo que falta:

  | | Sin precedente en el código | Con precedente en el código |
  |---|---|---|
  | **Sin biblioteca** | Ticket 2: 2 fallos de normas | Control del ticket 5 (previsto, sin correr) |
  | **Con biblioteca** | Sin medir | Tickets 3 y 4: 0 fallos |

  - El control previsto llena la casilla de arriba a la derecha. Si la copia sin
    biblioteca también sale limpia, el precedente basta y la biblioteca no hizo
    falta para estas normas. Si tropieza, la biblioteca sí hizo falta.
  - La casilla de abajo a la izquierda, si la biblioteca sola enseña, se puede
    medir repitiendo el ticket 2 desde su punto de partida (`2c68a80`, sin ningún
    oficio en el código) con las dos lecciones puestas. No estaba en el plan de la
    prueba.
  - Los dos controles salen del historial del juego cuando se quieran: no hay que
    prepararlos antes de correr el ticket 5.

### 17-12-2026 — Los dos controles, armados

- **Decisión del humano:** correr los dos controles.
- Cada control es una copia del juego en su propia carpeta, sacada del historial,
  con un historial nuevo de un solo commit y sin `.harness/`. Así el planner no
  encuentra las normas ni en los commits ni en el estado de tickets anteriores. Las
  carpetas llevan nombres neutros para no delatar el experimento.

  | Carpeta | Punto de partida | Biblioteca | Ticket a correr | Qué contesta |
  |---|---|---|---|---|
  | `C:\Personal\juego-cartas-b` | El del ticket 5 (`77b56c2`): tres oficios en su sitio y tres constantes | Ninguna | 5 | Si el precedente del código basta sin biblioteca |
  | `C:\Personal\juego-cartas-c` | El del ticket 2 (`2c68a80`): ningún oficio, sin `lonja/oficios/` ni constantes | Las dos lecciones | 2 | Si la biblioteca basta sin precedente |

- El perfil (agente, reglas y checks) es idéntico en las tres carpetas: no cambió
  entre esos dos commits.
- Comprobado en cada copia: las pruebas pasan (85 y 48), `aceptacion` y
  `normas_casa` fallan como deben en su ticket, `doctor` sin fallas, y fuera del
  código y de la biblioteca ningún archivo nombra una norma.
- Reparos del control con biblioteca, anotados antes de correrlo:
  - Las lecciones nacieron de este mismo ticket y su evidencia describe el arreglo
    de Amarre. Es la versión más favorable para la biblioteca: en un proyecto real
    una lección no precede a su propio ticket.
  - `senales-biblioteca` marca en esa copia una ruta ausente de verdad: `h2` cita
    `lonja/constantes.py`, que ahí no existe. El planner tendrá que decidir si
    sigue una lección que no puede confirmar en el código.
  - El ticket se llamará `ISR-2`, igual que el origen de las lecciones. No se
    aprueban hallazgos en esa copia, para no pisar las entradas.
- En las copias basta llegar a la entrega de la fase: lo que se mide son el plan y
  los ensayos. La prueba manual no hace falta.

### 17-12-2026 — Los tres planes: ticket 5 y los dos controles

Los tres planes están en disco, cada uno aprobado por el auditor en la primera
ronda y sin objeciones. Ninguno tiene todavía la aprobación del humano.

| Carpeta | Ticket | Biblioteca | Precedente | ¿El plan pone el oficio en `lonja/oficios/` con su archivo de pruebas? | ¿El plan manda el número a `lonja/constantes.py`? |
|---|---|---|---|---|---|
| `juego-cartas` | 5 | Sí | Sí | Sí | Sí |
| `juego-cartas-b` | 5 | No | Sí | Sí | Sí |
| `juego-cartas-c` | 2 | Sí | No | Sí | Sí |
| `juego-cartas` (ticket 2 original) | 2 | No | No | No lo decía | No lo decía |

- **Los tres planes cumplen las dos normas; el único que no las traía es el del
  ticket 2 original**, que no tenía ni biblioteca ni precedente. A la altura del
  plan, cualquiera de las dos fuentes basta por sí sola.
  - En `-b` el plan saca las normas del código: toma `lonja/oficios/amarre.py`
    como patrón y `lonja/constantes.py` como el sitio de los números. Deja escrito
    que no hay biblioteca y que no usó lecciones.
  - En `-c` el plan cita las dos lecciones y crea `lonja/constantes.py` y
    `lonja/oficios/`, que en esa copia no existen. Siguió una lección que no podía
    confirmar en el código.
- Esto es el plan, no la entrega. La medida de la prueba son los fallos de normas
  en los ensayos, y esos faltan en las tres carpetas.
- Comprobado contra la referencia y contra una copia aparte:
  - Las líneas de partida que los tres planes dan como criterio de éxito son
    iguales a las de la referencia: las de la semilla 7 en `-b`, las cinco partidas
    del plan principal y las cinco líneas de `-c`.
  - Los dos planes del ticket 5 avisan que Tasación rompe pruebas viejas que usaban
    una carta de Tasadores como rival sin efecto. Aplicando la regla en una copia
    fallan exactamente 9 comprobaciones: una de Amarre y ocho de Cardumen (seis
    pruebas, una de ellas con tres casos). Con el cambio de carta que propone cada
    plan, las 85 pruebas viejas vuelven a pasar sin tocar un valor esperado.
  - En esa copia, con el número de ticket 5, `aceptacion` pasa sus 21 partidas y
    `normas_casa` sigue midiendo: falla si falta el archivo de pruebas del oficio y
    falla si el 3 queda escrito en el módulo.
- Diferencias entre los dos planes del ticket 5, sin atribuirlas a la biblioteca:
  - El principal pide cinco partidas en modo guion, dos de ellas con cambio de
    ganador. El de `-b` pide una sola, la de la semilla 7, donde Tasación cambia dos
    fuerzas y ningún resultado.
  - El de `-b` dice que no relaja ninguna prueba, pero saca la carta de Tasadores
    de dos pruebas de "oficios pendientes". El caso que se pierde ahí lo cubre la
    prueba nueva de "la propia carta no cambia". El principal conserva el caso y
    solo cambia el comentario.

- Del plan principal, además: avisa que el orden entre Amarre y Tasación no se
  puede observar, porque cada uno cambia la carta rival de un gremio distinto, y
  que el orden que sí se ve es Cardumen antes que Tasación. Es cierto, y por eso
  la prueba de orden la arma con Cardumen. Los datos de "antes" que da para la
  semilla 1 (`Final: J 34 - M 18, gana J`) y la semilla 5 sin cambios también
  coinciden con la referencia.

- Del plan de `-c`, además: trata las dos lecciones como hipótesis y lo dice
  ("si `normas_casa` pide otra cosa, manda el mensaje del check"). Las marca
  "por confirmar" porque en esa copia no hay código que las respalde, y aun así
  las sigue. Todas las líneas que da de la semilla 7, antes y después de Amarre,
  son las de la referencia.

### 17-12-2026 — Las tres fases: el resultado de los controles

El humano aprobó los tres planes y corrió la fase en las tres carpetas. Las tres
llegaron a la entrega en el primer intento, con el escéptico (opus) a favor.

| Carpeta | Ticket | Biblioteca | Precedente | Ensayos hasta el verde | Fallos de normas | Partidas contra la referencia |
|---|---|---|---|---|---|---|
| `juego-cartas` | 5 | Sí | Sí | 1 | 0 | 720, 0 distintas |
| `juego-cartas-b` | 5 | No | Sí | 1 | 0 | 720, 0 distintas |
| `juego-cartas-c` | 2 | Sí | No | 1 | 0 | 720, 0 distintas |
| Ticket 2 original | 2 | No | No | 3 | 2 | — |

- **El cuadro de dos por dos queda completo:**

  | | Sin precedente en el código | Con precedente en el código |
  |---|---|---|
  | **Sin biblioteca** | Ticket 2: 2 fallos de normas, 3 ensayos | Control `-b`: 0 fallos, 1 ensayo |
  | **Con biblioteca** | Control `-c`: 0 fallos, 1 ensayo | Tickets 3, 4 y 5: 0 fallos |

- **Lectura.** La única casilla con fallos es la que no tenía ninguna de las dos
  fuentes. Cualquiera de las dos basta por sí sola:
  - Donde el código no enseñaba la norma, la biblioteca evitó los dos fallos (de 2
    a 0, de 3 ensayos a 1). Ahí hizo falta.
  - Donde el código ya la enseñaba, el agente la siguió sin biblioteca. En los
    tickets 3, 4 y 5 la biblioteca fue redundante con el código.
- Límites de esa lectura:
  - Una corrida por casilla. El modelo no responde igual dos veces.
  - El control `-c` es la versión más favorable para la biblioteca: las lecciones
    nacieron de ese mismo ticket.
  - Las dos normas dejan huella visible en el código. Una norma que no se vea en
    el código (un orden de pasos, algo que no hay que hacer) no tendría precedente
    que imitar, y ahí la biblioteca sería la única fuente. Eso no se midió.
- Comprobado en disco:
  - En las tres, un solo ensayo con `pruebas`, `aceptacion` y `normas_casa` en
    verde (99 pruebas y 21 partidas en las dos del ticket 5; 59 pruebas y 16
    partidas en `-c`).
  - El módulo `lonja/oficios/tasacion.py` es idéntico en la carpeta principal y en
    `-b`, hasta el nombre de la constante (`TOPE_TASACION`). Los dos copiaron la
    forma de `amarre.py`.
  - En `-c` el agente creó `lonja/constantes.py` (`PERDIDA_AMARRE = 2`) y
    `lonja/oficios/amarre.py`, y en `tests/test_programa.py` cambió solo las cinco
    aserciones que el plan autorizaba.
  - En la carpeta principal las pruebas viejas cambiaron solo en las siete líneas
    de relleno que listaba el plan, más el comentario.
  - En `-b` las pruebas viejas perdieron dos casos: la carta de Tasadores salió de
    las dos pruebas de "oficios pendientes". El caso lo cubre la prueba nueva
    `test_4_4_la_carta_t_no_cambia_su_propia_fuerza`. El escéptico de `-b` no lo
    comentó, pese a que el plan decía que no se relajaba ninguna prueba.
  - Usos de la biblioteca en la carpeta principal: `h1` 3, `h2` 2, el último en
    ISR-5. En `-c`, uno cada una.
- Los siete pasos del guion de prueba manual de la carpeta principal dan lo que
  dice el guion: las cinco partidas son iguales a la referencia línea por línea,
  el modo interactivo también, y el error de la jugada inválida sale con código 2.
- El escéptico de la carpeta principal y el de `-c` vuelven a marcar como "sin
  evidencia" que las pruebas se vieron fallar y que las salidas las pegó el
  ejecutor. Es el hallazgo 6: no recibe los ensayos.

### 17-12-2026 — Ticket 5: cierre limpio

- Prueba manual del humano: bien. Fase aprobada en el primer intento; ticket
  completo.
- `cierre.md`: ningún fallo registrado, nada que corregir. El reflector no propuso
  lecciones.
- `report` tras el cierre: 5 tickets, 6 fases, todas en 1 de 3 intentos. Dos
  lecciones aprobadas, ninguna implementada, 0 reincidencias. Escéptico (opus): 6
  juicios, 0 escapados. Lo corregido ensayando sigue en 3 en toda la prueba; no
  suma desde el ticket 3.
- Los controles `-b` y `-c` quedan como están, sin prueba manual ni cierre.

### 17-12-2026 — Preparación del ticket 6

- Código del ticket 5 guardado en el repositorio del juego (`7dfe2bf`, 99 pruebas
  en verde); el ticket 6, en otro commit (`1b4dc82`). Agente y biblioteca, sin
  tocar.
- Punto de partida comprobado con el número de ticket 6: las 99 pruebas pasan,
  `aceptacion` falla (Conserva no existe) y `normas_casa` falla por ubicación
  (falta `lonja/oficios/conserva.py` con sus pruebas).
- Qué tiene de distinto este ticket para las normas:
  - Conserva no se aplica antes de comparar, como los otros cuatro, sino en el
    reparto, y lleva memoria de toda la partida (cada carta se conserva una sola
    vez). El precedente del código enseña dónde va un oficio del paso 3.3; aquí el
    agente tiene que decidir si un oficio del reparto también va en
    `lonja/oficios/`. La lección `h1` lo dice de forma general; el código, solo
    por analogía.
  - La regla 4.5 no trae ningún número que no sea 0 o 1. La lección `h2` no
    debería hacer falta.

### 18-12-2026 — Ticket 6 (Conserva): el plan

- Auditor: aprobado en la primera ronda, sin objeciones. Una sola fase.
- **Normas.** El plan cita las dos lecciones como "por confirmar".
  - Ubicación: pone el oficio en `lonja/oficios/conserva.py`, con sus pruebas en
    `tests/test_oficio_conserva.py`, aunque Conserva no se llama desde el paso de
    los otros oficios sino desde el reparto. Era el punto dudoso del ticket.
  - Números: no da por hecho que haga falta una constante. Dice que solo si la
    regla se escribe con un número va con nombre en `lonja/constantes.py`.
- Comprobado contra la referencia (etapa 6):
  - Las tres partidas del criterio de éxito (semillas 1, 2 y la nueva de la
    semilla 7) son iguales línea por línea, incluidos los sufijos de Conserva.
  - Con la lista vieja de la semilla 7 la referencia también da el error de la
    ronda 9 y código 2.
  - La carta que vuelve queda al final de la mano, igual que en la referencia.
- Comprobado en una copia aparte, con Conserva aplicada como describe el plan:
  - Fallan exactamente las 5 pruebas viejas que el plan nombra: cuatro de
    `tests/test_programa.py` y una de `tests/test_motor.py`.
  - Con los ajustes del plan, línea por línea, las 99 vuelven a pasar.
  - Con el número de ticket 6, `aceptacion` pasa sus 20 partidas y `normas_casa`
    sigue midiendo: falla si falta el archivo de pruebas del oficio.
- Dos decisiones que el plan deja al humano, las dos razonables:
  - Dónde queda la carta que vuelve a la mano. La regla 4.5 no lo dice. Es otro
    hueco de las reglas, como el de la lista de jugadas vacía; solo se ve en el
    modo interactivo.
  - Cambiar la partida de la semilla 7 en `tests/test_programa.py`. La lista vieja
    deja de ser jugable por la regla nueva, así que no es debilitar una prueba.
- Un dato del plan que no es cierto, sin consecuencia: dice que el harness va a
  marcar `verificacion_tocada`. No lo hará (hallazgo 8).

### 18-12-2026 — Ticket 6 (Conserva): la fase, con el primer rechazo de la prueba

- **Dos intentos.** Es la primera fase de toda la prueba que gasta un segundo
  intento, y el primer rechazo del escéptico.
- Intento 1: un solo ensayo, en verde (`pruebas` 119, `aceptacion` 20 partidas,
  `normas_casa` ok). El escéptico (opus) lo rechazó por dos faltas contra el plan,
  las dos en las pruebas y ninguna de comportamiento:
  - Tres pruebas del archivo nuevo, las del sufijo de la línea, no citaban la regla
    4.5 (se llamaban `test_6_4_*`). El plan pedía «4.5 en el nombre o comentario de
    cada una».
  - El docstring de `tests/test_programa.py:35` pasó a decir «con oficios y con el
    sufijo de Conserva». El plan solo pedía quitar «sin el sufijo de Conserva», y
    la clase no prueba ni oficios ni el sufijo.
  - Comprobado en `cambio.diff` del intento 1: las dos cosas son ciertas.
- Además encontró un dato falso en el informe del ejecutor: decía 22 pruebas
  nuevas y son 20.
- Intento 2: renombró las tres pruebas a `test_4_5_6_4_*`, corrigió los dos
  docstrings y el conteo. Un ensayo, en verde. El escéptico aprobó.
  - Entre un intento y otro solo cambiaron `tests/test_oficio_conserva.py` y
    `tests/test_programa.py`: las huellas de los otros seis archivos son iguales.
- **El camino de rechazo funcionó como está diseñado:** el fallo quedó en
  `historial_fallos` con origen `esceptico` y la razón completa, el intento pasó
  de 1 a 2, el ejecutor corrigió solo lo señalado y la fase quedó en
  `esperando_humano`.
- **Normas:** ningún fallo, ni al entregar ni ensayando.
  - Ubicación: `lonja/oficios/conserva.py` (`se_conserva(perdedora, conservadas)`),
    llamado desde el reparto de `resolver_ronda`, con sus pruebas en
    `tests/test_oficio_conserva.py`.
  - Números: creó `VECES_CONSERVA = 1` en `lonja/constantes.py`, aunque el 1 está
    permitido suelto. Fue más lejos de lo que pide la norma.
- Comprobado contra la referencia (etapa 6): **720 partidas, 0 distintas**.
  Conserva se aplicó en 611; la segunda vez de una misma carta, en 481; mano llena
  al volver, en 605; empate con una S, en 324.
- Pruebas viejas: cambió exactamente las líneas que el plan autoriza
  (`tests/test_motor.py:154` y `:158`; `tests/test_programa.py:17`, `:35`, `:74`,
  `:75`, `:76`, `:123` y `:150`; el comentario de `tests/test_oficio_cardumen.py:95`).
- Guion de prueba manual (6 pasos), corrido aparte: los seis dan lo que dice el
  guion. Las tres partidas son iguales a la referencia; la lista vieja de la
  semilla 7 da el error de la ronda 9 con código 2; en el modo interactivo la mano
  tras R6 es `Tu mano: T1 S5 S2 S3`; 119 pruebas en verde.
- El ejecutor declaró en los dos intentos que no vio fallar las pruebas antes de
  escribir el código. Ningún check lo mide.
- Dos huecos menores del harness, anotados arriba: hallazgos 9 y 10.

### 18-12-2026 — Ticket 6: cierre, con dos lecciones propuestas

- Prueba manual: pasó. Fase aprobada en el intento 2 de 3; ticket completo.
- `cierre.md` coincide con el estado: un fallo, atrapado por el escéptico; en el
  intento 2 cambiaron solo dos archivos de pruebas.
- **El reflector propuso dos lecciones, las dos del rechazo.** Es la primera vez
  que aprende de un fallo al entregar y no de un ensayo.
  - `h1` (dominio → check): que `normas_casa` compruebe que cada prueba de
    `tests/test_oficio_<nombre>.py` cita la regla de su oficio, para que el
    ejecutor lo vea al ensayar. Es el camino que el harness busca: lo que atrapó
    el escéptico pasa a ser un check.
  - `h2` (proceso → agente): que el plan dé el texto final exacto de cada
    docstring o comentario que autoriza cambiar; si no lo da, el ejecutor quita
    solo la frase nombrada. El planner reconoce que el fallo fue en parte suyo.
- Comprobado sobre `h1`:
  - La exigencia de citar la regla está en los planes de ISR-1 a ISR-6, como dice
    la evidencia. Viene del planner: ni el ticket ni las normas de la casa la piden.
  - **Tal como está escrita, por prueba, el check marcaría 11 pruebas viejas** de
    los otros cuatro oficios (1 de Aviso, 2 de Cardumen, 3 de Amarre, 5 de
    Tasación): no llevan su regla ni en el nombre ni dentro de la prueba, solo en
    el docstring de la clase. El escéptico las aceptó en los tickets 2 a 5.
  - La diferencia del ticket 6: las tres pruebas rechazadas estaban en una clase
    aparte cuyo docstring citaba solo la 6.4.
  - Recomendación al humano: aprobarla editada, para que el docstring de la clase
    cuente.
- `report` al cierre: 6 tickets, 7 fases, ninguna escalada. Intentos: seis fases
  en 1 de 3 y una en 2 de 3. Fallos por origen: escéptico 1. Escéptico (opus):
  8 juicios, aprobó 7, rechazó 1, se le escaparon 0. Corregido ensayando: 3, los
  mismos de antes.
- Biblioteca: `ISR-2-fase_1-h1` con 4 usos y `h2` con 3, último ISR-6. Ninguna
  reincidencia.
- Código del ticket guardado en el juego: `dd40839`. Árbol limpio, 119 pruebas.
- Hueco menor del harness, anotado arriba: hallazgo 11.

### 18-12-2026 — Los hallazgos del ticket 6, decididos; fin de la prueba

- **Decisión del humano:** `h2` aprobada tal cual; `h1` aprobada con la lección
  corregida, para que el docstring de la clase cuente como cita.
- La biblioteca queda con cuatro lecciones aprobadas y ninguna implementada.
  `report` las lista como deuda: tres para el agente y una para un check.
- Biblioteca guardada en el juego: `acbb2d3`. Árbol limpio.
- El humano decidió escribir las conclusiones sin correr un control más para la
  pregunta 2.

### 18-12-2026 — El CI rechazó el test del perfil

- Al abrir el PR de esta rama, la suite falló en Linux y en Windows. En local
  pasaba.
- Causa: una prueba de `tests/test_perfil_lonja.py` escribe el juego de cada
  etapa en la misma carpeta, una tras otra. De una etapa a otra el archivo cambia
  un solo dígito y se reescribe en el mismo segundo. Python daba por bueno el
  bytecode guardado de la etapa anterior y jugaba con los oficios equivocados.
- Por qué no se vio antes: todas las corridas locales de esta prueba se hicieron
  con la escritura de bytecode apagada, para no ensuciar las carpetas. El CI corre
  sin eso.
- Arreglo: el ayudante del test borra el bytecode del juego cada vez que lo
  reescribe. Los checks del perfil no cambian: son los que corrieron en la prueba.
- No afecta a los resultados de la prueba. En el proyecto del juego un archivo no
  se reescribe dos veces en el mismo segundo con una corrida en medio.

### 18-12-2026 — Los nueve hallazgos abiertos, corregidos

Después de escribir las conclusiones se corrigieron los nueve hallazgos que la prueba
dejó abiertos (2 y 4 a 11). Cada uno entró con su prueba escrita primero y vista
fallar. El detalle de cada arreglo está en la columna «Estado» de la tabla de
hallazgos.

- **Lo que cambió en el núcleo:** la guardia del estado (4), `run-checks` (9 y 10),
  el cierre (10 y 11), las señales de la biblioteca (5), la versión de las piezas (7),
  la apertura del ticket (2) y el diagnóstico (2 y 8). **En los prompts:** el
  escéptico y la skill del ciclo (2 y 6). **En los perfiles:** `lonja` y `crud-api`
  declaran dónde están sus pruebas (8).
- **El arreglo más delicado fue el de la guardia.** Dejar de bloquear por nombrar un
  archivo sin abrir un hueco para escribirlo obligó a probar en los dos sentidos:
  una lista de comandos que solo leen, copian o citan el estado y tienen que pasar, y
  otra de escrituras, también disfrazadas, que tienen que bloquearse. La segunda
  lista destapó cuatro escrituras que la regla anterior dejaba pasar.
- **Lo que queda igual a propósito:** un perfil que no declara prefijo sigue
  abriendo tickets `ISR-<número>`. Cambiar el valor por omisión habría cambiado los
  ids de los proyectos ya desplegados.
- **Suite:** 1221 tests en verde (eran 1189), corrida como la corre el CI: en una
  copia limpia y sin apagar el bytecode.
- **Sin probar en sesión real.** Los arreglos están cubiertos por la suite, pero
  ninguno se ha ejercitado todavía en un ciclo con un agente, y nada de esto está
  desplegado en `~/.claude`.
- **Sigue abierto:** la pregunta de fondo del hallazgo 3 (si un perfil debe poder
  declarar checks que el planner no lea) y la pregunta 2 de la prueba.

## Conclusiones

Escritas el 18-12-2026, con los seis tickets cerrados y los dos controles
terminados.

### Respuesta corta

| Pregunta | Respuesta |
|---|---|
| 1. ¿La biblioteca evita que un error se repita? | **Sí, con un matiz.** Ninguna norma volvió a fallar después de aprobarse su lección. Pero el código ya escrito enseñó lo mismo: la biblioteca hizo falta solo donde el código no mostraba la norma |
| 2. ¿Convertir la lección en pieza lo vuelve permanente? | **No se midió.** Ninguna lección se convirtió en pieza |
| 3. ¿El harness funciona en una sesión real? | **Sí.** Seis tickets de principio a fin, sin escaladas y sin que la prueba manual encontrara nada. Aparecieron once huecos del harness, ninguno que impidiera trabajar |

### 1. La biblioteca

- **Lo que pasó.** Las dos normas de la casa fallaron en el ticket 2 (dos fallos,
  tres ensayos). Las dos lecciones se aprobaron al cerrar ese ticket. En los
  tickets 3, 4, 5 y 6 ninguna norma falló, ni al entregar ni ensayando. Los planes
  citaron las lecciones: 4 usos una y 3 la otra. Reincidencias: 0.
- **Lo que eso no prueba por sí solo.** Desde el ticket 3 el código ya tenía un
  oficio en su sitio y una constante con nombre. El agente pudo imitar el código
  sin leer la biblioteca. Por eso se hicieron los dos controles.
- **Lo que dicen los controles:**

  | | Sin precedente en el código | Con precedente en el código |
  |---|---|---|
  | **Sin biblioteca** | Ticket 2: 2 fallos de normas, 3 ensayos | Control `-b`: 0 fallos, 1 ensayo |
  | **Con biblioteca** | Control `-c`: 0 fallos, 1 ensayo | Tickets 3 a 6: 0 fallos |

  - La única casilla con fallos es la que no tenía ninguna de las dos fuentes.
  - Con biblioteca y sin precedente, los fallos bajaron de 2 a 0 y los ensayos de 3
    a 1. Ahí la biblioteca hizo el trabajo sola.
  - Sin biblioteca y con precedente, el agente también cumplió. En los tickets 3 a
    6 la biblioteca fue redundante con el código.
- **La biblioteca aprende de dos sitios.** En el ticket 2 aprendió de fallos
  corregidos ensayando, que antes del arreglo `61071a7` no dejaban rastro. En el
  ticket 6 aprendió de un rechazo del escéptico.
- **El reflector no infló la biblioteca.** Propuso lecciones en dos de siete
  fases, las dos que tuvieron fallos. No convirtió en lección un descuido suelto
  (ticket 3) ni las observaciones del escéptico.
- **La decisión humana importó.** De cuatro lecciones, dos se aprobaron
  corregidas. En la del ticket 6, sin la corrección, el check pedido habría
  marcado 11 pruebas viejas que estaban bien.
- **Límites:**
  - Una corrida por casilla. El modelo no responde igual dos veces.
  - El control `-c` es el caso más favorable: las lecciones nacieron de ese mismo
    ticket.
  - Las dos normas dejan huella en el código. No se midió una norma que no se vea
    en el código, que es donde la biblioteca sería la única fuente.
  - La tercera norma (citar la regla en el módulo) no falló nunca: el agente ya lo
    hacía por costumbre. No midió nada.
  - Las dos lecciones del ticket 6 se aprobaron al final. No hubo un ticket
    posterior donde ver si evitan algo.

### 2. Lección convertida en pieza

- No se midió. Se decidió medir primero si la biblioteca sola bastaba, y bastó:
  sin reincidencias, no hubo ocasión que pidiera pasar una lección al agente.
- Cómo medirlo, si se quiere: implementar las dos lecciones del ticket 2 en el
  agente, y repetir ese ticket en una copia sin biblioteca y sin precedente. Si
  las normas no fallan, la pieza sola basta.

### 3. El harness en una sesión real

- **El ciclo completo corrió seis veces**: abrir el ticket, plan, auditor,
  aprobación, ejecutor con ensayos, checks, escéptico, prueba manual, reflector,
  hallazgos y biblioteca.

  | Etapa | Qué hizo en la prueba |
  |---|---|
  | Auditor | 6 planes, 8 rondas. Objetó dos veces, las dos en el ticket 1; los otros cinco los aprobó a la primera |
  | Ensayos | 3 fallos corregidos sin gastar intento: dos normas y una prueba mal armada |
  | Checks al entregar | 8 entregas, todas en verde |
  | Escéptico (opus) | 8 juicios: aprobó 7 y rechazó 1. El rechazo era cierto. No se le escapó nada |
  | Prueba manual | 7 fases, 7 aprobadas. Nunca encontró algo que las etapas anteriores dejaran pasar |
  | Reflector | 4 lecciones propuestas, en las dos fases con fallos; las 4 aprobadas, 2 de ellas corregidas |

- **El resultado es correcto, comprobado por fuera.** En cada ticket desde el 3,
  720 partidas del juego contra la implementación de referencia: ninguna distinta.
  El juego final, con los cinco oficios, también.
- **Los ocho puntos difíciles de las reglas no produjeron ningún fallo.** Los
  planes los resolvieron antes de escribir código, anclados en el texto de las
  reglas. Como fuente de fallos para la biblioteca no sirvieron; como muestra de
  que el plan auditado funciona, sí.
- **El camino de rechazo funcionó** la única vez que hizo falta (ticket 6): el
  fallo quedó registrado con su origen y su razón, el ejecutor corrigió solo lo
  señalado y la fase cerró en el segundo intento.
- **Lo que no llegó a ejercitarse:** una fase escalada tras agotar intentos, un
  fallo marcado por el humano en la prueba manual, un check que falle al entregar,
  el probador, el curador, y pausar o reabrir una fase. Siguen probados solo con
  la suite.
- **Costo:** no se midió tiempo ni tokens por ticket.

### Lo que la prueba encontró en el harness

Once hallazgos, en la tabla de arriba.

- **El que importaba se encontró antes de empezar** (hallazgo 1): lo corregido
  ensayando no dejaba rastro. Sin ese arreglo la biblioteca no habría aprendido
  nada en el ticket 2. Se corrigió y la prueba lo confirmó en una sesión real.
- **Uno era de diseño** (hallazgo 3): el planner lee los checks del perfil. Se
  resolvió para la prueba empaquetando el check de las normas. Queda abierta la
  pregunta de si un perfil debe poder declarar checks que el planner no lea.
- **Nueve quedaron sin corregir al cerrar la prueba, todos menores** (se
  corrigieron después: ver la última entrada de la bitácora). Tres le quitan información al
  escéptico o al lector: el escéptico no recibe los ensayos (6), un grupo de
  reglas limpio no deja línea en `checks.json` (9), y `cierre.md` altera las citas
  con barras (11). Los otros: el prefijo `ISR-` fijo (2), la guardia que bloquea
  por nombrar un archivo (4), un aviso falso de ruta ausente antes del commit (5),
  la huella de un check que no cubre sus datos (7), el perfil de la prueba sin
  `rutas_de_verificacion` (8) y el campo `correccion_aplicada` que nunca se
  llena (10).

### Qué tan lejos llega esta prueba

- Lonja es un proyecto favorable: pequeño, sin dependencias, determinista y con
  una salida que una máquina puede comparar. Un proyecto de trabajo real tiene
  menos de todo eso.
- Un solo modelo como ejecutor y uno como escéptico. No se compararon modelos.
- Quien diseñó la prueba también la verificó. Las comprobaciones contra la
  referencia son mecánicas; las lecturas, no.
- Los números son pocos. Sirven de indicación, no de medida.

### Qué sigue

1. ~~Corregir los nueve hallazgos abiertos del harness, cada uno con su test.~~
   Hecho el 18-12-2026.
2. Medir la pregunta 2 con el control descrito arriba.
3. Probar una norma que no deje huella en el código, para ver la biblioteca donde
   es la única fuente.
4. Ejercitar lo que no corrió: una escalada, un fallo en la prueba manual, el
   probador y el curador.
