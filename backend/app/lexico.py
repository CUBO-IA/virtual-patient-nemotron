"""Búsqueda por palabras (BM25) y fusión de resultados. Sin dependencias ni red."""
import math
import re
import unicodedata
from collections import Counter

_VACIAS = set("de la el en y a los las del con por para un una que se o es al su lo como mas no sin sus e ser si son este esta".split())
_RAIZ = 7  # letras: junta singular/plural y derivados («antiagregante», «antiagregantes»)


def normalizar(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")


def raices(texto: str) -> list[str]:
    return [w[:_RAIZ] for w in re.findall(r"[a-z0-9]+", normalizar(texto)) if len(w) > 1 and w not in _VACIAS]


class Indice:
    def __init__(self, textos: list[str]):
        self.docs = [Counter(raices(t)) for t in textos]
        self.largos = [sum(d.values()) for d in self.docs]
        self.medio = (sum(self.largos) / len(self.largos) if self.largos else 0) or 1
        frec = Counter(w for d in self.docs for w in d)
        self.idf = {w: math.log(1 + (len(textos) - n + 0.5) / (n + 0.5)) for w, n in frec.items()}

    def buscar(self, consulta: str, k: int = 20) -> list[int]:
        """Posiciones de los textos con alguna palabra de la consulta, del mejor al peor."""
        palabras = set(raices(consulta))
        puntos = [
            sum(self.idf[w] * d[w] * 2.2 / (d[w] + 1.2 * (0.25 + 0.75 * n / self.medio)) for w in palabras if w in d)
            for d, n in zip(self.docs, self.largos)
        ]
        return [i for i in sorted(range(len(puntos)), key=lambda i: -puntos[i]) if puntos[i] > 0][:k]


def fusionar(*listas: list[int]) -> list[int]:
    """Fusión por posición (reciprocal rank fusion): no compara puntajes de escalas distintas."""
    total: dict[int, float] = {}
    for lista in listas:
        for pos, i in enumerate(lista):
            total[i] = total.get(i, 0.0) + 1 / (60 + pos)
    return sorted(total, key=lambda i: -total[i])
