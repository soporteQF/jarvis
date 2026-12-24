"""Cada camino que antes terminaba en silencio ahora termina con Jarvis diciendo algo.

Corre la conversación completa (modo texto, mismo cerebro y atajos que la voz) contra una nube falsa."""

import time

from llm_falso import LLMFalso

from jarvis.asistente import correr_texto
from jarvis.cerebro.resiliente import CerebroResiliente
from jarvis.consola import Consola


class ConsolaMuda(Consola):
    def __init__(self):
        super().__init__()
        self.dichos: list[str] = []

    def jarvis(self, texto):
        self.dichos.append(texto)


def _cerebro(url, respaldos=("openai/gpt-oss-20b",)):
    return CerebroResiliente(respaldos=list(respaldos), api_key="falsa", base_url=url,
                             settings=CerebroResiliente.Settings(model="openai/gpt-oss-120b", system_instruction="Eres Jarvis"))


async def _conversar(config, plataforma, guion, lineas, respaldos=("openai/gpt-oss-20b",)):
    consola = ConsolaMuda()
    async with LLMFalso(guion) as falso:
        inicio = time.monotonic()
        await correr_texto(config, consola, plataforma=plataforma, llm=_cerebro(falso.url, respaldos), lineas=lineas)
        return consola.dichos, falso.pedidos, time.monotonic() - inicio


async def test_respuesta_vacia_reintenta_y_contesta(config, plataforma):
    dichos, pedidos, _ = await _conversar(config, plataforma, ["vacio"], ["cuéntame algo"])
    assert len(pedidos) == 2
    assert any("en qué te ayudo" in d for d in dichos)


async def test_respuesta_vacia_dos_veces_avisa_en_vez_de_callar(config, plataforma):
    dichos, _, _ = await _conversar(config, plataforma, ["vacio", "vacio"], ["cuéntame algo"])
    assert any("No te entendí bien" in d for d in dichos), dichos


async def test_limite_diario_cambia_de_modelo_al_instante(config, plataforma):
    dichos, pedidos, segundos = await _conversar(config, plataforma, ["429_diario"], ["hola"])
    assert [p["model"] for p in pedidos] == ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]
    assert any("en qué te ayudo" in d for d in dichos)
    assert segundos < 5  # antes el cliente reintentaba solo y esperaba en silencio


async def test_sin_cupo_en_ningun_modelo_dice_cuando_vuelve(config, plataforma):
    dichos, _, _ = await _conversar(config, plataforma, ["429_diario", "429_diario"], ["hola"])
    assert any("se me acabó el cupo" in d and "2 horas" in d for d in dichos), dichos


async def test_respaldo_que_no_existe_no_apaga_el_cerebro(config, plataforma):
    dichos, pedidos, _ = await _conversar(
        config, plataforma, ["429_minuto", "404"], ["hola", "hola de nuevo"],
        respaldos=("llama-que-ya-no-existe", "openai/gpt-oss-20b"))
    assert "rechazó la conexión" not in " ".join(dichos)
    assert any("en qué te ayudo" in d for d in dichos), dichos


async def test_nube_colgada_avisa_a_tiempo(config, plataforma, monkeypatch):
    monkeypatch.setattr(CerebroResiliente, "TIEMPO_RESPUESTA", 1.0)
    dichos, _, segundos = await _conversar(config, plataforma, ["colgado", "colgado", "colgado"], ["hola"])
    assert any("tardó demasiado" in d for d in dichos), dichos
    assert segundos < 15


async def test_turno_sin_texto_vuelve_a_escuchar():
    """Si terminaste de hablar y no salió ningún pedido (ruido), Jarvis no se queda "pensando"."""
    from pipecat.frames.frames import UserStoppedSpeakingFrame
    from pipecat.pipeline.pipeline import Pipeline
    from pipecat.tests.utils import SleepFrame, run_test

    from jarvis.atajos import ProcesadorAtajos
    from jarvis.config import Config
    from jarvis.habilidades.fabrica import crear_registro
    from jarvis.plataforma.simulada import PlataformaSimulada
    from jarvis.voz.compuerta import OrdenJarvisFrame

    registro, _ = crear_registro(Config(), PlataformaSimulada())
    atajos = ProcesadorAtajos(registro)
    atajos.ESPERA_SIN_PEDIDO = 0.2
    _, arriba = await run_test(Pipeline([atajos]), frames_to_send=[UserStoppedSpeakingFrame(), SleepFrame(0.5)])
    assert any(isinstance(f, OrdenJarvisFrame) and f.accion == "escuchar" for f in arriba)
