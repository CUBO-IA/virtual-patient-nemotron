"""Indexa en Chroma las guías clínicas de data/guias/ (ver data/guias/README.md).

El nombre del archivo es el `guia_ref` del caso. Un caso puede tener varias guías: `hipertension.pdf`,
`hipertension__hearts.pdf`. Volver a ejecutarlo reemplaza los trozos de cada archivo.
"""
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import config, crag, rag  # noqa: E402
from app.trocear import trocear  # noqa: E402

EXTENSIONES = (".md", ".txt", ".pdf")
LOTE = 100


def archivos_de_guias() -> list[Path]:
    return sorted(f for f in config.GUIAS_DIR.glob("*") if f.suffix.lower() in EXTENSIONES and f.name.lower() != "readme.md")


def leer_paginas(archivo: Path) -> list[tuple[str, int]]:
    if archivo.suffix.lower() != ".pdf":
        return [(archivo.read_text(encoding="utf-8", errors="replace"), 1)]
    import pypdf

    paginas = [(p.extract_text() or "", n) for n, p in enumerate(pypdf.PdfReader(str(archivo)).pages, 1)]
    return [(t, n) for t, n in paginas if t.strip()]


def preparar(archivo: Path) -> list[dict]:
    """Trozos del archivo listos para indexar, sin bibliografía."""
    trozos = []
    for texto, pagina in leer_paginas(archivo):
        for i, (seccion, trozo) in enumerate(trocear(texto)):
            if crag.es_bibliografia(trozo):
                continue
            trozos.append({
                "id": f"{archivo.stem}_{pagina}_{i}",
                "texto": trozo,
                "meta": {"fuente": archivo.name, "enfermedad": archivo.stem.split("__")[0], "pagina": pagina, "seccion": seccion},
            })
    return trozos


async def _vectores(trozos: list[dict]) -> list[list[float]]:
    vectores = []
    for t in trozos:
        vec = await rag.embed_query(f"{t['meta']['seccion']}. {t['texto']}" if t["meta"]["seccion"] else t["texto"])
        if vec is None:
            raise RuntimeError("No se pudieron generar los embeddings. Revisa EMBED_PROVIDER y que Ollama tenga bge-m3.")
        vectores.append(vec)
    return vectores


def main() -> int:
    archivos = archivos_de_guias()
    if not archivos:
        print("No hay guías (.md, .txt, .pdf) en data/guias/. Nómbralas según su «guia_ref» (p. ej. dengue.pdf).")
        return 0
    try:
        coleccion = rag.cliente_chroma().get_or_create_collection(name=rag.COLECCION)
    except Exception as e:
        print(f"No se pudo conectar con Chroma en {config.CHROMA_URL}: {e}\nEjecuta antes: docker compose up -d chroma")
        return 1
    total = 0
    for archivo in archivos:
        trozos = preparar(archivo)
        if not trozos:
            print(f"{archivo.name}: sin texto que se pueda leer (¿es un escaneo?).")
            continue
        print(f"{archivo.name}: {len(trozos)} trozos, generando embeddings…")
        try:
            vectores = asyncio.run(_vectores(trozos))
        except RuntimeError as e:
            print(e)
            return 1
        coleccion.delete(where={"fuente": archivo.name})
        for i in range(0, len(trozos), LOTE):
            lote = trozos[i: i + LOTE]
            coleccion.add(ids=[t["id"] for t in lote], embeddings=vectores[i: i + LOTE],
                          documents=[t["texto"] for t in lote], metadatas=[t["meta"] for t in lote])
        total += len(trozos)
    print(f"Listo: {total} trozos en la colección «{rag.COLECCION}». Reinicia el backend si estaba abierto.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
