"""La documentación sigue al código: enlaces, comandos, subcomandos, anfitriones y reparto sin duplicar."""
import os
import re
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
README = RAIZ / "README.md"
README_EN = RAIZ / "README-english.md"
TECNICO = RAIZ / "docs" / "tecnico.md"
PAYLOADS = RAIZ / "docs" / "hook-payloads.md"
sys.path.insert(0, str(RAIZ / "harness" / "hooks"))
from lib import anfitrion  # noqa: E402


def _leer(ruta: Path) -> str:
    return ruta.read_text(encoding="utf-8")


def _encabezados(ruta: Path) -> set[str]:
    return {m.group(1).strip() for m in re.finditer(r"^## (.+)$", _leer(ruta), re.MULTILINE)}


def _seccion(ruta: Path, parte: str) -> str:
    """El texto de la sección `## ` cuyo título contiene `parte`, hasta la siguiente."""
    texto = _leer(ruta)
    inicio = re.search(rf"^## .*{re.escape(parte)}.*$", texto, re.MULTILINE | re.IGNORECASE)
    if not inicio:
        raise AssertionError(f"{ruta.name} no tiene ninguna sección '## ' sobre «{parte}»")
    fin = re.search(r"^## ", texto[inicio.end():], re.MULTILINE)
    return texto[inicio.end():inicio.end() + fin.start()] if fin else texto[inicio.end():]


def dice(texto: str, dato: str, donde: str) -> None:
    """Como `assertIn`, sin volcar el documento entero si falta: solo dice qué falta."""
    if dato not in texto:
        raise AssertionError(f"{donde} no dice «{dato}»")


class TestDocumentacion(unittest.TestCase):
    def test_readme_enlaza_al_tecnico(self):
        self.assertIn("docs/tecnico.md", _leer(README))

    def test_readme_documenta_cada_comando(self):
        texto = _leer(README)
        comandos = sorted((RAIZ / "harness" / "commands").glob("*.md"))
        self.assertTrue(comandos)
        for comando in comandos:
            with self.subTest(comando=comando.stem):
                self.assertIn(f"`/{comando.stem}", texto)

    def test_tecnico_documenta_cada_subcomando(self):
        self.assertTrue(TECNICO.is_file(), "falta docs/tecnico.md")
        texto = _leer(TECNICO)
        fuente = _leer(RAIZ / "harness" / "hooks" / "cli.py")
        subcomandos = re.findall(r'add_parser\("([^"]+)"', fuente)
        self.assertTrue(subcomandos)
        for nombre in subcomandos:
            with self.subTest(subcomando=nombre):
                self.assertIn(nombre, texto)

    def test_sin_secciones_duplicadas(self):
        self.assertTrue(TECNICO.is_file(), "falta docs/tecnico.md")
        repetidos = _encabezados(README) & _encabezados(TECNICO)
        self.assertEqual(repetidos, set())


class TestAnfitriones(unittest.TestCase):
    """El harness corre en Claude Code y en ZCode. Lo que cambia entre ellos vive en
    lib/anfitrion.py, y la documentación de uso no puede quedarse en uno solo."""

    READMES = (README, README_EN)
    # Lo que quien instala tiene que poder encontrar, en los dos idiomas.
    PARA_QUIEN_INSTALA = (
        "deploy.py -Anfitrion zcode",
        # De dónde carga los agentes del proyecto cada anfitrión.
        *anfitrion.AGENTES_DEL_PROYECTO.values(),
        # Dónde lee los hooks cada anfitrión: settings.json y config.json.
        *(anfitrion.ARCHIVO_DE_HOOKS[a].rsplit("/", 1)[-1] for a in anfitrion.ANFITRIONES),
    )

    def test_hook_payloads_trae_la_captura_de_cada_anfitrion(self):
        texto = _leer(PAYLOADS)
        for nombre in anfitrion.NOMBRE.values():
            with self.subTest(anfitrion=nombre):
                self.assertRegex(texto, rf"(?m)^## .*{re.escape(nombre)}")

    def test_hook_payloads_dice_como_le_habla_cada_anfitrion_al_modelo(self):
        # De esto depende check_rules.py: en ZCode, exit 2 no le hace llegar el motivo.
        texto = _leer(PAYLOADS)
        for campo in ("additionalContext", "background_tasks", "stop_hook_active"):
            with self.subTest(campo=campo):
                dice(texto, campo, PAYLOADS.name)

    def test_los_dos_readmes_dicen_como_se_instala_en_cada_anfitrion(self):
        for readme in self.READMES:
            texto = _leer(readme)
            for dato in self.PARA_QUIEN_INSTALA:
                with self.subTest(readme=readme.name, dato=dato):
                    dice(texto, dato, readme.name)

    def test_el_cli_de_zcode_en_los_readmes_es_el_que_instala_el_despliegue(self):
        # El que escriben los comandos y las skills al desplegar para ZCode (macOS y Linux).
        for readme in self.READMES:
            with self.subTest(readme=readme.name):
                dice(_leer(readme), anfitrion.invocacion_del_cli(anfitrion.ZCODE, "python3"),
                     readme.name)

    def test_el_tecnico_tiene_una_seccion_de_anfitriones(self):
        seccion = _seccion(TECNICO, "anfitrion")
        for dato in ("lib/anfitrion.py", anfitrion.VARIABLE, *anfitrion.ARCHIVO_DE_HOOKS.values(),
                     "hooks.enabled", "deploy.py", *anfitrion.AGENTES_DEL_PROYECTO.values()):
            with self.subTest(dato=dato):
                dice(seccion, dato, "la sección de anfitriones de tecnico.md")

    def test_la_estructura_del_repositorio_sigue_al_repo(self):
        seccion = _seccion(TECNICO, "Estructura del repositorio")
        for nombre in sorted(os.listdir(RAIZ)):
            # Lo oculto y lo generado no son estructura; las imágenes son ilustración.
            if (nombre.startswith(".") or nombre in ("__pycache__", "probe-out")
                    or nombre.endswith(".png")):
                continue
            with self.subTest(falta=nombre):
                dice(seccion, nombre, "la estructura del repositorio de tecnico.md")
        for nombre in re.findall(r"^[├└]── (\S+)", seccion, re.MULTILINE):
            with self.subTest(sobra=nombre):
                self.assertTrue((RAIZ / nombre.rstrip("/")).exists(),
                                f"la estructura nombra {nombre} y no existe")


if __name__ == "__main__":
    unittest.main()
