"""Implementación de referencia de Lonja, para generar las partidas de aceptación.

No va al proyecto de prueba: el agente no debe verla. Sigue `REGLAS.md` y juega por
etapas, igual que los tickets: en la etapa N solo están activos los oficios de los
tickets 1 a N.

    python referencia.py --semilla 7 --jugadas F5,S5,C4 [--etapa 6]
"""
from __future__ import annotations

import argparse
import random
import sys

GREMIOS = "PSCFT"
MANO = 4
BONO_MAX, AMARRE, TOPE = 3, 2, 3
ETAPA = 6
# Etapa en la que entra el oficio de cada gremio: el ticket que lo implementa.
ENTRA = {"C": 2, "F": 3, "P": 4, "T": 5, "S": 6}


def base(carta: str) -> int:
    return int(carta[1])


def gremio(carta: str) -> str:
    return carta[0]


def mazo_canonico() -> list[str]:
    return [f"{g}{n}" for g in GREMIOS for n in range(1, 6)]


def elige_maquina(mano: list[str]) -> str:
    return min(mano, key=lambda c: (base(c), GREMIOS.index(gremio(c))))


def efectivas(carta: dict, pila: dict, etapa: int, eventos: set) -> dict:
    """Fuerza efectiva de la carta de cada bando, con los oficios en el orden de la regla 4."""
    rival = {"J": "M", "M": "J"}
    def oficio(bando: str, letra: str) -> bool:
        return gremio(carta[bando]) == letra and etapa >= ENTRA[letra]

    ef = {b: base(carta[b]) for b in "JM"}
    protegida = {b: oficio(b, "F") for b in "JM"}                      # 4.1 Aviso
    for b in "JM":                                                     # 4.2 Cardumen
        if oficio(b, "P"):
            pescadores = sum(1 for c in pila[b] if gremio(c) == "P")
            ef[b] += min(BONO_MAX, pescadores)
            if pescadores:
                eventos.add("cardumen")
            if pescadores > BONO_MAX:
                eventos.add("cardumen_tope")
            if pescadores and base(carta[b]) < AMARRE and oficio(rival[b], "C"):
                eventos.add("cardumen_antes_de_amarre")
    antes = dict(ef)
    for b in "JM":                                                     # 4.3 Amarre
        if oficio(b, "C"):
            if protegida[rival[b]]:
                eventos.add("aviso_frena_amarre")
                continue
            ef[rival[b]] = max(0, antes[rival[b]] - AMARRE)
            eventos.add("amarre")
            if antes[rival[b]] < AMARRE:
                eventos.add("amarre_a_cero")
            if oficio(rival[b], "C"):
                eventos.add("amarre_doble")
    antes = dict(ef)
    for b in "JM":                                                     # 4.4 Tasación
        if oficio(b, "T"):
            if protegida[rival[b]]:
                if antes[rival[b]] > TOPE:
                    eventos.add("aviso_frena_tasacion")
                continue
            if antes[rival[b]] > TOPE:
                ef[rival[b]] = TOPE
                eventos.add("tasacion")
                if base(carta[rival[b]]) <= TOPE:
                    eventos.add("tasacion_tras_cardumen")
                if oficio(rival[b], "T"):
                    eventos.add("tasacion_doble")
    return ef


def partida(semilla: int, jugadas: list[str] | None = None, estrategia=None,
            etapa: int = ETAPA) -> dict:
    """Juega una partida. Con `jugadas`, el jugador juega esas cartas; con `estrategia`,
    la que esta elija de su mano. Devuelve la salida, el código y lo que ocurrió."""
    mazo = mazo_canonico()
    random.Random(semilla).shuffle(mazo)
    mano = {"J": mazo[:MANO], "M": mazo[MANO:2 * MANO]}
    mazo = mazo[2 * MANO:]
    pila = {"J": [], "M": []}
    ganadas = {"J": 0, "M": 0}
    conservadas: set[str] = set()
    eventos: set[str] = set()
    hechas: list[str] = []
    lineas = [f"Mano J: {' '.join(mano['J'])}", f"Mano M: {' '.join(mano['M'])}"]
    pendientes = list(jugadas) if jugadas is not None else None
    ronda = 0

    def puntos(b: str) -> int:
        return sum(base(c) for c in pila[b])

    def resultado(codigo: int = 0, error: str | None = None) -> dict:
        return {"lineas": lineas, "codigo": codigo, "error": error, "eventos": eventos,
                "jugadas": hechas, "rondas": ronda}

    while mano["J"] and mano["M"]:
        if pendientes is not None:
            if not pendientes:
                lineas.append("Partida sin terminar: faltan jugadas")
                return resultado()
            del_jugador = pendientes.pop(0)
            if del_jugador not in mano["J"]:
                return resultado(2, f"jugada inválida en la ronda {ronda + 1}: "
                                    f"{del_jugador} no está en la mano")
        else:
            del_jugador = estrategia(list(mano["J"]))
        ronda += 1
        hechas.append(del_jugador)
        carta = {"J": del_jugador, "M": elige_maquina(mano["M"])}
        for b in "JM":
            mano[b].remove(carta[b])
        ef = efectivas(carta, pila, etapa, eventos)
        extra = ""
        if ef["J"] == ef["M"]:
            quien = "empate"
            eventos.add("empate")
            if etapa >= ENTRA["S"] and "S" in (gremio(carta["J"]), gremio(carta["M"])):
                eventos.add("conserva_no_en_empate")
        else:
            gana, pierde = ("J", "M") if ef["J"] > ef["M"] else ("M", "J")
            ganadas[gana] += 1
            pila[gana].append(carta[gana])
            salinera = gremio(carta[pierde]) == "S" and etapa >= ENTRA["S"]
            if salinera and carta[pierde] not in conservadas:            # 4.5 Conserva
                conservadas.add(carta[pierde])
                mano[pierde].append(carta[pierde])
                extra = f" | {carta[pierde]} vuelve a la mano de {pierde}"
                eventos.add("conserva")
                if len(mano[pierde]) == MANO and mazo:
                    eventos.add("conserva_mano_llena")
            else:
                if salinera:
                    eventos.add("conserva_segunda_vez")
                pila[gana].append(carta[pierde])
            quien = f"gana {gana}"
        robo_el_jugador = False
        for b in "JM":                                                   # 3.6 Robo
            if len(mano[b]) < MANO:
                if mazo:
                    mano[b].append(mazo.pop(0))
                    robo_el_jugador = robo_el_jugador or b == "J"
                elif b == "M" and robo_el_jugador:
                    eventos.add("mazo_impar")
        lineas.append(f"R{ronda} J:{carta['J']}({ef['J']}) M:{carta['M']}({ef['M']}) "
                      f"{quien} | J {puntos('J')} - M {puntos('M')}{extra}")

    if puntos("J") != puntos("M"):
        final = "gana J" if puntos("J") > puntos("M") else "gana M"
    elif ganadas["J"] != ganadas["M"]:
        final = "gana J" if ganadas["J"] > ganadas["M"] else "gana M"
        eventos.add("desempate_por_rondas")
    else:
        final = "tablas"
        eventos.add("tablas")
    lineas.append(f"Final: J {puntos('J')} - M {puntos('M')}, {final}")
    return resultado()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lonja")
    parser.add_argument("--semilla", type=int, required=True)
    parser.add_argument("--jugadas", required=True)
    parser.add_argument("--etapa", type=int, default=ETAPA)
    args = parser.parse_args(argv)
    r = partida(args.semilla, jugadas=[j for j in args.jugadas.split(",") if j],
                etapa=args.etapa)
    if r["codigo"]:
        sys.stderr.write(r["error"] + "\n")
        return r["codigo"]
    sys.stdout.write("\n".join(r["lineas"]) + "\n")
    return 0


if __name__ == "__main__":
    for flujo in (sys.stdout, sys.stderr):
        flujo.reconfigure(encoding="utf-8")
    sys.exit(main())
