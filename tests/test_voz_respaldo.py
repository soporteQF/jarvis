"""Si la voz de Edge falla a mitad de la conversación, la frase igual suena con la voz local."""

import numpy as np
import pytest
from conftest import MODELOS
from pipecat.frames.frames import ErrorFrame, TTSAudioRawFrame, TTSSpeakFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.tests.utils import run_test

from jarvis.voz import voz_edge
from jarvis.voz.voz_edge import EdgeTTSService, respaldo_kokoro


class EdgeCaido:
    def __init__(self, *a, **k):
        pass

    def stream(self):
        async def gen():
            raise ConnectionError("403 Invalid response status")
            yield  # nunca llega
        return gen()


async def _decir(voz, texto="Abriendo Spotify."):
    abajo, arriba = await run_test(Pipeline([voz]), frames_to_send=[TTSSpeakFrame(texto)], expected_down_frames=None)
    return abajo, arriba


async def test_edge_caido_usa_la_voz_de_respaldo(monkeypatch):
    import edge_tts

    monkeypatch.setattr(edge_tts, "Communicate", EdgeCaido)
    pedidos = []

    def respaldo(texto):
        pedidos.append(texto)
        return np.zeros(24000, np.int16).tobytes()

    voz = EdgeTTSService(respaldo=respaldo)
    abajo, _ = await _decir(voz)
    assert pedidos == ["Abriendo Spotify."]
    assert sum(len(f.audio) for f in abajo if isinstance(f, TTSAudioRawFrame)) >= 24000 * 2 - 10


async def test_edge_caido_sin_respaldo_avisa_el_error(monkeypatch):
    import edge_tts

    monkeypatch.setattr(edge_tts, "Communicate", EdgeCaido)
    abajo, arriba = await _decir(EdgeTTSService())
    assert not [f for f in abajo if isinstance(f, TTSAudioRawFrame)]
    assert any(isinstance(f, ErrorFrame) for f in abajo + arriba)


@pytest.mark.skipif(not (MODELOS / "kokoro" / "kokoro-v1.0.onnx").exists(), reason="falta Kokoro")
def test_respaldo_kokoro_habla_en_espanol():
    decir = respaldo_kokoro(str(MODELOS / "kokoro" / "kokoro-v1.0.onnx"), str(MODELOS / "kokoro" / "voices-v1.0.bin"))
    audio = np.frombuffer(decir("Listo, ya está."), np.int16)
    assert len(audio) > voz_edge.TASA * 0.5 and np.abs(audio).max() > 1000
