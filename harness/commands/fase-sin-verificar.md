---
description: Acepta seguir con la fase aunque un check no pudo correr, con el motivo
argument-hint: "<motivo>"
---

`run-checks` salió con 3: algún check no pudo correr y lo que debía comprobar quedó
sin comprobar. Seguir así es una decisión del humano, y la toma con este comando.

Si no dio motivo (`$ARGUMENTS` está vacío), no corras nada: pídele el motivo y termina
el turno. El motivo queda escrito en `checks.json` y el escéptico lo lee.

Si lo dio, corre:

```bash
python "$HOME/.claude/hooks/cli.py" run-checks --aceptar-sin-verificar "$ARGUMENTS"
```

Usa el motivo tal cual lo escribió el humano: no lo resumas ni lo mejores. Nunca
corras este subcomando con `--aceptar-sin-verificar` por tu cuenta.

Si el comando falla, muestra el error tal cual: un fallo bloqueante de otro check no
se tapa aceptando el que no corrió.

Si sale con 0, la fase quedó en `en_verificacion`: sigue el ciclo de la skill
`ticket-loop` desde el escéptico, y dile qué check no corrió y qué quedó sin comprobar.
