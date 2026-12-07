"""Añade `signos_vitales` (y, si aplica, `antropometria`) a data/casos.json y data/urgencias.json.

Los rangos son un BORRADOR sin revisión clínica: los escribió una IA y ninguna persona del área de la salud los
ha revisado (por eso se ofrecen solo con SEGUIMIENTO_DEMO=true o con el caso validado). Cada rango es
[mínimo, máximo]; cada sesión toma un valor dentro de él. Es repetible: reemplaza lo que ya haya.

Uso:  python scripts/agregar_signos_vitales.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.signos import errores_rangos  # noqa: E402


def sv(temp, sis, dia, fc, fr, spo2):
    return {
        "temperatura_c": temp, "pa_sistolica": sis, "pa_diastolica": dia,
        "fc_lpm": fc, "fr_rpm": fr, "spo2_pct": spo2,
    }


# Consulta (data/casos.json). Coherentes con lo que ya dicen los casos (p. ej. «fiebre como 39 grados» en dengue
# y SatO2 92 % en neumonía).
CASOS = {
    "c_dengue_01": sv([38.4, 39.4], [100, 118], [62, 76], [100, 118], [18, 22], [95, 98]),
    "c_erc_01": sv([36.3, 37.0], [142, 168], [86, 102], [70, 90], [16, 20], [95, 98]),
    "c_dm2_01": sv([36.4, 37.2], [124, 146], [78, 92], [76, 96], [16, 18], [96, 99]),
    "c_hta_01": sv([36.4, 37.1], [188, 214], [108, 124], [80, 100], [16, 20], [95, 98]),
    "c_trauma_01": sv([36.3, 37.2], [104, 128], [64, 82], [94, 114], [20, 24], [93, 97]),
    "c_gea_01": sv([37.2, 38.2], [96, 112], [60, 72], [98, 114], [18, 22], [96, 99]),
    "c_nac_01": sv([38.6, 39.6], [108, 130], [64, 80], [100, 120], [22, 28], [90, 94]),
    "c_depresion_01": sv([36.3, 37.0], [108, 128], [68, 82], [64, 84], [14, 18], [97, 99]),
}
# Con IMC fijado por el caso, el peso de la persona se ajusta a ese rango (misma estatura).
ANTROPOMETRIA = {
    "c_dm2_01": {"imc": [27.0, 35.0]},
    "c_hta_01": {"imc": [26.0, 34.0]},
}

# Urgencias (data/urgencias.json)
URGENCIAS = {
    "u_infarto_01": sv([36.3, 37.0], [148, 176], [88, 106], [96, 116], [20, 24], [93, 96]),
    "u_derrame_01": sv([36.5, 37.2], [176, 206], [96, 116], [68, 92], [16, 20], [94, 97]),
    "u_neumonia_alarma_01": sv([38.6, 39.8], [98, 120], [58, 76], [112, 132], [26, 32], [86, 91]),
    "u_dengue_alarma_01": sv([37.0, 38.4], [88, 102], [56, 68], [110, 126], [22, 26], [95, 98]),
    "u_gastro_leve_01": sv([36.7, 37.4], [110, 126], [70, 82], [76, 92], [14, 18], [97, 99]),
}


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


def aplicar(nombre: str, datos: dict, antropometria: dict | None = None) -> int:
    path = ROOT / "data" / nombre
    casos = json.loads(path.read_text(encoding="utf-8"))
    ids = {c["id"] for c in casos}
    faltan = set(datos) - ids
    sin_datos = ids - set(datos)
    if faltan or sin_datos:
        raise ValueError(f"{nombre}: ids sin coincidencia (sobran {sorted(faltan)}, faltan {sorted(sin_datos)})")
    for c in casos:
        errores = errores_rangos(datos[c["id"]])
        if errores:
            raise ValueError(f"{c['id']}: {'; '.join(errores)}")
        c["signos_vitales"] = datos[c["id"]]
        if antropometria and c["id"] in antropometria:
            c["antropometria"] = antropometria[c["id"]]
    escribir_atomico(path, casos)
    return len(casos)


def main() -> int:
    try:
        print(f"casos.json: {aplicar('casos.json', CASOS, ANTROPOMETRIA)} casos con signos vitales")
        print(f"urgencias.json: {aplicar('urgencias.json', URGENCIAS)} casos con signos vitales")
    except (OSError, ValueError) as e:
        print(f"No se escribió nada más: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
