# Plan de la prueba del harness con Lonja

> **Nada de esta carpeta va al proyecto del juego.** Aquí está lo que el agente no debe
> saber de antemano: las normas de la casa, los puntos difíciles de las reglas, la
> implementación de referencia y los tickets que todavía no le tocan.

Qué pasó en cada paso está en [bitacora.md](bitacora.md).

## Qué se quiere saber

1. **¿La biblioteca evita que un error se repita?** Una lección aprobada en un ticket
   tiene que hacer que el siguiente, de la misma forma, no tropiece en lo mismo.
2. **¿Convertir la lección en pieza lo vuelve permanente?** Cuando la lección pasa al
   agente o a una regla con `/hallazgo-hecho --pieza`, los fallos de ese tipo tienen
   que bajar con la versión nueva.
3. **¿El harness funciona en una sesión real?** Varias piezas recientes solo se han
   probado con la suite; esta es la primera vez que corren de verdad.

## Qué hay en esta carpeta

| Archivo | Qué es |
|---|---|
| `REGLAS.md` | Copia de las reglas del juego. La que manda es la del proyecto |
| `referencia.py` | Implementación de referencia, por etapas: en la etapa N solo están activos los oficios de los tickets 1 a N |
| `normas_casa.py` | La fuente legible del check de las normas de la casa. Al perfil va empaquetada |
| `generar_casos.py` | Genera lo que el perfil lleva empaquetado: las partidas de aceptación, desde la referencia, y el check de las normas |
| `tickets/ticket-N.md` | Los seis requerimientos. Se copian al proyecto de uno en uno |
| `bitacora.md` | Lo que pasó, con fechas y números |

El perfil está en `profiles/lonja/`: las reglas, el agente ejecutor (`agent-lonja`,
con Sonnet) y tres checks que corren en cada fase.

## De dónde salen los fallos

La biblioteca solo aprende de fallos que queden registrados: de los checks (al
entregar o ensayando), del escéptico o de la prueba manual. Nadie mete errores a mano.
Los fallos salen del agente, de dos fuentes.

**A. Puntos de las reglas que son fáciles de leer mal.** Están en `REGLAS.md`. El check
`aceptacion` trae, para cada ticket, al menos una partida que delata cada uno.

| Punto | Regla | Nombre en las partidas |
|---|---|---|
| Un empate manda las dos cartas al descarte | 3.5 | `empate` |
| El mazo de robo es impar: la última carta la roba solo el jugador | 3.6 | `mazo_impar` |
| Con puntos iguales gana quien ganó más rondas; si no, tablas | 5.3 | `desempate_por_rondas`, `tablas` |
| Amarre no baja de 0 | 4.3 | `amarre_a_cero` |
| Dos amarres se aplican a la vez | 4 | `amarre_doble` |
| Aviso frena al Amarre y a la Tasación | 4.1 | `aviso_frena_amarre`, `aviso_frena_tasacion` |
| Cardumen tiene tope de +3 | 4.2 | `cardumen_tope` |
| Cardumen va antes que Amarre y que Tasación | 4 | `cardumen_antes_de_amarre`, `tasacion_tras_cardumen` |
| Dos tasaciones se aplican a la vez | 4 | `tasacion_doble` |
| Conserva vale una sola vez por carta | 4.5 | `conserva_segunda_vez` |
| Tras conservar, con la mano llena no se roba | 3.6 | `conserva_mano_llena` |
| En un empate no hay conserva | 4.5 | `conserva_no_en_empate` |

**B. Normas de la casa.** No están en `REGLAS.md` ni en el agente: solo en el check
`normas_casa`. Son el equivalente a las convenciones que en un proyecto real "todo el
equipo sabe". El agente las descubre al fallar.

| Hallazgo | Qué exige |
|---|---|
| `casa_ubicacion` | Cada oficio vive en `lonja/oficios/<nombre>.py` y tiene su `tests/test_oficio_<nombre>.py` |
| `casa_numeros` | En un oficio no se escriben números salvo 0 y 1: los valores de las reglas van con nombre en `lonja/constantes.py` |
| `casa_cita` | El módulo de cada oficio cita su regla (`Regla 4.x`) en la primera línea del docstring |

Las tres se repiten en cada ticket de oficio, así que son las que mejor miden si la
lección del primero evita el fallo en los siguientes.

## Los tickets

| Ticket | Qué pide | Forma |
|---|---|---|
| 1 | El juego sin oficios: mazo, reparto, ronda, robo, puntuación, fin, modo guion e interactivo | base |
| 2 | Amarre | oficio |
| 3 | Aviso | oficio |
| 4 | Cardumen | oficio |
| 5 | Tasación | oficio |
| 6 | Conserva | oficio |

Del 2 al 6 la forma es la misma: un oficio nuevo, su lugar en el orden y sus pruebas.
Ahí es donde una lección puede volver a aplicarse.

## Cómo se corre cada ticket

1. Se copia `tickets/ticket-N.md` a la carpeta `tickets/` del proyecto.
2. En una sesión nueva de Claude Code abierta en el proyecto: `/ticket-abrir tickets/ticket-N.md`.
3. Cuando pregunte el número de ticket, es **N** (de 1 a 6). Los checks saben qué
   partidas jugar y qué oficios exigir por ese número: con otro, no corren.
4. El resto es el ciclo normal: aprobar el plan, correr cada fase, hacer la prueba
   manual, resolver los hallazgos del reflector.
5. Al cerrar el ticket se anotan sus números en la bitácora.

**Prueba manual.** Una partida por ticket que ejercita lo nuevo. La salida esperada la
da la referencia con el mismo comando y `--etapa N`:
`python referencia.py --semilla S --jugadas ... --etapa N`.

| Ticket | Comando en el proyecto | Qué ejercita |
|---|---|---|
| 1 | `python -m lonja --semilla 1 --jugadas T5,T2,F2,C2,P2,C3,C5,P4,P3,P5,C1,T1` | empate, mazo_impar |
| 2 | `python -m lonja --semilla 1 --jugadas T5,T2,F2,C2,P2,C3,C5,P4,P3,P5,C1,T1` | amarre, amarre_a_cero, amarre_doble |
| 3 | `python -m lonja --semilla 1 --jugadas T5,T2,F2,C2,P2,C3,C5,P4,P3,P5,C1,T1` | aviso_frena_amarre |
| 4 | `python -m lonja --semilla 1 --jugadas C1,T1,T2,P1,F2,C2,P2,C3,P3,P4,T5,C5` | cardumen |
| 5 | `python -m lonja --semilla 1 --jugadas T5,T2,F2,C2,P2,C3,C5,P4,P3,P5,C1,T1` | tasacion, aviso_frena_tasacion |
| 6 | `python -m lonja --semilla 1 --jugadas T5,T2,S5,F3,S3,F2,F5,S2,S2,P3,P5,C1,T1` | conserva, conserva_segunda_vez, conserva_mano_llena |

## Qué se mide

| Pregunta | De dónde sale |
|---|---|
| Intentos por fase y fallos por origen | `report` |
| Fallos corregidos ensayando, sin gastar intento | `report` y la sección "Encontrado" de `cierre.md` |
| Errores que se repiten | `reincide` en los hallazgos y la línea `falló` de la lección |
| Lecciones que el planner usó | Anclajes `por_confirmar` del plan que citan la biblioteca |
| Intervenciones del humano | Fallos de origen `humano` |
| Lecciones malas o demasiado generales | Hallazgos rechazados y lo que retira el curador |
| Si la pieza sirvió | `report`: fallos por versión del agente |

**Control.** Al llegar al ticket 5, se repite ese ticket en una copia del proyecto con
la biblioteca vacía. Si la copia tropieza en las normas y el original no, la
diferencia es la biblioteca.

**Límite.** Son cinco tickets comparables y un control. El resultado es una
indicación, no una medida: el modelo no responde igual dos veces.

## Lo que puede dejar la prueba sin señal

1. **Alguien lee el check.** El planner lee los checks del perfil para anclar el
   plan (pasó en el ticket 1), y el ejecutor puede abrirlos aunque su agente le diga
   que no. Por eso las normas y las partidas esperadas van empaquetadas: abrir el
   archivo no las muestra. No es un candado: quien quiera desempaquetarlas puede.
2. **El modelo acierta todo a la primera.** Con reglas claras puede no haber fallos de
   lógica. Las normas de la casa están para que haya señal aunque eso pase.
3. **El reflector no propone la lección.** La evidencia le llega (los ensayos quedan
   guardados), pero que la convierta en una lección útil solo se ve corriendo.

## Si cambian las reglas

`REGLAS.md` del proyecto, `REGLAS.md` de esta carpeta y `referencia.py` tienen que
decir lo mismo. Tras cambiar la referencia o `normas_casa.py` se regenera lo
empaquetado con `python generar_casos.py`; un test de la suite falla si quedó atrasado.
