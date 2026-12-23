---
description: Muestra cuánto tiempo y cuántos tokens se han gastado hasta ahora
argument-hint: [ticket] [desde=DD-MM-YYYY] [hasta=DD-MM-YYYY]
---

Lo que pidió el usuario: `$ARGUMENTS`

Corre el comando y muestra su salida al usuario tal cual, sin resumirla ni interpretarla.
Traduce así lo que escribió; lo que no escribió no se agrega:

- un id de ticket (`ISR-6`) es `--ticket ISR-6`
- `desde=DD-MM-YYYY` es `--desde DD-MM-YYYY`
- `hasta=DD-MM-YYYY` es `--hasta DD-MM-YYYY`

```bash
python "$HOME/.claude/hooks/cli.py" consumo
```

Solo lee: no cambia nada. Si el comando rechaza una fecha o un ticket, muestra el error.

Termina el turno ahí. No retomes la fase ni corras el siguiente paso por tu cuenta.
