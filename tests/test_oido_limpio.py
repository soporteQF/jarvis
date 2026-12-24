"""Que Jarvis oiga tus frases completas y limpias: sin audio viejo ni el eco de su voz
al inicio, sin ruido convertido en letras sueltas, y con la grabación disponible para
escucharla en la ventana."""

import asyncio
import os

import numpy as np
import pytest
from conftest import MODELOS
from pipecat.frames.frames import BotStartedSpeakingFrame, BotStoppedSpeakingFrame, TranscriptionFrame
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair, LLMUserAggregatorParams
from pipecat.tests.utils import SleepFrame, run_test

from jarvis.voz.filtro import es_ruido

hay_kokoro = (MODELOS / "kokoro" / "kokoro-v1.0.onnx").exists()
con_red = os.environ.get("JARVIS_PRUEBAS_RED") == "1"


@pytest.mark.parametrize("texto", ["Q", "q.", "...", "Gracias por ver el video.", "Subtítulos realizados por la comunidad de Amara.org",
                                   "[Música]", "¡Suscríbete!", " ", "Eh..."[:1]])
def test_ruido_se_ignora(texto):
    assert es_ruido(texto)


@pytest.mark.parametrize("texto", ["Sí", "No.", "Hola, ¿quién eres?", "Gracias, Jarvis", "Abre Spotify", "ok"])
def test_frases_de_verdad_pasan(texto):
    assert not es_ruido(texto)


def test_grabaciones_en_memoria():
    from jarvis.app.bus import Grabaciones

    g = Grabaciones(maximo=2)
    bajo = (np.sin(np.linspace(0, 300, 16000)) * 300).astype(np.int16).tobytes()
    info = g.guardar(bajo, 16000)
    assert info["segundos"] == 1.0 and info["voz_db"] < -35 and info["saturado"] == 0
    assert g.leer(info["id"])[:4] == b"RIFF"
    saturado = np.full(16000, 32767, np.int16).tobytes()
    assert g.guardar(saturado, 16000)["saturado"] == 1.0
    g.guardar(bajo, 16000)
    assert g.leer(info["id"]) is None  # solo guarda las últimas


class Det:
    def procesar(self, pcm):
        from jarvis.voz.palabra_clave import Deteccion

        return Deteccion(0.0, False)

    def reiniciar(self):
        pass


def _armar(oido, mirar=None):
    from pipecat.audio.vad.silero import SileroVADAnalyzer
    from pipecat.pipeline.pipeline import Pipeline

    from jarvis.asistente import PARAMETROS_VAD
    from jarvis.voz.compuerta import CompuertaActivacion
    from jarvis.voz.filtro import FiltroOido

    usuario, _ = LLMContextAggregatorPair(
        LLMContext(), user_params=LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer(params=PARAMETROS_VAD))
    )
    return Pipeline([CompuertaActivacion(Det(), despierto_al_iniciar=True, interrupcion="palabra"), oido,
                     FiltroOido(), *([mirar] if mirar else []), usuario])


def _frames(audio):
    from test_tuberia import frames_de

    return frames_de(audio)


@pytest.mark.skipif(not hay_kokoro, reason="falta Kokoro")
async def test_el_inicio_de_la_frase_no_trae_audio_viejo_ni_eco():
    from test_tuberia import OidoFalso
    from test_voz import kokoro_es

    segmentos = []

    class Oido(OidoFalso):
        async def run_stt(self, audio):
            segmentos.append(np.frombuffer(audio[44:] if audio[:4] == b"RIFF" else audio, np.int16))
            yield TranscriptionFrame("frase", "", "")

    primera = await asyncio.to_thread(kokoro_es, "Abre Spotify.")
    segunda = await asyncio.to_thread(kokoro_es, "Hola, ¿quién eres?")
    silencio = np.zeros(16000, np.int16)
    eco = (np.random.default_rng(1).normal(0, 6000, 16000)).astype(np.int16)  # su voz en los parlantes
    frames = (_frames(np.concatenate([silencio[:8000], primera, silencio[:4000]]))
              + [BotStartedSpeakingFrame()] + _frames(eco) + [BotStoppedSpeakingFrame()]
              + _frames(np.concatenate([eco[:3200], segunda, silencio, silencio])) + [SleepFrame(0.5)])
    await run_test(_armar(Oido("x")), frames_to_send=frames)
    assert len(segmentos) == 2, f"{len(segmentos)} segmentos"
    seg = segmentos[1].astype(np.float32)
    # Antes de que empiece la segunda frase no debe haber ni la primera ni el eco.
    inicio = int(np.argmax(np.correlate(seg, segunda.astype(np.float32), mode="valid")))
    antes = seg[:inicio]
    assert len(antes) > 1600, "falta el margen antes de la voz"
    assert np.sqrt(np.mean(antes**2)) < 50, "el inicio trae audio viejo o eco"


@pytest.mark.skipif(not con_red, reason="necesita internet (JARVIS_PRUEBAS_RED=1) para Whisper")
@pytest.mark.parametrize("bajito", [False, True])
async def test_whisper_entiende_frases_completas(config, bajito):
    from test_voz import voz_de_prueba

    from jarvis.voz.fabrica import crear_oido

    config.oido.modelo = "small"
    config.oido.motor = "whisper"
    oido = crear_oido(config)
    textos = []

    class Mirar(__import__("pipecat.processors.frame_processor", fromlist=["FrameProcessor"]).FrameProcessor):
        async def process_frame(self, frame, direction):
            await super().process_frame(frame, direction)
            if isinstance(frame, TranscriptionFrame):
                textos.append(frame.text)
            await self.push_frame(frame, direction)

    tuberia = _armar(oido, Mirar())
    silencio = np.zeros(16000, np.int16)
    frases = ["Hola, ¿quién eres?", "Abre el proyecto Nebula en Visual Studio Code."]
    audio = []
    for f in frases:
        voz = (await asyncio.to_thread(voz_de_prueba, f)).astype(np.float32)
        if bajito:  # micrófono de laptop lejos
            voz *= 0.06
        audio += [voz.astype(np.int16), silencio, silencio]
    frames = [SleepFrame(0.1)] + _frames(np.concatenate([silencio, *audio])) + [SleepFrame(15)]
    await run_test(tuberia, frames_to_send=frames)
    from jarvis.texto import normalizar

    junto = normalizar(" ".join(textos))
    assert "hola" in junto and "quien eres" in junto, textos
    assert "proyecto" in junto and "visual studio" in junto, textos
