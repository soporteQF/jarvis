"""El cerebro aguanta los límites del plan gratis, dice la verdad cuando falla y no se queda callado."""

import time

import httpx
import openai
import pytest
from pipecat.frames.frames import (
    ErrorFrame, FunctionCallsStartedFrame, LLMFullResponseEndFrame, LLMFullResponseStartFrame, TTSSpeakFrame,
)
from pipecat.processors.frame_processor import FrameDirection
from pipecat.tests.utils import run_test

from jarvis.atajos import AVISOS_ERROR, NuncaCallado, ProcesadorAtajos
from jarvis.cerebro.resiliente import CerebroResiliente, clasificar, espera_pedida
from jarvis.config import Config
from jarvis.habilidades import seleccion
from jarvis.habilidades.fabrica import crear_registro
from jarvis.habilidades.registro import Resultado
from jarvis.plataforma.simulada import PlataformaSimulada


def _error(clase, estado, mensaje, cabeceras=None):
    pedido = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    respuesta = httpx.Response(estado, request=pedido, headers=cabeceras or {})
    return clase(mensaje, response=respuesta, body=None)


def test_clasifica_cada_falla_por_lo_que_es():
    assert clasificar(_error(openai.RateLimitError, 429, "Rate limit reached for model")) == "limite"
    assert clasificar(_error(openai.APIStatusError, 413, "Request too large on tokens per minute")) == "limite"
    assert clasificar(_error(openai.BadRequestError, 400, "tool_use_failed: Failed to call a function")) == "herramienta"
    assert clasificar(_error(openai.AuthenticationError, 401, "Invalid API Key")) == "llave"
    assert clasificar(_error(openai.InternalServerError, 503, "Service Unavailable")) == "servidor"
    assert clasificar(openai.APIConnectionError(request=httpx.Request("POST", "https://x"))) == "conexion"
    assert clasificar(TimeoutError()) == "tiempo"
    assert espera_pedida(_error(openai.RateLimitError, 429, "x", {"retry-after": "1.5"})) == 1.5
    assert espera_pedida(_error(openai.RateLimitError, 429, "Please try again in 7.66s")) == 7.66


class LlamadaFalsa:
    """Simula la nube: falla con lo que se le pida y luego responde."""

    def __init__(self, fallas):
        self.fallas = list(fallas)
        self.modelos = []
        self.con_herramientas = []


async def _cerebro_con(fallas, monkeypatch, respaldos=("openai/gpt-oss-20b",)):
    from pipecat.services.openai import base_llm

    llamada = LlamadaFalsa(fallas)
    cerebro = CerebroResiliente(respaldos=list(respaldos), api_key="gsk_prueba", base_url="https://api.groq.com/openai/v1",
                                settings=CerebroResiliente.Settings(model="openai/gpt-oss-120b"))

    async def proceso_falso(self, context):
        params = self.build_chat_completion_params(type("P", (), {})()) if False else None
        modelo = self._modelo_actual(self._settings.model)
        llamada.modelos.append(modelo)
        llamada.con_herramientas.append(not self._sin_herramientas)
        if llamada.fallas:
            raise llamada.fallas.pop(0)

    monkeypatch.setattr(base_llm.BaseOpenAILLMService, "_process_context", proceso_falso)
    return cerebro, llamada


async def test_con_limite_pasa_a_otro_modelo_de_groq(monkeypatch):
    cerebro, llamada = await _cerebro_con([_error(openai.RateLimitError, 429, "Please try again in 30s")], monkeypatch)
    await cerebro._process_context(None)
    assert llamada.modelos == ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]
    assert cerebro._modelo_actual("openai/gpt-oss-120b") == "openai/gpt-oss-20b"  # se queda un rato con el respaldo


async def test_herramienta_mal_armada_reintenta_y_luego_responde_sin_herramientas(monkeypatch):
    falla = lambda: _error(openai.BadRequestError, 400, "tool_use_failed")  # noqa: E731
    cerebro, llamada = await _cerebro_con([falla(), falla()], monkeypatch)
    await cerebro._process_context(None)
    assert llamada.con_herramientas == [True, True, False]
    assert cerebro._sin_herramientas is False


async def test_sin_internet_reintenta_y_al_final_avisa(monkeypatch):
    conexion = lambda: openai.APIConnectionError(request=httpx.Request("POST", "https://x"))  # noqa: E731
    cerebro, llamada = await _cerebro_con([conexion(), conexion(), conexion()], monkeypatch)
    monkeypatch.setattr("asyncio.sleep", _sin_espera)
    with pytest.raises(openai.APIConnectionError):
        await cerebro._process_context(None)
    assert len(llamada.modelos) == 3


async def _sin_espera(*_a, **_k):
    return None


async def test_un_400_cualquiera_no_apaga_el_cerebro(monkeypatch):
    cerebro = CerebroResiliente(respaldos=[], api_key="gsk_prueba", base_url="https://api.groq.com/openai/v1",
                                settings=CerebroResiliente.Settings(model="openai/gpt-oss-120b"))
    vistos = []

    async def push_error_base(self, error_msg, exception=None, fatal=False, category=None, force_treat_as_permanent=False):
        vistos.append(category)

    from pipecat.processors.frame_processor import FrameProcessor

    monkeypatch.setattr(FrameProcessor, "push_error", push_error_base)
    await cerebro.push_error("x", exception=_error(openai.BadRequestError, 400, "tool_use_failed"))
    await cerebro.push_error("x", exception=_error(openai.AuthenticationError, 401, "Invalid API Key"))
    assert not vistos[0].is_permanent and vistos[1].is_permanent


def _registro():
    registro, _ = crear_registro(Config(), PlataformaSimulada())
    return registro


async def test_si_la_accion_se_hizo_y_falla_la_frase_lo_confirma():
    registro = _registro()
    registro.ultimo_hecho = (time.monotonic(), "luces", Resultado("Prendí las luces de la sala."))
    abajo, _ = await run_test(ProcesadorAtajos(registro), frames_to_send=[ErrorFrame(error="Rate limit reached")],
                              frames_to_send_direction=FrameDirection.UPSTREAM, expected_up_frames=[ErrorFrame])
    textos = [f.text for f in abajo if isinstance(f, TTSSpeakFrame)]
    assert textos == ["Prendí las luces de la sala."]


async def test_limite_lo_dice_tal_cual_y_no_culpa_al_internet():
    abajo, _ = await run_test(ProcesadorAtajos(_registro()), frames_to_send=[ErrorFrame(error="429 Rate limit reached")],
                              frames_to_send_direction=FrameDirection.UPSTREAM, expected_up_frames=[ErrorFrame])
    assert [f.text for f in abajo if isinstance(f, TTSSpeakFrame)] == [AVISOS_ERROR["limite"]]


async def test_si_la_ia_no_dice_nada_despues_de_la_herramienta_lo_dice_jarvis():
    registro = _registro()
    registro.ultimo_hecho = (time.monotonic() + 60, "luces", Resultado("Apagué todas las luces."))
    frames = [LLMFullResponseStartFrame(), FunctionCallsStartedFrame(function_calls=[]), LLMFullResponseEndFrame(),
              LLMFullResponseStartFrame(), LLMFullResponseEndFrame()]
    abajo, _ = await run_test(NuncaCallado(registro), frames_to_send=frames, expected_down_frames=None)
    textos = [f.text for f in abajo if isinstance(f, TTSSpeakFrame)]
    assert textos == ["Apagué todas las luces."]


async def test_si_la_ia_si_hablo_no_repite_nada():
    from pipecat.frames.frames import LLMTextFrame

    registro = _registro()
    registro.ultimo_hecho = (time.monotonic() + 60, "luces", Resultado("Apagué todas las luces."))
    frames = [LLMFullResponseStartFrame(), FunctionCallsStartedFrame(function_calls=[]), LLMFullResponseEndFrame(),
              LLMFullResponseStartFrame(), LLMTextFrame("Listo, apagadas."), LLMFullResponseEndFrame()]
    abajo, _ = await run_test(NuncaCallado(registro), frames_to_send=frames, expected_down_frames=None)
    assert not any(isinstance(f, TTSSpeakFrame) for f in abajo)


def test_manda_solo_las_herramientas_que_tocan():
    registro = _registro()
    luces = seleccion.elegir(registro, [{"role": "user", "content": "Prende las luces de la sala"}])
    assert "luces" in luces and "abrir_app" in luces and "poner_alarma" not in luces and "hacer_clic" not in luces
    alarma = seleccion.elegir(registro, [{"role": "user", "content": "ponme una alarma a las 6"}])
    assert "poner_alarma" in alarma and "luces" not in alarma
    usada = seleccion.elegir(registro, [
        {"role": "assistant", "tool_calls": [{"function": {"name": "hacer_clic", "arguments": "{}"}}]},
        {"role": "user", "content": "otra vez"},
    ])
    assert "hacer_clic" in usada
    todos = {n for n in registro.nombres() if registro[n].para_ia}
    assert len(luces) < len(todos) / 2
