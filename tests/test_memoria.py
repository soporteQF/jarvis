"""La memoria de Jarvis: recordar, no repetir, olvidar, buscar lo que pediste y no guardar secretos."""

import time

import pytest
from llm_falso import LLMFalso
from pipecat.services.openai.llm import OpenAILLMService

from jarvis.memoria import Memoria, NoSeGuarda, abrir


@pytest.fixture
def memoria(tmp_path):
    m = Memoria(tmp_path / "m.db")
    yield m
    m.cerrar()


def test_recordar_y_no_repetir(memoria):
    a = memoria.recordar("Su hija se llama Ana", "persona")
    b = memoria.recordar("Su hija se llama Ana.", "persona")  # casi igual: se actualiza
    memoria.recordar("Su hija se llama Ana y tiene cinco años", "persona")  # más dato: es otro recuerdo
    assert a.id == b.id
    assert len(memoria.listar()) == 2
    texto = memoria.para_ia()
    assert "Personas:" in texto and "Su hija se llama Ana" in texto


@pytest.mark.parametrize("secreto", ["Mi contraseña del banco es gato123", "Su llave es gsk_abc123",
                                     "La tarjeta 4111 1111 1111 1111", "El PIN es 4321", ""])
def test_no_guarda_secretos(memoria, secreto):
    with pytest.raises(NoSeGuarda):
        memoria.recordar(secreto)
    assert memoria.listar() == []


def test_olvidar(memoria):
    memoria.recordar("Le gusta el café sin azúcar", "gusto")
    memoria.recordar("Está armando el proyecto Atlas", "proyecto")
    assert memoria.olvidar("lo del café").texto == "Le gusta el café sin azúcar"
    assert [r.texto for r in memoria.listar()] == ["Está armando el proyecto Atlas"]
    assert memoria.olvidar("algo que nunca dijo de marte") is None
    assert memoria.ultimo().texto == "Está armando el proyecto Atlas"
    assert memoria.borrar_todo() == 1 and memoria.listar() == []


def test_editar_y_avisos(memoria):
    avisos = []
    memoria.al_cambiar(lambda accion, r: avisos.append((accion, r.texto if r else None)))
    r = memoria.recordar("Prefiere respuestas cortas", "gusto")
    memoria.editar(r.id, "Prefiere respuestas muy cortas")
    memoria.borrar(r.id)
    assert avisos == [("recordar", "Prefiere respuestas cortas"), ("editar", "Prefiere respuestas muy cortas"),
                      ("olvidar", "Prefiere respuestas muy cortas")]


def test_historial_y_buscar_lo_que_pediste(memoria):
    memoria.anotar("tu", "Ponme un recordatorio para el dentista")
    memoria.anotar("jarvis", "Listo")
    memoria.anotar("tu", "Abre Spotify")
    hallado = memoria.buscar_historial("dentista")
    assert [h["texto"] for h in hallado] == ["Ponme un recordatorio para el dentista"]
    assert len(memoria.historial()) == 3
    assert memoria.borrar_historial() == 3


def test_historial_viejo_se_borra(tmp_path):
    m = Memoria(tmp_path / "v.db")
    m._db.execute("INSERT INTO historial (t, rol, texto) VALUES (?, 'tu', 'hace mucho')", (time.time() - 90 * 86400,))
    m._db.commit()
    m.cerrar()
    assert Memoria(tmp_path / "v.db").historial(dias=365) == []


def test_abrir_da_la_misma_memoria(tmp_path):
    assert abrir(tmp_path / "x.db") is abrir(tmp_path / "x.db")


def test_olvida_eso_es_atajo():
    from jarvis.enrutador import interpretar

    assert interpretar("Jarvis, olvida eso").habilidad == "olvidar_eso"
    assert interpretar("olvida lo que te dije").habilidad == "olvidar_eso"
    assert interpretar("olvida que me gusta el café") is None  # eso lo resuelve la IA


async def test_conversacion_recuerda_y_olvida(config, plataforma):
    from test_conversacion import ConsolaMuda

    from jarvis.asistente import correr_texto
    from jarvis.memoria import abrir as abrir_memoria
    from jarvis.persona import instrucciones

    consola = ConsolaMuda()
    async with LLMFalso() as falso:
        llm = OpenAILLMService(
            api_key="falsa", base_url=falso.url,
            settings=OpenAILLMService.Settings(model="falso", system_instruction=instrucciones(config)),
        )
        await correr_texto(config, consola, plataforma=plataforma, llm=llm,
                           lineas=["recuerda que mi hija se llama Ana", "hola", "olvida eso", "hola otra vez"])

    memoria = abrir_memoria()
    assert memoria.listar() == []  # "olvida eso" lo borró
    sistemas = [p["messages"][0]["content"] for p in falso.pedidos]
    # 1) pide recordar (el resultado se dice directo, sin otra vuelta), 2) "hola" ya ve el recuerdo,
    # 3) tras olvidar ya no
    assert "mi hija se llama ana" not in sistemas[0].lower()
    assert "mi hija se llama ana" in sistemas[1].lower()
    assert "mi hija se llama ana" not in sistemas[-1].lower()
    assert any("lo olvidé" in d.lower() for d in consola.dichos)
    assert [h["texto"] for h in memoria.historial() if h["rol"] == "tu"][:1] == ["recuerda que mi hija se llama Ana"]
