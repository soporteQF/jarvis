"""La tubería de voz completa con audio real (sin micrófono): "Hey Jarvis" + un
pedido hablado entran como audio y sale la acción ejecutada y la respuesta hablada.

Con un oído falso corre en cualquier lado; con Whisper de verdad corre en
GitHub Actions (JARVIS_PRUEBAS_RED=1)."""

import asyncio
import os

import numpy as np
import pytest
from conftest import MODELOS, leer_wav, requiere_modelos
from pipecat.frames.frames import InputAudioRawFrame, TranscriptionFrame, TTSSpeakFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.services.stt_service import SegmentedSTTService
from pipecat.tests.utils import SleepFrame, run_test
from pipecat.utils.time import time_now_iso8601

hay_kokoro = (MODELOS / "kokoro" / "kokoro-v1.0.onnx").exists()
con_red = os.environ.get("JARVIS_PRUEBAS_RED") == "1"


class OidoFalso(SegmentedSTTService):
    """Transcribe cualquier voz como la frase dada (para probar sin Whisper)."""

    def __init__(self, frase: str, **kwargs):
        from pipecat.services.settings import STTSettings

        super().__init__(settings=STTSettings(model=None, language=None), **kwargs)
        self.frase = frase
        self.segmentos = 0
        self.segundos = 0.0

    async def run_stt(self, audio: bytes):
        self.segmentos += 1
        self.segundos += len(audio) / 2 / 16000
        yield TranscriptionFrame(self.frase, "", time_now_iso8601())


def armar(config, plataforma, oido):
    from pipecat.audio.vad.silero import SileroVADAnalyzer
    from pipecat.processors.aggregators.llm_context import LLMContext
    from pipecat.processors.aggregators.llm_response_universal import (
        LLMContextAggregatorPair,
        LLMUserAggregatorParams,
    )

    from jarvis.atajos import ProcesadorAtajos
    from jarvis.habilidades.fabrica import crear_registro
    from jarvis.voz.compuerta import CompuertaActivacion
    from jarvis.voz.palabra_clave import DetectorPalabraClave

    registro, _ = crear_registro(config, plataforma)
    compuerta = CompuertaActivacion(DetectorPalabraClave(MODELOS / "palabra"))
    usuario, _ = LLMContextAggregatorPair(
        LLMContext(), user_params=LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer())
    )
    return compuerta, Pipeline([compuerta, oido, usuario, ProcesadorAtajos(registro)])


def frames_de(audio: np.ndarray, tiempo_real: bool = True):
    """Trozos de 20 ms; en tiempo real, como llegan del micrófono."""
    n = 320
    frames = []
    for i in range(0, len(audio) - n + 1, n):
        frames.append(InputAudioRawFrame(audio=audio[i : i + n].tobytes(), sample_rate=16000, num_channels=1))
        if tiempo_real:
            frames.append(SleepFrame(0.02))
    return frames


def pedido_hablado() -> np.ndarray:
    from test_voz import voz_de_prueba

    return voz_de_prueba("Abre Spotify, por favor.")


async def _correr(config, plataforma, oido, espera: float = 3.0):
    compuerta, tuberia = armar(config, plataforma, oido)
    silencio = np.zeros(16000, np.int16)
    audio = np.concatenate([silencio, leer_wav("hey_jarvis.wav"), silencio[:6400], await asyncio.to_thread(pedido_hablado)])
    frames = frames_de(audio) + [SleepFrame(0.05)] + frames_de(np.zeros(16000 * 3, np.int16)) + [SleepFrame(espera)]
    abajo, _ = await run_test(tuberia, frames_to_send=frames)
    return compuerta, [f for f in abajo if isinstance(f, TTSSpeakFrame)]


@requiere_modelos
@pytest.mark.skipif(not hay_kokoro, reason="falta Kokoro para generar la voz de prueba")
async def test_hey_jarvis_y_pedido_con_oido_falso(config, plataforma):
    oido = OidoFalso("Abre Spotify, por favor.")
    compuerta, dichos = await _correr(config, plataforma, oido)
    assert oido.segmentos >= 1, "la voz no llegó al oído"
    assert oido.segundos > 0.8, f"al oído llegaron solo {oido.segundos:.2f} s de voz"
    assert ("abrir_app", "Spotify") in plataforma.acciones
    assert dichos and dichos[0].text == "Abriendo Spotify."


@requiere_modelos
@pytest.mark.skipif(not (con_red and hay_kokoro), reason="necesita internet y Kokoro")
async def test_hey_jarvis_y_pedido_con_whisper(config, plataforma):
    from jarvis.voz.fabrica import crear_oido

    config.oido.modelo = "small"
    _, dichos = await _correr(config, plataforma, crear_oido(config), espera=20)
    assert ("abrir_app", "Spotify") in plataforma.acciones, [d.text for d in dichos]


@requiere_modelos
@pytest.mark.skipif(not hay_kokoro, reason="falta Kokoro")
async def test_sin_hey_jarvis_no_escucha(config, plataforma):
    oido = OidoFalso("Abre Spotify, por favor.")
    compuerta, tuberia = armar(config, plataforma, oido)
    audio = np.concatenate([np.zeros(16000, np.int16), await asyncio.to_thread(pedido_hablado), np.zeros(16000 * 2, np.int16)])
    await run_test(tuberia, frames_to_send=frames_de(audio) + [SleepFrame(2)])
    assert oido.segmentos == 0 and not plataforma.acciones
