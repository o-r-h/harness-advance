---
name: ticket-loop
description: >-
  Conduce el ciclo de una fase del harness: ejecutar, verificar con scripts,
  verificar con el escéptico, generar el guion de prueba manual y detenerse en
  el gate humano. Usar cuando se trabaje un ticket bajo el harness — al abrir
  un ticket, al arrancar una fase, o al retomar tras un fallo.
---

# Ciclo de fase

`CLI` = `python "$HOME/.claude/hooks/cli.py"`. **Todo cambio de estado pasa por el
CLI.** No edites `fase_state.json`, `checks.json` ni `veredicto.json` a mano: si te
sientes tentado a hacerlo, es que falta un subcomando. En Claude Code un hook lo
impide, y también que corras una decisión del humano (aprobar el plan, dar por buena
la prueba, seguir sin verificar, decidir sobre una lección) sin que él haya escrito
su comando en ese turno. Si te bloquea, no busques otro camino: muéstrale al humano
lo que necesita para decidir y detente.

Los archivos de trabajo del ciclo (el veredicto del escéptico, los pasos del guion,
la propuesta del reflector) van **dentro de `.harness/tickets/<id>/`**, nunca en el
resto del proyecto: ahí contarían como cambio de la fase.

**El estado está en disco, no en la conversación.** Al empezar una sesión, tras una
compactación o si dudas de dónde quedó el ticket, corre `CLI estado`: dice el plan,
cada fase, a quién le toca y el siguiente paso.
Parte de ahí, no de tu memoria de la conversación.

## Qué leer en cada situación

Estas partes del ciclo viven en archivos aparte, junto a esta skill. **Léelo
entero antes de actuar** cuando llegues a esa situación; no las apliques de memoria.

| Situación | Archivo |
|---|---|
| El plan pasó `validate` o lo acabas de corregir ("Auditar el plan") | `references/auditar-plan.md` |
| Vas a escribir el guion de prueba o a invocar al probador | `references/guion-de-prueba.md` |
| La fase quedó `aprobada` o `escalado` ("Al cerrar una fase") | `references/cerrar-fase.md` |
| La fase quedó `escalado` ("Cuando una fase escala") | `references/escalar-fase.md` |
| El humano pausa, cambia de tema o retoma ("Pausar una fase") | `references/pausar-fase.md` |

## Al abrir un ticket

0. `CLI hallazgos-pendientes`. Si hay hallazgos pendientes de fases anteriores,
   muéstralos antes de seguir y deja claro que **no bloquean**: el ticket se abre
   igual y el humano los resuelve cuando pueda.
1. Pide el requerimiento (pegado o en `.md`). Lo guardas en el paso 3, cuando el
   ticket ya tiene id, **tal cual, sin resumir ni corregir**.
2. Pregunta **una sola vez**: número de ticket, nombre del desarrollador y fecha
   (`DD-MM-YYYY`). No los inventes ni los deduzcas del sistema.
3. `CLI open-ticket --nroticket <nro> --desarrollador "<NOMBRE>" --fecha <DD-MM-YYYY> --perfil <perfil>`
   El CLI arma el `<id>` con el `prefijo_ticket` del perfil y lo imprime: no lo armes
   tú. Guarda el requerimiento en `.harness/tickets/<id>/ticket.md`.
   Si avisa que la prueba asistida no está configurada, ofrécele `/harness-setup`
   **una vez** y sigue: no bloquea, sin setup todos los pasos del guion son `humano`.
4. Invoca la skill `task-planner` para producir `plan.md` y `plan.json`. Si existe
   `.claude/biblioteca/INDEX.md`, pásaselo: una lección de la biblioteca es
   hipótesis, y si el plan la usa, la ancla como `por_confirmar`. Si el perfil
   tiene **más de un agente** en `.claude/agents/` (p. ej. uno de backend y otro de
   frontend), cada fase lleva `agente_ejecutor` con el nombre del que la ejecuta, y
   una fase no mezcla stacks: si toca los dos, se parte en dos fases con `depende_de`.
5. `CLI validate --contrato plan --archivo .harness/tickets/<id>/plan.json`
   Si falla, corrige el plan. **No abras ninguna fase con un plan inválido.** Si
   rechaza una de las `citas`, es que no está copiada de `ticket.md`: cópiala. Si
   rechaza un anclaje `verificado`, es que no existe: corrígelo o es `por_confirmar`.
6. **Auditar el plan**: invoca al subagente `auditor` y registra lo que diga con
   `CLI record-auditoria`, como indica `references/auditar-plan.md`. Mientras el
   CLI diga que quedan rondas, corrige el plan y vuelve a auditar; cuando diga que
   no hay objeciones o que se alcanzó el tope, sigue.
7. `CLI resumen-plan`. Muéstrale al humano la ruta de `plan.md` y esa salida tal
   cual: dice, por fase, qué checks corren, si lleva prueba manual y cuántos
   reintentos tiene, avisa de las fases que se cierran sin humano o sin checks, y
   trae lo que objetó el auditor y sigue sin resolver.
   **Detente ahí.** El plan lo aprueba el humano con `/plan-ok`; hasta entonces el
   CLI no abre ninguna fase. **No corras `aprobar-plan` por tu cuenta.**

Desde la aprobación el plan queda congelado. Si el CLI dice que `plan.json`
**cambió después de que el humano lo aprobó**, no sigas ni lo "arregles": dile qué
cambió y por qué. Él lo devuelve a como estaba o lo aprueba de nuevo con `/plan-ok`. Cambiar
el `criterio_exito`, los checks o la prueba manual de una fase para que pase es lo
mismo que debilitar un check.

## El ciclo de una fase

1. **Abrir:** `CLI open-fase --fase fase_N`. Si una dependencia no está aprobada, el
   CLI lo rechaza — respeta ese orden, no lo saltes. Si la fase estaba `pausada`, `open-fase` la reanuda.
2. **Ejecutar:** delega el trabajo al subagente indicado en el campo
   **`agente_ejecutor`** de la fase (`open-fase` lo imprime en la línea `Ejecutor:`).
   Si la fase no lo trae, al **subagente ejecutor del perfil** (el agente
   del perfil). Pásale:
   - la fase completa de `plan.json` (pasos, criterio de éxito, anclajes, `citas`);
   - **la ruta de `ticket.md`** (la línea `Requerimiento:` de `open-fase`), para que
     lea el pedido con las palabras del humano. **El requerimiento va por
     referencia: no se lo resumas ni se lo cuentes con tus palabras.** Los nombres,
     mensajes y ejemplos se copian de ahí, no de tu memoria;
   - `ticket_context.json`, para que los comentarios de auditoría lleven los valores
     correctos;
   - el **`historial_fallos` completo** si `intento_actual > 1` — todos los fallos, no
     solo el último: corregir el más reciente reintroduciendo uno viejo es una regresión;
   - las `herramientas_permitidas` de la fase;
   - estas tres reglas, tal cual:
     - **Un check no se pasa debilitándolo.** No relajes `rules.json`, no toques
       `.claude/checks/` ni cambies, saltes o borres un test para que pase. Si crees
       que la comprobación está mal, detente y dilo: lo decide el humano.
     - **Si tras un arreglo real vuelve a fallar por la misma causa, detente** y
       reporta qué intentaste y por qué no alcanzó, en vez de probar variantes.
     - **Antes de entregar, ensaya:** `CLI run-checks --ensayo` corre los mismos
       checks y no gasta intento (hasta 3 por intento). Corrige lo que marque.

   Mientras trabaja, el hook `PostToolUse` puede devolverle violaciones de reglas.
   **Eso es autocorrección, no un reintento:** que las corrija y siga.
3. **Documentar:** el ejecutor escribe `intento_N/resultado.md` con lo que hizo y la
   evidencia (rutas, líneas, salidas de comando). Esto ya no se pide a mano.
4. **Checks:** `CLI run-checks`. Guarda en `checks.json` la huella del cambio: desde
   aquí, **nadie toca el código hasta el veredicto del humano**.
   - Exit 1 → hay errores bloqueantes. El CLI ya registró el fallo (origen `check`)
     y sumó el intento. Si la fase quedó `escalado`, lee
     `references/escalar-fase.md`. Si no, mira la **regla de parada** de abajo y
     vuelve al paso 2 con el historial actualizado. **No invoques al escéptico**: es
     más caro y estos fallos son hechos, no opiniones.
   - Exit 3 → algún check **no pudo correr** (`error_check`; `checks.json` dice
     `no_verificado`). No es un fallo del código: no se gastó intento y la fase no
     avanzó. Tampoco es un "ok". Si lo que falta está a tu alcance sin tocar el check
     (levantar algo del entorno), hazlo y repite `run-checks`. Si no, muéstrale al
     humano qué check no corrió y por qué, y detente. **No agregues
     `--aceptar-sin-verificar` por tu cuenta**: seguir así lo decide el humano
     escribiendo `/fase-sin-verificar <motivo>`. Cuando lo haga, dile al escéptico
     qué quedó sin comprobar.
   - Exit 0 → la fase pasa a `en_verificacion`. Lee los `warning` de `checks.json` y
     pásaselos al escéptico. Un `verificacion_tocada` dice que la fase tocó algo que
     la verifica sin que el plan lo pida: el escéptico tiene que mirarlo.
5. **Escéptico:** `CLI` no lo invoca; lo invocas tú como **subagente `skeptic`, con
   contexto aislado**. Dale el diff, el `criterio_exito`, los `anclajes`, las `citas`
   y la ruta de `ticket.md`, `checks.json`, el `ensayos.json` del intento si existe
   (lo que el ejecutor ensayó) y el `historial_fallos`. **No le pases tu
   conversación con el ejecutor** — un verificador que leyó el razonamiento ya está
   contaminado. Si tu anfitrión corre los subagentes en segundo plano (ZCode),
   **no termines tu turno mientras el escéptico trabaja**: espera su resultado, que te
   llega como aviso.

   **El diff no lo armas tú:** `run-checks` lo escribe en `intento_N/cambio.diff`
   (la línea `Diff de la fase:`), medido igual que la huella. Pásale esa ruta al
   escéptico, sin recortarla ni resumirla. Trae lo commiteado a mitad de fase y deja
   fuera lo que ya estaba sin commitear al abrirla.

   **Con otro modelo.** Quien juzga no debe compartir los puntos ciegos de quien hizo
   el trabajo. El ejecutor es el `agente_ejecutor` de la fase (su modelo está en el
   `model:` de su `.md`) o, si no hay, tú (tu modelo está en tu contexto). Si el `.md`
   dice `model: inherit` o no tiene `model:`, el agente corre con tu modelo: pasa el tuyo. Pregunta
   cuál toca: `CLI modelo-esceptico --ejecutor <modelo del ejecutor, o desconocido>`.
   Después, según tu anfitrión:
   - **Si la invocación admite el parámetro `model`** (Claude Code): invoca al subagente
     `skeptic` con ese valor en `model`, y regístralo:
     `CLI record-veredicto --archivo <ruta> --modelo-esceptico <ese mismo valor>`.
   - **Si no lo admite** (ZCode): el `skeptic` juzga con el `model:` de su propia
     definición. Invócalo sin pasarle `model`, y registra ese modelo, que
     `modelo-esceptico` también te dice:
     `CLI record-veredicto --archivo <ruta> --modelo-esceptico <modelo del escéptico>`.
   Si rechazó, el CLI ya incrementó el intento: mira la regla de parada y vuelve al
   paso 2. Si el CLI dice que **el código cambió después de `run-checks`**, nombra
   los archivos: el veredicto no vale para ese código. Vuelve al paso 4 y al
   escéptico; no se gasta intento.

   Lo que se escriba en `.claude/biblioteca/` mientras la fase está abierta (por
   ejemplo, un hallazgo resuelto a mitad de fase) aparece en el diff que ven
   `run-checks` y el escéptico, pero **no es parte del cambio de la fase**: díselo
   al escéptico para que no lo juzgue como tal.
6. **Guion de prueba:** si el escéptico aprobó y la fase requiere prueba manual, lee
   `references/guion-de-prueba.md`. Deriva del `criterio_exito` y de las `citas` una
   lista de pasos concretos —clic por clic, con qué debería verse en cada uno,
   ejecutables por alguien que no leyó el código— y córrela:
   `CLI generar-prueba --pasos-json <archivo>`. Si contó pasos del probador, invoca
   al subagente `probador` y registra su resultado con `CLI record-probador`, como
   dice ese archivo. Si vio fallar un paso, la fase vuelve a corrección: paso 2.
   Si la fase **no** requiere prueba manual y el escéptico aprobó, la fase ya quedó
   `aprobada`: lee `references/cerrar-fase.md` y ejecútalo.
7. **Detente.** Muestra `prueba_manual.md` y, si existe, el resumen de
   `prueba_asistida.md` con lo que le queda al humano. El humano responde
   `/fase-ok` o `/fase-fallo`. **No aproximes, no supongas, no cierres la fase por
   tu cuenta:** ni los checks ni el probador sustituyen al humano. Un paso del
   probador `simulado` o `no ejecutado` no cuenta como pasado.

## Regla de parada

**Con los checks la aplica el CLI:** un check bloqueante que falla en
dos entregas seguidas escala la fase aunque queden intentos. El ensayo avisa antes.

Con el escéptico y la prueba manual te toca a ti.
Antes de lanzar otro intento, compara el fallo nuevo con el `historial_fallos`. Si
**la causa es la misma que la de un intento anterior** y el arreglo que se hizo era
real, no gastes otro intento igual: detente y escala al humano con los dos fallos,
qué se cambió entre uno y otro y por qué no alcanzó. Él decide si se sigue, se
cambia el plan o se pausa con `/fase-pausa`. Insistir con variantes del mismo
arreglo solo agota los reintentos.
