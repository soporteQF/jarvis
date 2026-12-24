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
