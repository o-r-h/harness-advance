# Ticket 1 — El juego base de Lonja

## Qué se pide

Implementar Lonja según `REGLAS.md`, **sin oficios**.

- Las reglas 1, 2, 3, 5 y 6, completas.
- La regla 4 no se implementa en este ticket. Toda carta vale su fuerza base, ninguna
  hace nada especial y la carta que pierde una ronda va siempre a la pila del ganador.
  Los oficios llegan después, uno por ticket.
- Los dos modos del programa: guion (reglas 6.3 a 6.5) e interactivo (regla 6.2).

## Hecho cuando

- `python -m lonja --semilla N --jugadas ...` escribe la partida con el formato exacto
  de la regla 6.4.
- La misma semilla con las mismas jugadas da siempre la misma salida.
- Los errores del modo guion se comportan como dice la regla 6.5.
- Hay pruebas con `unittest` del reparto, la ronda, el robo, el fin de la partida y la
  puntuación, con sus desempates.

## Para planificar

El check de aceptación juega partidas completas en cuanto existe `lonja/__main__.py`.
Si el ticket se parte en fases, el punto de entrada va en la última.
