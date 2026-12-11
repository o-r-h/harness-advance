---
description: Aprueba el plan del ticket activo; desde ahí queda congelado
argument-hint: "[sin-auditar <motivo>]"
---

Corre este comando y reporta su salida al usuario, sin agregar interpretación:

```bash
python "$HOME/.claude/hooks/cli.py" aprobar-plan
```

Solo si el humano escribió `sin-auditar` seguido de un motivo (`$ARGUMENTS` empieza
por `sin-auditar`), aprueba un plan que el auditor no revisó, con el motivo tal cual
lo escribió:

```bash
python "$HOME/.claude/hooks/cli.py" aprobar-plan --sin-auditar "<motivo>"
```

Nunca agregues `--sin-auditar` por tu cuenta ni inventes el motivo: si el comando
rechaza el plan por no estar auditado, muestra el error y espera.

El plan decide qué checks corre cada fase, si lleva prueba manual y cuántos reintentos
tiene. Por eso lo aprueba el humano: este comando solo corre cuando él escribe
`/plan-ok`, nunca por iniciativa tuya.

Si el comando falla, muestra el error tal cual. No corrijas `plan.json` para que pase
sin decírselo al humano: un plan que cambia es un plan que él tiene que volver a leer.

Si quedó aprobado, dile que la primera fase se arranca con `/fase fase_N` y termina el
turno ahí: no abras la fase por tu cuenta.
