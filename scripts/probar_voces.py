"""Genera una hoja de escucha para comparar voces con frases salvadoreñas (sirve para decidir una voz o un proveedor).

Sintetiza cada frase con varias voces de Edge TTS (es-SV y vecinas de Centroamérica y México) y arma
`scratch/voces/index.html` con un reproductor por celda y una columna para apuntar notas. Para es-SV
también genera la versión con la «j» de la aspiración, que es el texto que de verdad lee la app.

Uso:  python scripts/probar_voces.py [--voces es-SV-LorenaNeural,es-GT-MartaNeural] [--frases mi_lista.txt]
Abre después scratch/voces/index.html en el navegador. Necesita internet (Edge TTS). `scratch/` no se sube a git.
"""
import argparse
import asyncio
import html
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import edge_tts  # noqa: E402

from app import habla  # noqa: E402

SALIDA = ROOT / "scratch" / "voces"
VOCES = [
    "es-SV-LorenaNeural", "es-SV-RodrigoNeural",
    "es-GT-MartaNeural", "es-GT-AndresNeural",
    "es-HN-KarlaNeural", "es-HN-CarlosNeural",
    "es-NI-YolandaNeural", "es-NI-FedericoNeural",
    "es-MX-DaliaNeural", "es-MX-JorgeNeural",
]
FRASES = [
    "Ahorita me duele bastante la panza, doctor, y ya van cuatro veces que arrojo.",
    "Desde ayer ando con cursera y calentura, y siento el cuerpo cortado.",
    "Vea, doctor, ni modo, tengo que trabajar aunque me sienta mal.",
    "Es que el pisto no me alcanza para las pastillas, cabal.",
    "Mi cipote anda con tos desde hace tres días, pero ya está mejor.",
    "Puchica, doctor, me siento bien débil y se me nubla la vista.",
    "Mire, vaya pues, le explico: me levanto temprano y me desvelo en la noche.",
    "Ando con un dolor de cabeza que no me deja ni dormir, hombre.",
    "La verdad es que casi no como, nomás una pupusita en la mañana.",
    "Doña Rosa, mi vecina, me dijo que fuera a la unidad de salud.",
]


async def sintetizar(texto: str, voz: str, destino: Path, limite: asyncio.Semaphore) -> bool:
    async with limite:
        for intento in range(3):
            try:
                await edge_tts.Communicate(text=texto, voice=voz).save(str(destino))
                return True
            except Exception as e:  # noqa: BLE001 - es una herramienta de prueba: se informa y se sigue
                if intento == 2:
                    print(f"  no se pudo {voz}: {e}", file=sys.stderr)
                await asyncio.sleep(1)
    return False


async def main(voces: list[str], frases: list[str]) -> int:
    SALIDA.mkdir(parents=True, exist_ok=True)
    disponibles = {v["ShortName"] for v in await edge_tts.list_voices()}
    ausentes = [v for v in voces if v not in disponibles]
    if ausentes:
        print("Voces que Edge TTS no ofrece ahora (se omiten):", ", ".join(ausentes))
    voces = [v for v in voces if v in disponibles]
    if not voces:
        print("Ninguna voz disponible.", file=sys.stderr)
        return 1

    limite = asyncio.Semaphore(5)
    tareas, celdas = [], {}
    for i, frase in enumerate(frases, 1):
        for voz in voces:
            variantes = [("normal", frase)]
            if voz.startswith("es-SV"):
                variantes.append(("con «j» (como la lee la app)", habla.aspirar(frase, "media")))
            for etiqueta, texto in variantes:
                archivo = f"f{i:02d}_{voz}_{'j' if 'j' in etiqueta else 'n'}.mp3"
                celdas[(i, voz, etiqueta)] = (archivo, texto)
                tareas.append(sintetizar(texto, voz, SALIDA / archivo, limite))
    print(f"Sintetizando {len(tareas)} audios con {len(voces)} voces…")
    resultados = await asyncio.gather(*tareas)
    print(f"Listo: {sum(resultados)}/{len(resultados)} audios.")

    filas = []
    for i, frase in enumerate(frases, 1):
        celdas_html = []
        for voz in voces:
            partes = []
            for (n, v, etiqueta), (archivo, texto) in celdas.items():
                if n == i and v == voz and (SALIDA / archivo).exists():
                    partes.append(
                        f"<div><small>{html.escape(etiqueta)}</small><br>"
                        f"<audio controls preload='none' src='{archivo}'></audio>"
                        + (f"<br><small class='txt'>{html.escape(texto)}</small>" if etiqueta != "normal" else "")
                        + "</div>"
                    )
            celdas_html.append(f"<td>{''.join(partes)}</td>")
        filas.append(f"<tr><th>{i}. {html.escape(frase)}</th>{''.join(celdas_html)}<td><textarea rows='3' placeholder='Notas: palabras mal dichas…'></textarea></td></tr>")
    cabecera = "".join(f"<th>{html.escape(v.replace('Neural', ''))}</th>" for v in voces)
    (SALIDA / "index.html").write_text(
        "<!doctype html><meta charset='utf-8'><title>Voces salvadoreñas</title>"
        "<style>body{font:14px system-ui;margin:16px}table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:6px;vertical-align:top}"
        "th:first-child{max-width:260px;text-align:left}audio{width:210px}.txt{color:#666}textarea{width:170px}</style>"
        "<h1>Hoja de escucha: voces para el paciente</h1>"
        "<p>Escucha cada frase y apunta qué palabras suenan mal. Las columnas son voces de Edge TTS (es-SV = El Salvador).</p>"
        f"<table><tr><th>Frase</th>{cabecera}<th>Notas</th></tr>{''.join(filas)}</table>",
        encoding="utf-8",
    )
    print(f"Abre {SALIDA / 'index.html'}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--voces", help="lista separada por comas")
    ap.add_argument("--frases", help="archivo de texto con una frase por línea")
    a = ap.parse_args()
    voces = a.voces.split(",") if a.voces else VOCES
    frases = [l.strip() for l in Path(a.frases).read_text(encoding="utf-8").splitlines() if l.strip()] if a.frases else FRASES
    raise SystemExit(asyncio.run(main(voces, frases)))
