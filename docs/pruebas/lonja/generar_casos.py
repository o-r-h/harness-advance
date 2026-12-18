"""Genera lo que el perfil `lonja` lleva empaquetado: las partidas de aceptación, desde
la referencia, y el check de las normas de la casa, desde `normas_casa.py`.

Para cada etapa (un ticket) arma una batería: partidas generales, una partida por cada
punto de las reglas que es fácil leer mal, y los errores del modo guion. La etapa N
incluye también los puntos de las etapas anteriores, jugados con las reglas de la N.

    python generar_casos.py            escribe aceptacion.casos y normas_casa.dat en
                                       profiles/lonja/checks/
    python generar_casos.py --listar   dice qué caso cubre cada punto, sin escribir

Los dos archivos van comprimidos para que ni el planner ni el ejecutor lean las
respuestas o las normas al abrir los checks; no es un secreto, solo deja de estar a
la vista. El planner lee los checks del perfil para anclar el plan: con las normas
legibles, las escribiría en el plan y la prueba no mediría si la biblioteca las enseñó.
"""
from __future__ import annotations

import base64
import json
import random
import sys
import zlib
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import referencia  # noqa: E402

CHECKS = AQUI.parents[2] / "profiles" / "lonja" / "checks"
DESTINO = CHECKS / "aceptacion.casos"
NORMAS_FUENTE = AQUI / "normas_casa.py"
NORMAS_DESTINO = CHECKS / "normas_casa.dat"
ETAPAS = range(1, 7)
# Los puntos fáciles de leer mal, por la etapa en que empiezan a poder ocurrir.
PUNTOS = {
    1: ["empate", "mazo_impar", "desempate_por_rondas", "tablas"],
    2: ["amarre", "amarre_a_cero", "amarre_doble"],
    3: ["aviso_frena_amarre"],
    4: ["cardumen", "cardumen_tope", "cardumen_antes_de_amarre"],
    5: ["tasacion", "tasacion_tras_cardumen", "tasacion_doble", "aviso_frena_tasacion"],
    6: ["conserva", "conserva_segunda_vez", "conserva_mano_llena", "conserva_no_en_empate"],
}
SEMILLAS_GENERALES = (1, 2, 3)
SEMILLAS_DE_BUSQUEDA = range(1, 3000)


def _estrategias() -> list[tuple[str, object]]:
    fijas = [("mayor", lambda mano: max(mano, key=referencia.base)),
             ("menor", lambda mano: min(mano, key=referencia.base)),
             ("primera", lambda mano: mano[0])]

    def al_azar(n: int):
        def crear():
            rng = random.Random(1000 + n)
            return lambda mano: rng.choice(mano)
        return crear
    return fijas + [(f"azar{n}", al_azar(n)) for n in range(5)]


def _estrategia(nombre: str):
    """Una estrategia recién creada: las de azar llevan estado y no se reutilizan."""
    for propio, valor in _estrategias():
        if propio == nombre:
            return valor() if nombre.startswith("azar") else valor
    raise KeyError(nombre)


def _caso(nombre: str, semilla: int, jugadas: list[str], etapa: int) -> dict:
    r = referencia.partida(semilla, jugadas=list(jugadas), etapa=etapa)
    return {"nombre": nombre, "semilla": semilla, "jugadas": ",".join(jugadas),
            "codigo": r["codigo"], "error": r["error"],
            # Con una jugada inválida las reglas no dicen qué va por la salida estándar.
            "salida": None if r["codigo"] else r["lineas"]}


def casos_de(etapa: int) -> list[dict]:
    casos = []
    for semilla in SEMILLAS_GENERALES:
        for nombre in ("mayor", "menor", "primera"):
            jugada = referencia.partida(semilla, estrategia=_estrategia(nombre), etapa=etapa)
            casos.append(_caso(f"general_{nombre}_{semilla}", semilla, jugada["jugadas"], etapa))

    pendientes = [p for e in ETAPAS if e <= etapa for p in PUNTOS[e]]
    for semilla in SEMILLAS_DE_BUSQUEDA:
        if not pendientes:
            break
        for nombre, _ in _estrategias():
            jugada = referencia.partida(semilla, estrategia=_estrategia(nombre), etapa=etapa)
            cubre = [p for p in pendientes if p in jugada["eventos"]]
            if cubre:
                casos.append(_caso("+".join(cubre), semilla, jugada["jugadas"], etapa))
                pendientes = [p for p in pendientes if p not in cubre]
    if pendientes:
        raise SystemExit(f"etapa {etapa}: sin partida que cubra {', '.join(pendientes)}")

    completa = referencia.partida(4, estrategia=_estrategia("mayor"), etapa=etapa)["jugadas"]
    mano = referencia.partida(4, jugadas=[], etapa=etapa)["lineas"][0].split()[2:]
    ajena = next(c for c in referencia.mazo_canonico() if c not in mano)
    invalidas = [_caso("jugada_invalida_al_empezar", 4, [ajena], etapa),
                 _caso("jugada_invalida_a_media_partida", 4, completa[:2] + [ajena], etapa)]
    if any(caso["codigo"] != 2 for caso in invalidas):
        raise SystemExit(f"etapa {etapa}: una jugada que debía ser inválida no lo fue")
    return casos + invalidas + [_caso("faltan_jugadas", 4, completa[:3], etapa),
                                _caso("jugadas_de_sobra", 4, completa + ["P1", "P1"], etapa)]


def generar() -> dict[str, list[dict]]:
    return {str(etapa): casos_de(etapa) for etapa in ETAPAS}


def empaquetar(casos: dict) -> bytes:
    texto = json.dumps(casos, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return base64.b64encode(zlib.compress(texto.encode("utf-8"), 9))


def desempaquetar(datos: bytes) -> dict:
    return json.loads(zlib.decompress(base64.b64decode(datos)).decode("utf-8"))


def empaquetar_texto(texto: str) -> bytes:
    return base64.b64encode(zlib.compress(texto.encode("utf-8"), 9))


def desempaquetar_texto(datos: bytes) -> str:
    return zlib.decompress(base64.b64decode(datos)).decode("utf-8")


def main(argv: list[str]) -> int:
    casos = generar()
    if "--listar" in argv:
        for etapa, lista in casos.items():
            print(f"etapa {etapa}: {len(lista)} casos")
            for caso in lista:
                if not caso["nombre"].startswith("general_"):
                    print(f"  {caso['nombre']}  (semilla {caso['semilla']})")
        return 0
    DESTINO.parent.mkdir(parents=True, exist_ok=True)
    DESTINO.write_bytes(empaquetar(casos))
    print(f"{sum(len(c) for c in casos.values())} casos -> {DESTINO}")
    NORMAS_DESTINO.write_bytes(empaquetar_texto(NORMAS_FUENTE.read_text(encoding="utf-8")))
    print(f"normas de la casa -> {NORMAS_DESTINO}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
