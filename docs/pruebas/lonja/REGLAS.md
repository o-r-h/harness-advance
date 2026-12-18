# Lonja — reglas del juego

Juego de cartas por turnos para una persona contra la máquina, por consola, en
Python 3.12 con solo la biblioteca estándar. Dos comerciantes pujan en la lonja del
puerto: en cada ronda cada uno juega una carta, la más fuerte se lleva las dos y al
final gana quien haya reunido más valor.

Este documento es la única fuente de las reglas. Dice **qué** hace el juego, no cómo
programarlo. Lo que no esté aquí no es una regla: ante una duda se pregunta, no se
inventa.

## 1. Las cartas

1.1. El mazo tiene 25 cartas: 5 gremios con una carta de cada fuerza, de 1 a 5.

| Gremio | Letra | Oficio |
|---|---|---|
| Pescadores | P | Cardumen |
| Salineros | S | Conserva |
| Cordeleros | C | Amarre |
| Fareros | F | Aviso |
| Tasadores | T | Tasación |

1.2. Una carta se nombra con la letra de su gremio y su fuerza: `P3`, `T5`.

1.3. La **fuerza base** de una carta es la que lleva impresa y no cambia nunca. La
**fuerza efectiva** es la que vale en una ronda concreta, después de los oficios, y
deja de existir cuando la ronda termina.

1.4. El **orden canónico** es P, S, C, F, T y, dentro de cada gremio, de 1 a 5:
`P1 P2 P3 P4 P5 S1 … T5`.

## 2. Preparación

2.1. Toda partida tiene una **semilla** entera. Todo el azar del juego sale de ella:
dos partidas con la misma semilla y las mismas jugadas son idénticas.

2.2. El mazo se arma en orden canónico y se baraja con
`random.Random(semilla).shuffle(mazo)`. La primera carta de la lista es la de arriba.

2.3. El jugador recibe las 4 cartas de arriba y la máquina las 4 siguientes. Las 17
restantes forman el mazo de robo, en el orden en que quedaron.

2.4. Cada bando tiene una **mano** (máximo 4 cartas) y una **pila de ganadas**, vacía
al empezar. Hay además un **descarte** común.

## 3. La ronda

Las rondas se numeran desde 1. Cada ronda sigue estos pasos, en este orden.

3.1. **Elección.** El jugador elige una carta de su mano. La máquina juega la carta de
menor fuerza base de la suya; si hay varias, la primera en orden canónico.

3.2. **Revelación.** Las dos cartas se muestran a la vez. La fuerza efectiva de cada
una empieza siendo su fuerza base.

3.3. **Oficios.** Se aplican los oficios de las dos cartas en el orden de la regla 4.

3.4. **Comparación.** Gana la ronda la carta de mayor fuerza efectiva. Si son iguales,
la ronda es un **empate**.

3.5. **Reparto.** Si hay ganador, las dos cartas van a su pila de ganadas, salvo lo
que diga Conserva (regla 4.5). En un empate las dos cartas van al descarte.

3.6. **Robo.** Primero el jugador y después la máquina: cada uno roba la carta de
arriba del mazo si el mazo tiene cartas y su mano tiene menos de 4.

## 4. Los oficios

Cada carta aplica el oficio de su gremio cuando se juega. Los oficios se resuelven
siempre en este orden, sea cual sea el bando que jugó cada carta. Si las dos cartas
tienen el mismo oficio, se aplican los dos a la vez.

4.1. **Aviso (Fareros).** La carta queda **protegida** durante la ronda: ningún oficio
de la carta rival cambia su fuerza efectiva.

4.2. **Cardumen (Pescadores).** La carta suma 1 a su fuerza efectiva por cada carta de
Pescadores que haya en la pila de ganadas de su bando, con un máximo de 3.

4.3. **Amarre (Cordeleros).** La carta rival pierde 2 de fuerza efectiva, sin bajar
de 0. No hace nada si la rival está protegida.

4.4. **Tasación (Tasadores).** Si la fuerza efectiva de la carta rival es mayor que 3,
pasa a ser 3. No hace nada si la rival está protegida.

4.5. **Conserva (Salineros).** Se aplica en el reparto (3.5), no antes de comparar. Si
una carta de Salineros pierde la ronda, vuelve a la mano de su bando en lugar de ir a
la pila del ganador, que se queda solo con su propia carta. Cada carta se conserva
**una sola vez por partida**: la segunda vez que pierde, va a la pila del ganador. En
un empate no se aplica.

## 5. Fin de la partida y puntuación

5.1. La partida termina cuando, al empezar una ronda, alguno de los dos no tiene
cartas en la mano. Las cartas que le queden al otro no cuentan.

5.2. Los **puntos** de cada bando son la suma de las fuerzas base de las cartas de su
pila de ganadas.

5.3. Gana quien tenga más puntos. Si hay igualdad, gana quien haya ganado más rondas.
Si también hay igualdad, la partida queda en **tablas**.

## 6. El programa

6.1. Se ejecuta con `python -m lonja`. Tiene dos modos.

6.2. **Modo interactivo:** `python -m lonja [--semilla N]`. En cada ronda muestra la
mano del jugador, le pide una carta y muestra el resultado. Sin `--semilla`, elige
una y la muestra al empezar, para poder repetir la partida.

6.3. **Modo guion:** `python -m lonja --semilla N --jugadas P3,S1,C2`. Juega sin
preguntar: el jugador juega esas cartas, una por ronda, en ese orden. La salida es
exactamente la de la regla 6.4, por la salida estándar, y nada más.

6.4. **Salida del modo guion.** Dos líneas con las manos iniciales, una línea por
ronda y una línea final. Este ejemplo es un extracto para mostrar el formato, no una
partida completa:

```
Mano J: C4 F5 S1 T3
Mano M: T4 F2 S3 T5
R1 J:F5(5) M:F2(2) gana J | J 7 - M 0
R2 J:S5(5) M:S2(2) gana J | J 12 - M 0 | S2 vuelve a la mano de M
R4 J:T3(3) M:S3(3) empate | J 18 - M 0
Final: J 30 - M 30, gana M
```

- `J` es el jugador y `M` la máquina. Las manos se listan en el orden en que se
  recibieron las cartas.
- En cada ronda: la carta de cada bando con su fuerza efectiva entre paréntesis; el
  resultado (`gana J`, `gana M` o `empate`); y los puntos de cada bando después de la
  ronda.
- Si una carta se conserva, la línea termina con ` | <carta> vuelve a la mano de <J|M>`.
- La línea final dice los puntos y el resultado: `gana J`, `gana M` o `tablas`.

6.5. **Errores del modo guion.** Si una jugada nombra una carta que el jugador no
tiene en la mano, el programa no juega esa ronda: escribe por la salida de error
`jugada inválida en la ronda <n>: <carta> no está en la mano` y termina con código 2.
Si las jugadas se acaban antes que la partida, escribe las rondas jugadas, después la
línea `Partida sin terminar: faltan jugadas`, y termina con código 0, sin línea final.
Las jugadas que sobren cuando la partida ya terminó se ignoran.
