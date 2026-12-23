"""Las llamadas al modelo de una sesión, leídas de los registros de Claude Code.

Es el único módulo que conoce ese formato. No está documentado: lo que no se reconozca
se salta, y lo que falte queda en None, nunca en cero. Solo se leen cifras, no texto.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path

PRINCIPAL = "orquestador"
RE_SESION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*\Z")
CAMPOS = (("entrada", "input_tokens"), ("cache_escrita", "cache_creation_input_tokens"),
          ("cache_leida", "cache_read_input_tokens"), ("salida", "output_tokens"))


class SinDatos(Exception):
    """No hay de dónde leer; el texto es el motivo."""


def _carpeta() -> Path:
    propia = os.environ.get("CLAUDE_CONFIG_DIR", "").strip()
    return Path(propia) if propia else Path.home() / ".claude"


def _papel(archivo: Path) -> str:
    try:
        meta = json.loads(archivo.with_suffix(".meta.json").read_text(encoding="utf-8"))
        return str(meta["agentType"])
    except (OSError, ValueError, KeyError, TypeError):
        return "subagente"


def entero(valor) -> int | None:
    return valor if type(valor) is int and valor >= 0 else None


def hora_valida(valor) -> bool:
    """Una fecha ISO con zona: sin zona no se puede comparar con las marcas."""
    try:
        return datetime.fromisoformat(valor).tzinfo is not None
    except (TypeError, ValueError):
        return False


def _texto(valor) -> str | None:
    return valor if isinstance(valor, str) else None


def _leer(archivo: Path, papel: str, llamadas: dict) -> None:
    with archivo.open(encoding="utf-8", errors="replace") as lineas:
        for linea in lineas:
            try:
                dato = json.loads(linea)
                if dato.get("type") != "assistant":
                    continue
                mensaje = dato["message"]
                usage = mensaje["usage"]
                if mensaje.get("model") == "<synthetic>" or not hora_valida(dato["timestamp"]):
                    continue
                llamada = {"id": str(mensaje["id"]), "hora": dato["timestamp"],
                           "papel": papel, "modelo": _texto(mensaje.get("model")),
                           "esfuerzo": _texto(dato.get("effort"))}
                llamada.update({nombre: entero(usage.get(clave)) for nombre, clave in CAMPOS})
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            # Una respuesta ocupa varias líneas con las cifras repetidas: vale la última.
            llamadas[llamada["id"]] = llamada


def llamadas(sesion: str, carpeta: Path | None = None) -> list[dict]:
    if not isinstance(sesion, str) or not RE_SESION.match(sesion):
        raise SinDatos(f"id de sesión no válido: {sesion!r}")
    proyectos = (carpeta or _carpeta()) / "projects"
    principales = sorted(proyectos.glob(f"*/{sesion}.jsonl"))
    subagentes = sorted(proyectos.glob(f"*/{sesion}/subagents/*.jsonl"))
    if not principales and not subagentes:
        raise SinDatos(f"no está el registro de la sesión {sesion}")
    encontradas: dict[str, dict] = {}
    for archivo in principales:
        _leer(archivo, PRINCIPAL, encontradas)
    for archivo in subagentes:
        _leer(archivo, _papel(archivo), encontradas)
    return list(encontradas.values())
