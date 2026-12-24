"""El diagnóstico junta qué oyó, qué hizo, los errores y los tiempos de cada turno, sin llaves."""

from pipecat.frames.frames import (
    BotStoppedSpeakingFrame, ErrorFrame, FunctionCallFromLLM, FunctionCallsStartedFrame, LLMTextFrame,
    TranscriptionFrame,
)
from pipecat.observers.base_observer import FramePushed
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from jarvis.diagnostico import Diagnostico, ObservadorDiagnostico


async def _pasa(obs, frame):
    p = FrameProcessor()
    await obs.on_push_frame(FramePushed(source=p, destination=p, frame=frame, direction=FrameDirection.DOWNSTREAM,
                                        timestamp=0))


async def test_un_turno_queda_anotado_y_se_puede_copiar(tmp_path):
    d = Diagnostico(tmp_path / "diag.jsonl")
    obs = ObservadorDiagnostico(d)
    await _pasa(obs, TranscriptionFrame("abre spotify", "", "0"))
    await _pasa(obs, FunctionCallsStartedFrame(function_calls=[FunctionCallFromLLM(
        function_name="abrir_app", tool_call_id="1", arguments={}, context=None)]))
    await _pasa(obs, ErrorFrame(error="Rate limit con llave gsk_abcdefghijklmnop123"))
    d.nuevo_cupo({"x-ratelimit-remaining-requests": "37", "x-ratelimit-remaining-tokens": "5200"})
    d.tiempos({"oído": 0.4, "cerebro": 0.6, "total": 1.5})
    await _pasa(obs, LLMTextFrame("Abriendo "))
    await _pasa(obs, LLMTextFrame("Spotify."))
    await _pasa(obs, BotStoppedSpeakingFrame())

    texto = Diagnostico(tmp_path / "diag.jsonl").texto()  # se lee del archivo, como tras reiniciar
    assert "oyó: abre spotify" in texto
    assert "herramientas: abrir_app" in texto
    assert "dijo: Abriendo Spotify." in texto
    assert "remaining-requests 37" in texto
    assert "total 1.5s" in texto
    assert "gsk_" not in texto and "[llave oculta]" in texto
