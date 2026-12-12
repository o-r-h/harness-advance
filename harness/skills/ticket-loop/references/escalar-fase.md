## Cuando una fase escala

Al agotarse los reintentos, la fase queda en `escalado`. No arranques otro intento
ni pases a la fase siguiente. Reporta al humano, en este orden:

1. Qué se intentó en cada intento y qué falló, tomado del `historial_fallos`.
2. Qué patrón se repite entre los fallos.
3. Si el patrón es un fallo del escéptico que ya apareció más de una vez,
   propón la corrección según la escalera *dónde va cada corrección*: la pieza más
   barata que lo habría atrapado. Ese es el ciclo de mejora del harness: convertir
   juicio caro en verificación barata.

Haya o no patrón, después del reporte ejecuta siempre "Al cerrar una fase"
(`references/cerrar-fase.md`): la fase escalada es la que más enseña. Esto vale
también cuando la fase escaló por un `/fase-fallo`.

Cierra el reporte diciéndole al humano qué puede hacer, porque la fase no sale de
`escalado` sola (`open-fase`, `run-checks` y la aprobación la rechazan):

- `/fase-reabrir "<qué cambia>"`: le da un intento más (`--intentos N` para más) y
  la devuelve al ciclo. Vale tanto si da una indicación nueva como si corrigió algo
  a mano y quiere que se verifique.
- Cambiar el plan: se corrige, pasa otra vez por `/plan-ok` y después se reabre.
- Dejarla escalada: las fases que dependen de ella siguen bloqueadas.

**No reabras la fase por tu cuenta** ni toques `fase_state.json`: cuántos intentos
más vale la fase lo decide quien paga por ellos.

## Cuando el humano reabre la fase

Tras `/fase-reabrir` la fase queda en `en_correccion` con un intento nuevo. En
`fase_state.json`, el último `motivo` de `reaperturas` es la indicación del humano
para este intento, y manda sobre lo que se intentó antes: pásaselo al ejecutor junto
con el `historial_fallos` completo y sigue el ciclo desde la ejecución. Cuando la
fase vuelva a cerrarse, "Al cerrar una fase" corre otra vez: el reflector propone
una ronda nueva y los hallazgos que el humano ya resolvió se conservan.
