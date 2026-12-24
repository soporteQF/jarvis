import numpy as np
from conftest import MODELOS, leer_wav, requiere_modelos
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    InputAudioRawFrame,
    InterruptionFrame,
)
from pipecat.tests.utils import run_test

from jarvis.voz.compuerta import CompuertaActivacion, Estado, OrdenJarvisFrame


def trozos(audio: np.ndarray, n: int = 320):
    return [InputAudioRawFrame(audio=audio[i : i + n].tobytes(), sample_rate=16000, num_channels=1)
            for i in range(0, len(audio) - n + 1, n)]


class DetectorFalso:
    """Se 'activa' cuando el audio tiene volumen alto."""

    def procesar(self, pcm):
        from jarvis.voz.palabra_clave import Deteccion

        fuerte = np.abs(np.frombuffer(pcm, dtype=np.int16)).max() > 10000
        return Deteccion(1.0 if fuerte else 0.0, fuerte)

    def reiniciar(self):
        pass


async def test_dormido_no_deja_pasar_nada():
    compuerta = CompuertaActivacion(DetectorFalso())
    abajo, _ = await run_test(compuerta, frames_to_send=trozos(np.zeros(3200, np.int16)), expected_down_frames=[])
    assert compuerta.estado == Estado.DORMIDO


async def test_despierta_y_deja_pasar_el_audio():
    estados = []
    compuerta = CompuertaActivacion(DetectorFalso(), al_cambiar=estados.append)
    audio = np.concatenate([np.full(320, 20000, np.int16), np.zeros(320 * 5, np.int16)])
    abajo, _ = await run_test(compuerta, frames_to_send=trozos(audio))
    audios = [f for f in abajo if isinstance(f, InputAudioRawFrame)]
    assert not any(audios[0].audio)  # primero un silencio que limpia la memoria del oído
    assert len(audios) == 6
    assert Estado.ESCUCHANDO in estados


async def test_vuelve_a_dormir_tras_el_silencio():
    t = [0.0]
    compuerta = CompuertaActivacion(DetectorFalso(), segundos_conversacion=8, reloj=lambda: t[0],
                                    despierto_al_iniciar=True)

    frames = trozos(np.zeros(640, np.int16))
    await run_test(compuerta, frames_to_send=frames[:1])
    t[0] = 9.0
    await run_test(compuerta, frames_to_send=frames[1:])
    assert compuerta.estado == Estado.DORMIDO


async def test_mientras_habla_no_pasa_el_microfono_y_se_interrumpe_con_la_palabra():
    compuerta = CompuertaActivacion(DetectorFalso(), despierto_al_iniciar=True, interrupcion="palabra")
    silencio = trozos(np.zeros(640, np.int16))
    fuerte = trozos(np.full(320, 20000, np.int16))
    abajo, arriba = await run_test(
        compuerta,
        frames_to_send=[BotStartedSpeakingFrame(), *silencio, *fuerte, *silencio],
    )
    audio = [f for f in abajo if isinstance(f, InputAudioRawFrame)]
    assert len(audio) == 2  # solo el silencio después de la interrupción
    assert any(isinstance(f, InterruptionFrame) for f in abajo)


async def test_orden_dormir():
    compuerta = CompuertaActivacion(DetectorFalso(), despierto_al_iniciar=True)
    await run_test(compuerta, frames_to_send=[OrdenJarvisFrame(accion="dormir")])
    assert compuerta.estado == Estado.DORMIDO


@requiere_modelos
async def test_con_el_detector_real():
    from jarvis.voz.palabra_clave import DetectorPalabraClave

    compuerta = CompuertaActivacion(DetectorPalabraClave(MODELOS / "palabra"))
    audio = np.concatenate([np.zeros(8000, np.int16), leer_wav("hey_jarvis.wav"), np.zeros(16000, np.int16)])
    abajo, _ = await run_test(compuerta, frames_to_send=trozos(audio, 512))
    pasaron = [f for f in abajo if isinstance(f, InputAudioRawFrame)]
    assert compuerta.estado == Estado.ESCUCHANDO
    assert 0 < len(pasaron) < len(audio) // 512  # solo lo que vino después de "Hey Jarvis"


async def test_ordenes_de_la_ventana_silenciar_y_pensar():
    from jarvis.voz.compuerta import OrdenJarvisFrame

    compuerta = CompuertaActivacion(DetectorFalso(), despierto_al_iniciar=True)
    fuerte = np.full(320, 20000, np.int16)
    envio = [OrdenJarvisFrame(accion="silenciar"), *trozos(fuerte)]
    abajo, _ = await run_test(compuerta, frames_to_send=envio)
    assert compuerta.silenciado and not [f for f in abajo if isinstance(f, InputAudioRawFrame)]

    compuerta = CompuertaActivacion(DetectorFalso())
    envio = [OrdenJarvisFrame(accion="silenciar"), OrdenJarvisFrame(accion="activar_microfono"),
             OrdenJarvisFrame(accion="pensar")]
    await run_test(compuerta, frames_to_send=envio)
    assert not compuerta.silenciado and compuerta.estado == Estado.PENSANDO


async def test_orden_callar_interrumpe_si_esta_hablando():
    from jarvis.voz.compuerta import OrdenJarvisFrame

    compuerta = CompuertaActivacion(DetectorFalso(), despierto_al_iniciar=True)
    _, arriba = await run_test(
        compuerta, frames_to_send=[BotStartedSpeakingFrame(), OrdenJarvisFrame(accion="callar")],
    )
    assert compuerta.estado != Estado.HABLANDO


async def test_tras_hablar_limpia_el_oido_y_tapa_el_eco():
    t = [0.0]
    compuerta = CompuertaActivacion(DetectorFalso(), despierto_al_iniciar=True, interrupcion="palabra",
                                    reloj=lambda: t[0])
    voz = trozos(np.full(320 * 3, 5000, np.int16))
    abajo, _ = await run_test(compuerta, frames_to_send=[BotStartedSpeakingFrame(), BotStoppedSpeakingFrame(), *voz])
    audios = [f for f in abajo if isinstance(f, InputAudioRawFrame)]
    assert len(audios[0].audio) == 32000 and not any(audios[0].audio)  # 1 s de silencio
    assert all(not any(f.audio) for f in audios[1:])  # la cola del eco pasa como silencio
    t[0] = 1.0
    abajo, _ = await run_test(compuerta, frames_to_send=voz)
    assert any(f.audio for f in abajo if isinstance(f, InputAudioRawFrame))
