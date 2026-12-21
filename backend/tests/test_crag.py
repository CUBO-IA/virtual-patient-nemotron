"""Búsqueda en guías y su corrección (CRAG). No necesita Ollama, Chroma ni red."""
import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from app import config, crag, lexico, llm, rag, seguimiento
from app.trocear import MAX_PALABRAS, trocear


@pytest.fixture(autouse=True)
def _rag_activo(monkeypatch):
    monkeypatch.setattr(config, "RAG_ENABLED", True)


def _trozo(texto, pagina=1):
    return {"fuente": "dengue.pdf", "pagina": pagina, "seccion": "Manejo", "fragmento": texto}


AINE = _trozo("Se sugiere paracetamol en lugar de antiinflamatorios no esteroideos (AINE).", 12)
AJENO = _trozo("El zancudo transmisor se reproduce en agua estancada.", 3)


def _recuperar(busquedas, respuestas):
    with patch("app.rag.consultar", new_callable=AsyncMock, side_effect=busquedas) as buscar, \
            patch("app.llm.chat_once", new_callable=AsyncMock, side_effect=respuestas) as modelo:
        r = asyncio.run(crag.recuperar("dengue", "Dengue", "ibuprofeno", "Ibuprofeno"))
    return r, buscar, modelo


FARMACOS = _trozo("Uso de AINE y otros fármacos en el dolor.", 7)
ANALGESIA = _trozo("Tabla de analgésicos permitidos.", 20)


def test_correcto_usa_solo_lo_que_nombra_la_decision_y_ordena_por_nota():
    r, buscar, modelo = _recuperar([[AJENO, FARMACOS, AINE]], ['{"1": 1, "2": 2}'])
    assert r["estado"] == "correcto" and [f["pagina"] for f in r["fragmentos"]] == [12, 7]
    assert "AINE" in buscar.await_args.args[1]  # la búsqueda lleva los sinónimos
    assert AJENO["fragmento"] not in str(modelo.await_args)


def test_si_nada_sirve_reformula_y_busca_otra_vez():
    r, buscar, _ = _recuperar([[AJENO], [AJENO, ANALGESIA]], ["analgésicos, dengue grave", '{"1": 2}'])
    assert r["estado"] == "corregido" and [f["pagina"] for f in r["fragmentos"]] == [20]
    assert "analgésicos" in buscar.await_args_list[1].args[1] and "dengue" not in buscar.await_args_list[1].args[1]


def test_el_juez_puede_descartar_todo_y_no_se_busca_mas_de_dos_veces():
    r, buscar, _ = _recuperar([[AINE], [ANALGESIA]], ['{"1": 0}', "analgésicos", '{"1": 0}'])
    assert r == {"estado": "incorrecto", "fragmentos": []} and buscar.await_count == 2


def test_si_el_modelo_falla_o_no_se_entiende_basta_con_nombrar_la_decision():
    for fallo in (llm.LLMError("caído"), "no sé"):
        crag._cache.clear()
        r, _, _ = _recuperar([[AJENO, AINE]], [fallo])
        assert [f["pagina"] for f in r["fragmentos"]] == [12]


def test_con_crag_apagado_no_llama_al_modelo(monkeypatch):
    monkeypatch.setattr(config, "CRAG_ENABLED", False)
    r, buscar, modelo = _recuperar([[AJENO]], [])
    assert r["fragmentos"] == [] and buscar.await_count == 1 and modelo.await_count == 0


def test_recuerda_el_resultado_pero_no_una_guia_vacia():
    _recuperar([[]], [])
    r, buscar, _ = _recuperar([[AINE]], ['{"1": 2}'])
    assert r["fragmentos"] and buscar.await_count == 1
    _, buscar, modelo = _recuperar([], [])
    assert buscar.await_count == 0 and modelo.await_count == 0


@pytest.mark.parametrize("respuesta,esperado", [
    ('{"1": 2, "2": 0}', [2, 0, 0]),
    ("```json\n{\"2\": 1}\n```", [0, 1, 0]),
    ("1: 2\n3: 1", [2, 0, 1]),
    ("ninguno sirve", None),
])
def test_lectura_de_las_notas(respuesta, esperado):
    assert crag.leer_notas(respuesta, 3) == esperado


def test_los_sinonimos_corresponden_a_decisiones_del_catalogo():
    buscar = (seguimiento.obtener_prueba_catalogo, seguimiento.obtener_medicamento_catalogo, seguimiento.obtener_indicacion_catalogo)
    assert crag._sinonimos()
    assert [i for i in crag._sinonimos() if not any(f(i) for f in buscar)] == []


def test_trocear_separa_secciones_une_guiones_y_limita_el_largo():
    texto = "Tratamiento\n" + "Se indica reposo y se evita la sal en la co-\nmida diaria. " * 8 + "\nPrevención\n" + "Palabra " * 400
    trozos = trocear(texto)
    assert trozos[0][0] == "Tratamiento" and "comida" in trozos[0][1]
    assert trozos[-1][0] == "Prevención"
    assert all(len(t.split()) <= MAX_PALABRAS for _, t in trozos)


def test_busqueda_por_palabras_ignora_tildes_y_plurales():
    i = lexico.Indice(["Antiagregantes plaquetarios en prevención", "Dieta baja en sal"])
    assert i.buscar("antiagregante") == [0] and i.buscar("DIÉTA") == [1] and i.buscar("fractura") == []
    assert lexico.fusionar([0, 1], [1, 2])[0] == 1


class _Coleccion:
    def get(self, **kw):
        assert kw["where"] == {"enfermedad": "dengue"}
        return {"ids": ["a", "b"], "documents": [AJENO["fragmento"], AINE["fragmento"]],
                "metadatas": [{"fuente": "dengue.pdf", "pagina": 3, "seccion": ""}, {"fuente": "dengue.pdf", "pagina": 12, "seccion": ""}]}

    def query(self, **kw):
        return {"ids": [["b", "a"]]}


def test_consultar_combina_las_busquedas_y_funciona_sin_embeddings(monkeypatch):
    class Cliente:
        def get_collection(self, name):
            assert name == rag.COLECCION
            return _Coleccion()

    monkeypatch.setattr(rag, "cliente_chroma", lambda: Cliente())
    monkeypatch.setattr(rag, "embed_query", AsyncMock(return_value=[1.0]))
    assert [t["pagina"] for t in asyncio.run(rag.consultar("dengue", "AINE"))] == [12, 3]
    monkeypatch.setattr(rag, "embed_query", AsyncMock(return_value=None))
    assert [t["pagina"] for t in asyncio.run(rag.consultar("dengue", "AINE"))] == [12]
