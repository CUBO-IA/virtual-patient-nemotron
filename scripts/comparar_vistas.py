"""Resume la prueba A/B de la vista de consulta (backend/app/experimento.py).

    python scripts/comparar_vistas.py [ruta/ab_vista.jsonl]

Compara por la vista ASIGNADA (aunque el estudiante haya cambiado a la otra) y, para no contar varias veces a quien
practica mucho, primero promedia las consultas de cada participante en cada vista. La diferencia y su valor p se
calculan solo con los participantes que terminaron consultas en las dos vistas (permutación de signos pareada).
"""
import itertools
import json
import random
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VISTAS = ("clasica", "escritorio")
MIN_PARTICIPANTES = 12  # por debajo, el resultado solo orienta
METRICAS = [
    ("opinion", "Qué tan real se sintió (1-5)", 1),
    ("cobertura", "Puntos de la entrevista cubiertos (%)", 100),
    ("diagnostico_correcto", "Diagnóstico correcto (%)", 100),
    ("puntaje", "Puntaje (0-100)", 1),
    ("preguntas", "Preguntas por consulta", 1),
    ("duracion_seg", "Duración (min)", 1 / 60),
]


def leer(ruta: Path) -> list[dict]:
    """Une los eventos de cada sesión en una fila. Una línea dañada se salta."""
    sesiones: dict[str, dict] = {}
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(linea)
            fila = sesiones.setdefault(e["sesion"], {"participante": e["participante"], "vista": e["vista"], "terminada": False})
        except (ValueError, KeyError, TypeError):
            continue
        if e.get("evento") == "fin":
            fila.update({k: v for k, v in e.items() if k not in ("t", "evento", "sesion")}, terminada=True)
        elif e.get("evento") == "opinion":
            fila["opinion"] = e.get("opinion")  # si la cambió, vale la última
    return [f for f in sesiones.values() if f["vista"] in VISTAS]


def por_participante(filas: list[dict], clave: str, escala: float) -> dict[str, dict[str, float]]:
    """{vista: {participante: promedio}} de una métrica."""
    valores: dict[str, dict[str, list]] = {v: {} for v in VISTAS}
    for f in filas:
        if f.get(clave) is not None:
            valores[f["vista"]].setdefault(f["participante"], []).append(float(f[clave]) * escala)
    return {v: {p: statistics.fmean(xs) for p, xs in d.items()} for v, d in valores.items()}


def valor_p(diferencias: list[float]) -> float | None:
    """Permutación de signos, bilateral. Exacta hasta 12 participantes; con más, 20 000 permutaciones al azar."""
    if len(diferencias) < 2:
        return None
    n, real = len(diferencias), abs(sum(diferencias)) - 1e-9
    if n <= 12:
        signos = list(itertools.product((1, -1), repeat=n))
        return sum(abs(sum(s * d for s, d in zip(fila, diferencias))) >= real for fila in signos) / len(signos)
    azar = random.Random(0)
    veces = 20_000
    iguales = sum(abs(sum(d if azar.random() < 0.5 else -d for d in diferencias)) >= real for _ in range(veces))
    return (iguales + 1) / (veces + 1)


def resumir(filas: list[dict]) -> str:
    salida = []
    for v in VISTAS:
        propias = [f for f in filas if f["vista"] == v]
        fin = [f for f in propias if f["terminada"]]
        cambio = sum(1 for f in fin if f.get("cambios"))
        salida.append(f"{v}: {len(propias)} consultas, {len(fin)} terminadas, en {cambio} se cambió de vista")
    usadas = [f for f in filas if f["vista"] == "escritorio" and f["terminada"]]
    if usadas:
        salida.append(f"Tocó alguna parte del cuerpo: {sum(1 for f in usadas if f.get('zonas'))} de {len(usadas)} consultas en escritorio")
    salida += ["", f"{'':40}{'clásica':>10}{'escritorio':>12}{'diferencia':>12}{'p':>8}{'personas':>10}"]
    pareados = 0
    for clave, nombre, escala in METRICAS:
        d = por_participante(filas, clave, escala)
        celdas = [f"{statistics.fmean(d[v].values()):.1f}" if d[v] else "-" for v in VISTAS]
        ambos = sorted(d["clasica"].keys() & d["escritorio"].keys())
        difs = [d["escritorio"][p] - d["clasica"][p] for p in ambos]
        p = valor_p(difs)
        dif = f"{statistics.fmean(difs):+.1f}" if difs else "-"
        salida.append(f"{nombre:40}{celdas[0]:>10}{celdas[1]:>12}{dif:>12}{'-' if p is None else format(p, '.3f'):>8}{len(ambos):>10}")
        pareados = max(pareados, len(ambos))
    salida.append("")
    salida.append("«diferencia», «p» y «personas» usan solo a quienes terminaron consultas en las dos vistas.")
    if pareados < MIN_PARTICIPANTES:
        salida.append(f"Aviso: {pareados} personas probaron las dos vistas (conviene llegar a {MIN_PARTICIPANTES}). Es una orientación, no una conclusión.")
    return "\n".join(salida)


def main() -> int:
    ruta = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / ".datos" / "ab_vista.jsonl"
    if not ruta.exists():
        print(f"Todavía no hay datos en {ruta}. Pon AB_VISTA=true en .env, reinicia el backend y termina alguna consulta.")
        return 1
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(resumir(leer(ruta)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
