---
description: Muestra dónde quedó el ticket activo y qué sigue, leído del disco
---

Corre este comando y muestra su salida al usuario tal cual, sin agregar interpretación:

```bash
python "$HOME/.claude/hooks/cli.py" estado
```

Solo lee: no cambia nada. Es lo mismo que una sesión nueva recibe al arrancar en
Claude Code.

Termina el turno ahí. No retomes la fase ni corras el siguiente paso por tu cuenta:
lo que sigue lo pide el usuario (por ejemplo con `/fase fase_N`).
