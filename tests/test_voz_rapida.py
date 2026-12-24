"""La voz empieza a sonar con el primer pedazo de MP3 y no cambia el audio final."""

import numpy as np
import pytest

lameenc = pytest.importorskip("lameenc")


def _mp3_de_prueba(segundos: float = 2.0) -> bytes:
    t = np.arange(int(24000 * segundos)) / 24000
    pcm = (np.sin(2 * np.pi * 220 * t) * 0.3 * 32767).astype(np.int16)
    enc = lameenc.Encoder()
    enc.set_bit_rate(48)
    enc.set_in_sample_rate(24000)
    enc.set_channels(1)
    enc.set_quality(5)
    return bytes(enc.encode(pcm.tobytes()) + enc.flush())


def test_decodifica_a_medida_que_llega():
    from jarvis.voz.voz_edge import DecodificadorProgresivo, decodificar_mp3

    mp3 = _mp3_de_prueba()
    completo = decodificar_mp3(mp3)
    d = DecodificadorProgresivo()
    salida = bytearray()
    primero_en = None
    for i in range(0, len(mp3), 1500):  # trozos como los que manda Edge
        nuevo = d.agregar(mp3[i : i + 1500])
        if nuevo and primero_en is None:
            primero_en = i + 1500
        salida.extend(nuevo)
    salida.extend(d.terminar())
    assert primero_en is not None and primero_en < len(mp3) / 3  # empezó a sonar pronto
    assert bytes(salida) == completo  # y el audio final es idéntico


async def test_frases_repetidas_salen_al_instante(monkeypatch):
    from pipecat.frames.frames import TTSAudioRawFrame, TTSSpeakFrame
    from pipecat.tests.utils import run_test

    from jarvis.voz import voz_edge

    mp3 = _mp3_de_prueba(1.0)
    llamadas = []

    class EdgeFalso:
        def __init__(self, texto, voz, rate="+0%"):
            llamadas.append(texto)

        async def stream(self):
            for i in range(0, len(mp3), 2000):
                yield {"type": "audio", "data": mp3[i : i + 2000]}

    import edge_tts

    monkeypatch.setattr(edge_tts, "Communicate", EdgeFalso)
    tts = voz_edge.EdgeTTSService()
    abajo, _ = await run_test(tts, frames_to_send=[TTSSpeakFrame("Abriendo Spotify."), TTSSpeakFrame("Abriendo Spotify.")])
    audio = [f for f in abajo if isinstance(f, TTSAudioRawFrame)]
    assert audio and llamadas == ["Abriendo Spotify."]  # la segunda vez no fue a internet
