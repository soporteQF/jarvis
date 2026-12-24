"""Una acción de un solo paso se responde con una sola vuelta a la IA (antes eran dos: pedir la herramienta
y luego que la IA repitiera su resultado), así responde antes y gasta la mitad del cupo gratis."""

from llm_falso import LLMFalso
from test_silencios import ConsolaMuda, _cerebro

from jarvis.asistente import correr_texto


async def test_accion_de_un_paso_una_sola_vuelta(config, plataforma):
    consola = ConsolaMuda()
    async with LLMFalso() as falso:
        await correr_texto(config, consola, plataforma=plataforma, llm=_cerebro(falso.url),
                           lineas=["ponme algo en Spotify"])
    assert ("abrir_app", "Spotify") in plataforma.acciones
    assert len(falso.pedidos) == 1
    assert consola.dichos == ["Abriendo Spotify."]


async def test_pedido_de_varios_pasos_deja_seguir_a_la_ia(config, plataforma):
    consola = ConsolaMuda()
    async with LLMFalso() as falso:
        await correr_texto(config, consola, plataforma=plataforma, llm=_cerebro(falso.url),
                           lineas=["abre Spotify y luego busca algo de rock"])
    assert len(falso.pedidos) == 2  # la IA ve el resultado y puede seguir con el siguiente paso


def test_resultados_viejos_largos_se_achican():
    from pipecat.processors.aggregators.llm_context import LLMContext

    from jarvis.atajos import MAX_RESULTADO_VIEJO, recortar_historial

    pagina = "x" * 7000
    contexto = LLMContext(messages=[
        {"role": "user", "content": "léeme la página"},
        {"role": "assistant", "tool_calls": [{"id": "1", "type": "function", "function": {"name": "leer_pagina", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "1", "content": pagina},
        {"role": "assistant", "content": "Listo."},
        {"role": "user", "content": "¿y qué hora es?"},
    ])
    recortar_historial(contexto, 16)
    viejo = contexto.get_messages()[2]["content"]
    assert len(viejo) <= MAX_RESULTADO_VIEJO + 20
    # el del turno actual se deja entero
    contexto.add_message({"role": "tool", "tool_call_id": "2", "content": pagina})
    recortar_historial(contexto, 16)
    assert contexto.get_messages()[-1]["content"] == pagina


def test_herramientas_de_siempre_van_primero_y_en_el_mismo_orden():
    from evaluacion.medir import _registro

    from jarvis.habilidades.seleccion import NUCLEO, elegir

    r = _registro()

    def nombres(texto):
        return [t.name for t in r.herramientas(elegir(r, [{"role": "user", "content": texto}]), con_manejador=False)]

    a, b = nombres("hola"), nombres("prende la luz del cuarto")
    assert b[: len(a)] == a  # el comienzo es igual: se aprovecha la caché de la nube
    assert all(r.grupos[n] in NUCLEO for n in a)
