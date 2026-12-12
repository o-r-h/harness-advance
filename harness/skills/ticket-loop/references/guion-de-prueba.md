## El guion de prueba y la prueba asistida

### Quién corre cada paso

Cada paso del JSON de `generar-prueba` lleva `paso`, `esperado` y `quien`:

- `agente`, si se puede correr con el navegador automatizado de la sesión y
  consultas de solo lectura. Lleva siempre `esperado`: sin eso el probador no tiene
  contra qué comparar y el CLI lo rechaza. Recargar (F5) sí es `agente`: para la
  página es lo mismo.
- `humano`, con su `motivo`, si exige login, pagar o cobrar, algo que hace el
  navegador y no la página (reabrir una pestaña cerrada, cerrar el navegador y
  volver), comparar contra el mockup, o datos que el agente no puede preparar.

Si la sesión no tiene navegador automatizado, o `.claude/prueba_asistida.json` dice
`"navegador": null`, solo son `agente` los pasos que no lo necesitan: consultas de
solo lectura y llamadas a la API.

### Prueba asistida

Si `generar-prueba` contó pasos del probador, invoca al **subagente `probador`, con
contexto aislado** y con el modelo que diga `CLI modelo-agente probador` (si no imprime
nada, sin `model`). Dale la carpeta del intento, el `criterio_exito`, la URL, los
datos y el contenido de `.claude/prueba_asistida.json` (qué navegador, qué base y
qué herramientas tiene prohibidas). **No le pases tu conversación con el ejecutor ni
el veredicto del escéptico.** Deja `prueba_asistida.md`, `evidencia/` y
`probador_entrada.json` en el intento.

- Si reporta `bloqueado: falta login`, pídele al humano que inicie sesión en la
  ventana del navegador automatizado y vuelve a invocarlo. No teclees
  credenciales tú tampoco.
- Cuando termine, registra su resultado **tal cual**, sin corregirlo ni quitarle
  pasos: `CLI record-probador --archivo <intento>/probador_entrada.json`. Si el CLI
  lo rechaza, devuélvele el error al probador **una vez**.
- Si el CLI dice que la fase volvió a `en_correccion`, el probador vio fallar un
  paso: **no le muestres el guion al humano**. Vuelve al paso 2 del ciclo con el
  `historial_fallos` completo, como tras un rechazo del escéptico. No gasta un
  intento del plan, y el probador solo puede devolver la fase 2 veces.
- Si dice que el probador ya llegó a su tope, o no hubo fallas, sigue al paso 7:
  muéstrale al humano lo que imprimió el CLI. No corrijas ni reintentes por tu cuenta.
