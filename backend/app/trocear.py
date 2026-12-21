"""Corte de guías clínicas en trozos cortos por sección (lo usa scripts/ingest_guias.py).

Los trozos de 500 palabras mezclaban varios temas y la búsqueda devolvía siempre las mismas páginas generales.
"""
import re

MAX_PALABRAS, MIN_PALABRAS = 170, 40
_VINETA = re.compile(r"^\s*([•\-–—√*»▪●\uf0b7]|\d{1,2}[.)]|[a-z]\))\s*")
_FIN_FRASE = re.compile(r"(?<=[.;:!?])\s+(?=[A-ZÁÉÍÓÚÑ¿•√\-–—\d])")


def _es_titulo(linea: str) -> bool:
    s = linea.strip()
    return (3 <= len(s) <= 90 and len(s.split()) <= 11 and s[0].isupper() and s[-1] not in ".,;:"
            and not _VINETA.match(s) and not re.search(r"\d{3,}|\.{4,}", s))


def _limpiar(texto: str) -> str:
    """Une las palabras partidas con guion al final de la línea."""
    return re.sub(r"(\w)-\s*\n\s*([a-záéíóúñ])", r"\1\2", texto.replace("\u00ad", ""))


def trocear(texto: str) -> list[tuple[str, str]]:
    """[(sección, trozo)] de una página. Cada trozo tiene como mucho MAX_PALABRAS y no mezcla secciones largas."""
    trozos: list[tuple[str, str]] = []
    seccion, frases, parrafo = "", [], ""

    def largo() -> int:
        return sum(len(f.split()) for f in frases)

    def cerrar(solapar: bool = False) -> None:
        nonlocal frases
        if frases:
            trozos.append((seccion, " ".join(frases)))
        ultima = frases[-1:] if solapar else []
        frases = ultima if ultima and len(ultima[0].split()) <= MIN_PALABRAS else []

    def volcar() -> None:
        nonlocal parrafo
        for frase in _FIN_FRASE.split(parrafo.strip()):
            palabras = frase.split()
            while palabras:
                parte, palabras = palabras[:MAX_PALABRAS], palabras[MAX_PALABRAS:]
                if frases and largo() + len(parte) > MAX_PALABRAS:
                    cerrar(solapar=largo() + len(parte) <= 2 * MAX_PALABRAS and len(parte) + MIN_PALABRAS <= MAX_PALABRAS)
                frases.append(" ".join(parte))
        parrafo = ""

    for linea in _limpiar(texto).split("\n"):
        if not linea.strip():
            continue
        if _es_titulo(linea) and (not parrafo.strip() or parrafo.strip()[-1] in ".:;"):
            volcar()
            if largo() >= MIN_PALABRAS:
                cerrar()
            if frases:
                frases.append(linea.strip() + ".")
            else:
                seccion = linea.strip()
        else:
            parrafo += " " + linea.strip()
    volcar()
    cerrar()
    return trozos
