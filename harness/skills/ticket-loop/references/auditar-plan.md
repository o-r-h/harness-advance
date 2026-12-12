# Auditar el plan

Antes de que el humano vea el plan, lo lee alguien que no lo escribió. Quien planificó
ya se convenció de que el plan está bien; el auditor llega sin esa convicción.

## Cómo invocar al auditor

Pregunta con qué modelo va: `CLI modelo-agente auditor`. Si imprime uno y tu
invocación admite `model`, pásaselo; si no imprime nada, invócalo sin `model`.

Invoca al subagente `auditor` y pásale **solo rutas**:

- `.harness/tickets/<id>/ticket.md`
- `.harness/tickets/<id>/plan.json`
- `.harness/tickets/<id>/plan.md`
- `.claude/rules.json`
- la raíz del proyecto

**No le pases** tu razonamiento, un resumen del plan, por qué elegiste ese diseño ni
qué objetó la ronda anterior. Si el plan solo se entiende con tu explicación, eso ya
es un defecto del plan. Cada ronda es un auditor nuevo que lee el plan por primera vez.

Guarda su JSON, tal cual, en `.harness/tickets/<id>/auditoria_entrada.json` y
regístralo:

`CLI record-auditoria --archivo .harness/tickets/<id>/auditoria_entrada.json`

No edites el JSON del auditor: si una objeción te parece equivocada, queda registrada
igual y la decide el humano.

## Qué hacer con lo que diga el CLI

- **Sin objeciones** → sigue con `CLI resumen-plan` y el humano.
- **Con objeciones y rondas por delante** → corrige el plan **solo en lo que señalan
  las objeciones**: no aproveches para rediseñar. Actualiza `plan.md` y `plan.json`
  juntos, corre `CLI validate` otra vez y vuelve a auditar. Una objeción que no
  compartes no se discute con el auditor ni se "arregla" a medias: déjala como está
  y díselo al humano al mostrarle el resumen.
- **Tope de rondas** → no corrijas más ni vuelvas a auditar. Las objeciones que
  quedan van al humano tal cual, en `CLI resumen-plan`. Es su decisión aprobar el
  plan así, pedirte un cambio o descartarlo.

## Lo que el CLI no deja hacer

- **Auditar dos veces el mismo plan.** Repetir la auditoría hasta que apruebe no es
  auditar. Si el plan no cambió, la ronda que vale es la que ya está registrada.
- **Aprobar un plan sin auditar.** Si cambias `plan.json` después de la auditoría, el
  plan vuelve a estar sin auditar y `/plan-ok` lo rechaza. Si el auditor no se puede
  correr, díselo al humano: solo él decide aprobar sin auditoría, escribiendo
  `/plan-ok sin-auditar <motivo>`. **No agregues `--sin-auditar` por tu cuenta.**
- **Aprobar un plan con un anclaje `verificado` que no existe.** `validate` ya lo
  rechaza: corrige la referencia o márcalo `por_confirmar`.
