"""Ceja de dolor de los personajes 01 a 10 (los 11 a 24 ya la traen en scripts/dibujar_personajes.mjs).

La ceja normal está pintada en `base.png`. La capa `ojos_dolor.png` la tapa con piel y dibuja la misma ceja
inclinada, con el extremo interior hacia arriba: así nunca se ven dos cejas en el mismo ojo. Actualiza también
`paciente_NN_dolor.png`. Se puede volver a ejecutar sin que el resultado cambie.

Uso: pip install pillow numpy opencv-python-headless && python scripts/cejas_dolor.py
"""
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

PACIENTES = Path(__file__).resolve().parents[1] / "frontend" / "public" / "pacientes"
GIRO = 10  # grados
# Un punto dentro de cada ceja en base.png: (x izquierda, x derecha, y)
CEJAS = {1: (415, 600, 350), 2: (430, 580, 342), 3: (430, 590, 344), 4: (430, 590, 345), 5: (430, 590, 345),
         6: (405, 560, 347), 7: (425, 590, 362), 8: (425, 595, 352), 9: (425, 595, 368), 10: (425, 595, 385)}


def capa_dolor(base: np.ndarray, puntos: tuple[int, int, int]) -> Image.Image:
    rgb = base[..., :3]
    alto, bajo = rgb.max(2).astype(int), rgb.min(2).astype(int)
    pelo = ((alto - bajo < 60) | (alto < 110)).astype(np.uint8)  # gris, blanco u oscuro; la piel es más viva
    _, zonas = cv2.connectedComponents(pelo, connectivity=4)
    xi, xd, y = puntos
    capa = Image.new("RGBA", (rgb.shape[1], rgb.shape[0]))
    giradas = []
    for x, lado in ((xi, 1), (xd, -1)):
        ceja = (zonas == zonas[y, x]).astype(np.uint8)
        ys, xs = np.nonzero(ceja)
        if not pelo[y, x] or not (70 < np.ptp(xs) < 150 and np.ptp(ys) < 60):
            raise SystemExit(f"Ceja mal detectada en {x},{y}: {np.ptp(xs)}x{np.ptp(ys)}")
        tapa = cv2.dilate(ceja, np.ones((9, 9), np.uint8))
        # El cabello junto a la ceja no se tapa ni se usa como color de piel (dejaría una mancha oscura)
        cabello = cv2.dilate(pelo & (1 - ceja), np.ones((5, 5), np.uint8))
        piel = cv2.inpaint(rgb, (tapa | cabello) * 255, 5, cv2.INPAINT_TELEA)
        tapa &= 1 - (cabello & (1 - cv2.dilate(ceja, np.ones((5, 5), np.uint8))))
        capa.alpha_composite(Image.fromarray(np.dstack([piel, cv2.GaussianBlur(tapa * 255, (3, 3), 0)])))
        # Transparencia del borde según cuánto se aleja de la piel, para que no quede un halo
        borde = cv2.GaussianBlur(cv2.dilate(ceja, np.ones((3, 3), np.uint8)) * 255, (3, 3), 0)
        largo = np.ptp(xs)
        eje = (float(xs.min() + 0.3 * largo if lado == 1 else xs.max() - 0.3 * largo), float(ys.mean()))
        recorte = Image.fromarray(np.dstack([rgb, borde]))
        giradas.append(recorte.rotate(GIRO * lado, Image.BICUBIC, center=eje))
    for g in giradas:
        capa.alpha_composite(g)
    return capa


for n, puntos in CEJAS.items():
    carpeta = PACIENTES / "capas" / f"paciente_{n:02d}"
    base = Image.open(carpeta / "base.png").convert("RGBA")
    capa = capa_dolor(np.array(base), puntos)
    capa.save(carpeta / "ojos_dolor.png")
    junta = Image.alpha_composite(base, capa)
    junta.alpha_composite(Image.open(carpeta / "boca_dolor.png").convert("RGBA"))
    junta.save(PACIENTES / f"paciente_{n:02d}_dolor.png")
    print(f"paciente_{n:02d} listo")
