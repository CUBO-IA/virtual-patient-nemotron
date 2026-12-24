"""Prepara en data/guias/ las guías clínicas de los casos. Fuentes: data/guias/README.md.

Baja las de la OPS (≈80 MB). Los sitios de la BVS y del MINSAL no permiten descargas automáticas: esas dos se guardan una vez
con el navegador, y de la de Medicina Interna se extrae aquí el capítulo de cada caso. No toca las guías que ya estén en la
carpeta. Faltan gastroenteritis de adultos y trauma: no hay guía localizada.

Uso: .venv\\Scripts\\python.exe scripts\\descargar_guias.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from _descarga import bajar, sha256  # noqa: E402
from app import config  # noqa: E402

FUENTE_DIR = config.DATA_DIR / "guias_fuente"
_IRIS = "https://iris.paho.org/server/api/core/bitstreams/{}/content"
GUIAS = {  # guia_ref: (URL, SHA-256)
    "dengue": (_IRIS.format("c28f3114-9f02-4930-aa20-d32e192a8d7f"), "37f71c2c9355563be17b3bd9ce5d7d1142cbe5eaf7c17b98d1f963660338d01f"),
    "depresion": (_IRIS.format("2f2a12bd-7378-4d17-a31c-7d74807bbf2c"), "ad36bb3b686b9d20ece5f9f65150d1e59837e1a39a3a2288594a9f901b9c2146"),
}
ERC = "https://docs.bvsalud.org/biblioref/2021/02/1147722/guia-erc-el-salvador-version-larga-27-01-21.pdf"
LIBRO = "https://asp.salud.gob.sv/regulacion/pdf/guia/guia_clinica_medicina_interna_v1.pdf"
LIBRO_PDF = FUENTE_DIR / "medicina_interna.pdf"
LIBRO_SHA = "86d566dd1f6c5f12fdc4845878b2ab2cdf0fb51585a6c67879b905631a8a503a"  # con otra edición, las páginas no coinciden
CAPITULOS = {"hipertension": (12, 24), "neumonia": (134, 140), "dm2": (181, 188)}  # páginas del PDF, ambas incluidas


def _capitulos(faltan: list[str]) -> bool:
    """Extrae del libro de Medicina Interna del MINSAL el capítulo de cada caso."""
    import pypdf

    if not LIBRO_PDF.is_file() or sha256(LIBRO_PDF) != LIBRO_SHA:
        _a_mano(LIBRO, LIBRO_PDF, faltan)
        return False
    paginas = pypdf.PdfReader(str(LIBRO_PDF)).pages
    for ref in faltan:
        inicio, fin = CAPITULOS[ref]
        salida = pypdf.PdfWriter()
        for n in range(inicio - 1, fin):
            salida.add_page(paginas[n])
        parcial = config.GUIAS_DIR / f"{ref}.pdf.parcial"
        salida.write(str(parcial))
        parcial.replace(config.GUIAS_DIR / f"{ref}.pdf")
    return True


def _a_mano(url: str, destino: Path, casos: list[str]) -> None:
    print(f"Falta la guía de {', '.join(casos)}. Ábrela en el navegador y guárdala como {destino.relative_to(ROOT)}:\n  {url}")


def _falta(ref: str) -> bool:
    return not any((config.GUIAS_DIR / f"{ref}{ext}").is_file() for ext in (".pdf", ".md", ".txt"))


def main() -> int:
    for carpeta in (config.GUIAS_DIR, FUENTE_DIR):
        carpeta.mkdir(parents=True, exist_ok=True)
    bien = all([bajar(url, config.GUIAS_DIR / f"{ref}.pdf", sha) for ref, (url, sha) in GUIAS.items() if _falta(ref)])
    if _falta("erc"):
        _a_mano(ERC, config.GUIAS_DIR / "erc.pdf", ["erc"])
        bien = False
    if capitulos := [ref for ref in CAPITULOS if _falta(ref)]:
        bien = _capitulos(capitulos) and bien
    return 0 if bien else 1


if __name__ == "__main__":
    sys.exit(main())
