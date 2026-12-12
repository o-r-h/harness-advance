---
description: Reabre una fase escalada con un intento más y la indicación del humano
argument-hint: [fase_N] "<qué cambia en este intento>" [--intentos N]
---

El usuario decide reabrir una fase que quedó en `escalado`. Sus argumentos: `$ARGUMENTS`

Si no dio motivo, no corras nada: pídele que diga qué cambia en el intento que sigue
(una indicación nueva, un criterio aclarado, algo que ya corrigió a mano). Sin eso el
intento repetiría los anteriores.

Con motivo, córrelo. Sin `fase_N` se reabre la fase activa:

```bash
python "$HOME/.claude/hooks/cli.py" reabrir-fase --motivo "<motivo>"
```

Si el primer argumento es un `fase_N`, pásalo aparte:

```bash
python "$HOME/.claude/hooks/cli.py" reabrir-fase --fase fase_N --motivo "<motivo>"
```

Agrega `--intentos N` solo si el humano lo escribió él mismo; por defecto la fase
recibe un intento.

Si el comando falla, muestra el error tal cual. No edites el estado a mano: el CLI es
el único que escribe estado.

Si la fase quedó reabierta, sigue con "Cuando el humano reabre la fase" de la skill
`ticket-loop` (`references/escalar-fase.md`) y corre el ciclo de la fase desde la
ejecución.
