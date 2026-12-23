# Registro de consumo — diseño

Fecha: 23-12-2026. Estado: **aprobado** (23-12-2026).

## Para qué

Saber cuánto gastó cada ticket y cada fase en tiempo, tokens, modelo y esfuerzo, y
ponerlo junto a los resultados (intentos, rechazos, fallos que se escaparon) para juzgar
si el harness rinde y qué parte del ciclo cuesta más de lo que atrapa.

Hoy el harness no mide nada de esto: solo guarda el modelo del escéptico y fechas sin
hora.

## Objetivos

1. Consumo por ticket, por tramo (plan, fase, reflexión) y, dentro de cada uno, por
   papel, modelo y esfuerzo.
2. Un formato propio del harness, igual sea cual sea la herramienta o el modelo.
3. El tiempo se mide sin depender de la herramienta.
4. El reporte muestra consumo y resultado juntos.
5. El gasto se ve sin pedirlo al terminar una fase y un ticket, y con un comando cuando
   se quiera.

## Lo que no es

- No pone límites ni corta un ciclo por gasto.
- No compara modelos por sí solo ni recomienda cuál usar.
- No reconstruye el consumo de tickets anteriores a este cambio (no tienen marcas).
- No es una factura: el dinero, si se muestra, es una estimación.

**Sería un fracaso aunque funcione** si: bloqueara o frenara una fase por no poder leer
el consumo; mostrara un cero donde no hubo dato; o guardara texto de las conversaciones.

## Restricciones

- Python 3.12, solo biblioteca estándar. Cada cambio entra con su prueba, escrita primero.
- El núcleo no nombra modelos ni proveedores: un modelo es el texto que dé la herramienta.
- Lo específico de una herramienta vive detrás de un lector, como hoy en `anfitrion.py`.

## Enfoques considerados

| Enfoque | A favor | En contra |
|---|---|---|
| **A. Formato propio y un lector por herramienta** | Informe estable; otra herramienta es otro lector | Cada lector depende de un formato ajeno que puede cambiar |
| B. El agente declara lo que gastó | Funciona en cualquier parte | El modelo no conoce bien sus tokens y el evaluado se mide a sí mismo |
| C. Telemetría estándar (OpenTelemetry) | Estándar, sin leer registros internos | Exige un recolector corriendo en cada equipo; soporte en ZCode sin comprobar |

**Elegido: A** (decisión del humano, 23-12-2026).

## Cómo funciona

### 1. Marcas: el CLI anota cuándo pasó cada paso

Cada subcomando que mueve el ciclo agrega una línea a
`.harness/tickets/<id>/marcas.jsonl`: hora UTC, subcomando, fase (si la hay), id de la
sesión (si la herramienta lo expone) y herramienta. No depende de ningún lector.

Con las marcas salen los **tramos**:

| Tramo | Lo abre | Lo cierra |
|---|---|---|
| plan | `open-ticket`, `aprobar-plan` de un plan cambiado | `aprobar-plan` |
| fase_N | `open-fase`, `reabrir-fase` | `record-manual --resultado ok` (o el paso que la cierre sin prueba manual) y escalar |
| reflexión fase_N | el paso que cierra o escala la fase | `record-hallazgos` |

Reglas para cuando el ciclo no va en línea recta:

- Un tramo **acumula intervalos**: pausar, reabrir o volver a aprobar suma otro, no
  reinicia. `open-ticket` sobre un ticket ya abierto reanuda el tramo que quedó a medias.
- En una sesión hay **un solo tramo abierto a la vez**: la marca más reciente, del ticket
  que sea, cierra el intervalo anterior. Así cada llamada cae en un tramo y los totales no
  cuentan doble, aunque la reflexión se registre tarde o nunca.
- Un tramo que no llega a cerrarse conserva lo guardado hasta su última marca.

Se muestran dos tiempos, sin intentar adivinar qué hacía el humano:

- **Reloj:** lo que duraron los intervalos, sin las pausas. Sale de las marcas y no depende
  de ninguna herramienta. Incluye las esperas.
- **Activo:** el que hubo actividad del modelo, sumando los huecos entre llamadas
  seguidas de hasta 5 minutos. Sale del lector; sin lector, "sin datos".

### 2. Lectores: cuántos tokens, qué modelo, qué esfuerzo

Un lector recibe las sesiones y la ventana de un tramo y devuelve llamadas normalizadas:

```
{ "id", "hora", "papel", "modelo", "esfuerzo",
  "entrada", "cache_leida", "cache_escrita", "salida" }
```

- `papel` es el tipo de subagente; la sesión principal es `orquestador`.
- Un campo que la herramienta no da queda en `null`, nunca en cero.
- Cada llamada se cuenta una sola vez por su `id`.

**Lector de Claude Code** (primera entrega): lee los registros de las sesiones que
aparecen en las marcas, con sus subagentes, en `~/.claude/projects/`. Comprobado en los
registros de la prueba con Lonja: traen tokens, modelo, esfuerzo y hora por llamada, el
tipo de cada subagente, y repiten las cifras en varias líneas de la misma respuesta.

**ZCode** (entrega posterior): su registro se borra al terminar cada hook y no se ha
capturado si trae tokens. Hasta entonces mide tiempo y el resto dice "sin datos".

### 3. Cuándo se guarda

En **cada marca** el CLI recalcula `.harness/tickets/<id>/consumo.json`, así que una fase o
un ticket abandonado no se queda sin cifras. Repetirlo no duplica. Importa guardarlo
pronto: Claude Code borra sus registros (por defecto, a los 30 días), y una llamada ya
guardada no se pierde si el registro desaparece.

Cualquier fallo al leer deja el tramo como "sin datos" con el motivo y el paso del ciclo
sigue igual.

`marcas.jsonl` y `consumo.json` son estado del CLI: la guardia los protege.

### 4. Dónde se ve

**Sin pedirlo**, al terminar:

- **Una fase:** el cierre que ya se muestra trae su tabla de consumo.
- **El ticket** (se cierra su última fase): además, el total del ticket, con el plan, cada
  fase y las reflexiones. El gasto de la última reflexión se suma después, al registrar
  sus hallazgos.

**Cuando se quiera**, con el comando nuevo `/consumo`, que da el corte hasta ese momento,
incluidas las fases a medias (marcadas como "en curso"):

| Comando | Qué muestra |
|---|---|
| `/consumo` | Todo el proyecto: una línea por ticket y el total por papel y por modelo |
| `/consumo ISR-6` | Ese ticket, tramo por tramo |
| `/consumo desde=01-12-2026 hasta=31-12-2026` | Lo gastado en ese periodo |

Solo lee y muestra; no cambia el estado del ciclo.


El cierre y `/consumo` usan la misma tabla (cifras de ejemplo):

```
ISR-6 / fase_1 · 2 intentos · 1 rechazo del escéptico
  reloj 38 min · activo 29 min
  papel         modelo     esfuerzo  llamadas  entrada  caché escrita  caché leída  salida
  orquestador   opus-5-5   alto            24      1 k          210 k        2,4 M     9 k
  agent-lonja   opus-5-5   alto            31      0 k          180 k        1,1 M    32 k
  skeptic       opus-5-5   alto             9      0 k           90 k        0,6 M    12 k
```

`report` gana además una sección **Consumo** con los totales del proyecto por papel y por modelo.

### 5. Dinero (opcional)

Si existe `.claude/precios.json`, que escribe el humano —por cada modelo, cuatro precios
por millón de tokens: entrada, caché escrita, caché leída y salida— el informe agrega una columna de costo estimado. Sin el archivo, o para un
modelo que no está, no hay cifra. El harness no trae precios.

## Riesgos aceptados

- Lo que se converse de otra cosa en la misma sesión con un tramo abierto se le suma.
- Lo gastado antes del primer comando del CLI de un tramo queda fuera.
- Un cambio de formato en Claude Code deja "sin datos" hasta actualizar el lector.

## Queda a criterio de quien lo construya

Nombres de módulos y funciones, la forma exacta de los JSON más allá de lo dicho, y el
formato visual de las tablas.
