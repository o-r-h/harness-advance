---
description: Muestra o cambia los topes del ciclo y el modelo de cada subagente en este proyecto
argument-hint: [clave=valor ...] | --restablecer
---

El usuario quiere ver o cambiar los ajustes del harness en este proyecto. Sus
argumentos: `$ARGUMENTS`. `CLI` = `python "$HOME/.claude/hooks/cli.py"`; si el
directorio actual no está dentro del proyecto, agrega `--project <ruta del proyecto>`.

**Sin argumentos**, corre `CLI ajustes` y muéstrale la salida: cada tope y cada
subagente con su valor vigente y el de siempre. Los ajustes no los cambias tú ni los
propones a medias: si quiere otro valor, lo escribe él en este mismo comando.

**Con argumentos**, pásalos **tal cual**, sin agregar, quitar ni corregir ninguno:

```bash
python "$HOME/.claude/hooks/cli.py" ajustes <los clave=valor que escribió>
```

- Topes: `ensayos` (checks sin entregar, por intento), `devoluciones_probador` (veces
  que el probador devuelve una fase; `0` = nunca) y `rondas_auditoria` (idas y vueltas
  entre el auditor y el planner).
- Modelo por rol: `auditor`, `esceptico`, `probador`, `reflector`, `curador`, con un
  alias de Claude (`haiku`, `sonnet`, `opus`, `fable`) o `proveedor/modelo`.
- `clave=defecto` quita ese ajuste. `--restablecer`, solo si él lo escribió, los quita
  todos.

Si el CLI rechaza un valor, muéstrale el error y detente: no pruebes otro por tu
cuenta. La guardia solo deja pasar los valores que él tecleó en este turno.

El modelo del ejecutor no va aquí: es un agente del perfil y se cambia en el `model:`
de su `.md`, en la carpeta de agentes del proyecto. Los ajustes quedan en
`.claude/ajustes.json` y valen desde el siguiente paso del ciclo; el modelo de un
subagente, desde la próxima vez que se le invoque.
