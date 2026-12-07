"""Añade peso, estatura e IMC a data/personas.json (deterministas por persona, sin modelo de lenguaje).

El dataset de personas no trae datos del cuerpo, así que se generan con `backend/app/signos.py`: estatura según
sexo y edad, e IMC con una distribución aproximada por edad. Son datos sintéticos y sus medias están por confirmar
con una fuente citable. Es repetible: solo toca a las personas sin la versión actual.

Uso:  python scripts/generar_antropometria.py [--forzar]
"""
import json
import os
import statistics
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.signos import VERSION_ANTROPOMETRIA, generar_antropometria  # noqa: E402

PERSONAS = ROOT / "data" / "personas.json"


def escribir_atomico(path: Path, objeto) -> None:
    temporal = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False) as f:
            temporal = Path(f.name)
            json.dump(objeto, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(temporal, path)
    finally:
        if temporal and temporal.exists():
            temporal.unlink(missing_ok=True)


def categoria_imc(imc: float) -> str:
    return "bajo peso" if imc < 18.5 else "normal" if imc < 25 else "sobrepeso" if imc < 30 else "obesidad"


def main(argv) -> int:
    forzar = "--forzar" in argv
    try:
        personas = json.loads(PERSONAS.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"No se pudo leer {PERSONAS}: {e}", file=sys.stderr)
        return 1
    nuevas = 0
    for p in personas:
        if p.get("antropometria_version") == VERSION_ANTROPOMETRIA and not forzar:
            continue
        p.update(generar_antropometria(p["id"], p["sexo"], int(p["edad"])))
        p["antropometria_version"] = VERSION_ANTROPOMETRIA
        nuevas += 1
    if nuevas:
        escribir_atomico(PERSONAS, personas)
    print(f"{nuevas} personas actualizadas de {len(personas)}.")
    for sexo in ("M", "F"):
        grupo = [p for p in personas if p["sexo"] == sexo]
        if grupo:
            print(
                f"{sexo}: n={len(grupo)} estatura media {statistics.mean(p['estatura_cm'] for p in grupo):.1f} cm, "
                f"peso medio {statistics.mean(p['peso_kg'] for p in grupo):.1f} kg, IMC medio {statistics.mean(p['imc'] for p in grupo):.1f}"
            )
    print("IMC:", dict(Counter(categoria_imc(p["imc"]) for p in personas)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
