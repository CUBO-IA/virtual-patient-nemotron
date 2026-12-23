"""Limpia la boca de los personajes 01 a 10 (los 11 a 24 son SVG y ya salen bien).

Las capas de boca se superponen a `base.png`, así que la base no debe conservar restos de la boca original. Se parte de
`paciente_NN.png` (la cara completa), se borra solo la boca y se guarda como `base.png`; la boca original recortada pasa
a `boca_cerrada.png`. En el personaje 10, además, las bocas se dibujan en su sitio y no sobre la nariz.
Se puede volver a ejecutar sin que el resultado cambie. Después hay que ejecutar scripts/cejas_dolor.py.

Uso: pip install pillow numpy opencv-python-headless && python scripts/bocas_png.py
"""
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from fix_patient_mouths import create_mouth_variants

PACIENTES = Path(__file__).resolve().parents[1] / "frontend" / "public" / "pacientes"
# Zona de la boca original en la cara completa (x1, y1, x2, y2), sin tocar bigote, barba ni pliegues
ZONAS = {1: (437, 538, 604, 580), 2: (443, 498, 594, 548), 3: (440, 538, 593, 573), 4: (436, 540, 592, 590),
         5: (438, 540, 589, 572), 6: (411, 504, 558, 552), 7: (438, 562, 589, 592), 8: (438, 524, 590, 562),
         9: (423, 552, 602, 588), 10: (420, 592, 608, 646)}


def mascara_boca(rgb: np.ndarray, zona: tuple[int, int, int, int]) -> tuple[np.ndarray, np.ndarray]:
    """Trazo y labios: lo que se aparta del color de la piel y está unido al trazo oscuro."""
    x1, y1, x2, y2 = zona
    trozo = rgb[y1:y2, x1:x2].astype(int)
    claros = trozo[trozo.max(2) > 150]
    piel = np.percentile(claros, 70, axis=0)
    gris = (trozo.max(2) - trozo.min(2) < 45) & (trozo.max(2) > 110)  # canas del bigote
    distinto = ((np.abs(trozo - piel).sum(2) > 42) & ~gris).astype(np.uint8)
    oscuro = trozo.max(2) < 110
    _, partes = cv2.connectedComponents(distinto)
    boca = np.isin(partes, [n for n in np.unique(partes[oscuro]) if n])
    m = np.zeros(rgb.shape[:2], np.uint8)
    m[y1:y2, x1:x2] = boca
    m = cv2.dilate(m, np.ones((7, 7), np.uint8))
    # Alrededor: barba, bigote y pliegues. No se borran ni sirven como color de piel (dejarían manchas)
    y1, y2, x1, x2 = y1 - 25, y2 + 25, x1 - 25, x2 + 25
    otros = np.zeros_like(m)
    otros[y1:y2, x1:x2] = np.abs(rgb[y1:y2, x1:x2].astype(int) - piel).sum(2) > 42
    otros = cv2.dilate(otros & (1 - m), np.ones((3, 3), np.uint8))
    return m, otros


if __name__ == "__main__":
    for n, zona in ZONAS.items():
        carpeta = PACIENTES / "capas" / f"paciente_{n:02d}"
        cara = np.array(Image.open(PACIENTES / f"paciente_{n:02d}.png").convert("RGBA"))
        rgb = cara[..., :3].copy()
        boca, otros = mascara_boca(rgb, zona)
        base = cara.copy()
        piel = cv2.inpaint(rgb, (boca | cv2.dilate(otros, np.ones((5, 5), np.uint8))) * 255, 7, cv2.INPAINT_TELEA)
        base[..., :3] = np.where(((boca == 1) & (otros == 0))[..., None], piel, rgb)
        Image.fromarray(base).save(carpeta / "base.png")
        borde = cv2.GaussianBlur(boca * 255, (3, 3), 0)
        Image.fromarray(np.dstack([rgb, borde])).save(carpeta / "boca_cerrada.png")
        if n == 10:
            for nombre, capa in create_mouth_variants(1024, 1024, 512, 610, 140).items():
                capa.save(carpeta / nombre)
        print(f"paciente_{n:02d} listo")
