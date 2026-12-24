"""La voz y el oído de verdad. Algunas pruebas necesitan modelos o internet:
corren completas en GitHub Actions (Windows) y se saltan donde no se puede."""

import asyncio
import os

import numpy as np
import pytest
from conftest import MODELOS

hay_kokoro = (MODELOS / "kokoro" / "kokoro-v1.0.onnx").exists()
con_red = os.environ.get("JARVIS_PRUEBAS_RED") == "1"


def _a_16k(muestras: np.ndarray, tasa: int) -> np.ndarray:
    n = int(len(muestras) * 16000 / tasa)
    remuestreado = np.interp(np.linspace(0, len(muestras) - 1, n), np.arange(len(muestras)), muestras)
    return (np.clip(remuestreado, -1, 1) * 32767).astype(np.int16)


def kokoro_es(texto: str) -> np.ndarray:
    """Habla en español con Kokoro y devuelve PCM 16 kHz."""
    from kokoro_onnx import Kokoro

    k = Kokoro(str(MODELOS / "kokoro" / "kokoro-v1.0.onnx"), str(MODELOS / "kokoro" / "voices-v1.0.bin"))
    muestras, tasa = k.create(texto, voice="em_alex", lang="es", speed=1.0)
    return _a_16k(muestras, tasa)


def voz_de_prueba(texto: str) -> np.ndarray:
    """Una voz peruana natural (Edge, Camila) si hay internet; si no, Kokoro."""
    if con_red:
        import asyncio

        from jarvis.voz.voz_edge import sintetizar

        pcm = asyncio.run(sintetizar(texto, "es-PE-CamilaNeural"))
        return _a_16k(np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768, 24000)
    return kokoro_es(texto)


@pytest.mark.skipif(not hay_kokoro, reason="falta Kokoro: jarvis descargar")
async def test_voz_local_kokoro_en_espanol(config):
    from pipecat.frames.frames import TTSAudioRawFrame, TTSSpeakFrame
    from pipecat.tests.utils import run_test

    from jarvis.voz.fabrica import crear_voz

    config.voz.motor = "kokoro"
    voz = await crear_voz(config, probar=False)
    abajo, _ = await run_test(voz, frames_to_send=[TTSSpeakFrame("Hola Ana, abriendo Spotify.")])
    audio = b"".join(f.audio for f in abajo if isinstance(f, TTSAudioRawFrame))
    assert len(audio) / 2 / 24000 > 1.0  # más de un segundo de voz


@pytest.mark.skipif(not con_red, reason="necesita internet (JARVIS_PRUEBAS_RED=1)")
async def test_voz_peruana_de_edge():
    from jarvis.voz.voz_edge import sintetizar

    audio = await sintetizar("Buenas tardes, Ana. Jarvis en línea.", "es-PE-AlexNeural")
    assert len(audio) / 2 / 24000 > 1.0


@pytest.mark.skipif(not (con_red and hay_kokoro), reason="necesita internet y Kokoro")
async def test_de_la_voz_a_la_accion(config, plataforma):
    """Una voz dice un pedido -> Whisper lo entiende -> el enrutador lo ejecuta."""
    from jarvis.enrutador import interpretar
    from jarvis.habilidades.fabrica import crear_registro
    from jarvis.voz.fabrica import crear_oido

    config.oido.modelo = "small"  # el que usarás en tu laptop
    oido = crear_oido(config)
    registro, _ = crear_registro(config, plataforma)
    for frase, esperado in [
        ("Abre la calculadora.", ("abrir", "calc.exe")),
        ("Sube el volumen.", ("volumen", 60)),
        ("¿Qué hora es en Nueva York?", None),
    ]:
        audio = (await asyncio.to_thread(voz_de_prueba, frase)).tobytes()
        textos = [f.text async for f in oido.run_stt(audio) if hasattr(f, "text")]
        dicho = " ".join(textos)
        intencion = interpretar(dicho)
        assert intencion is not None, f"Whisper entendió {dicho!r}"
        resultado = await registro.ejecutar(intencion.habilidad, **intencion.argumentos)
        if esperado is None:
            assert intencion.habilidad == "hora" and resultado.ok, dicho
        else:
            assert esperado in plataforma.acciones, (dicho, plataforma.acciones)


@pytest.mark.skipif(not con_red, reason="necesita internet (JARVIS_PRUEBAS_RED=1) para Whisper base")
@pytest.mark.parametrize("frase, pedido", [("Oye Jarvis, abre Spotify.", "spotify"),
                                           ("Jarvis, ¿qué hora es?", "hora"),
                                           ("Hey Jarvis, sube el volumen.", "volumen")])
def test_despertador_real_entiende_jarvis_en_espanol(frase, pedido):
    import time

    from jarvis.voz.despertador import crear_despertador

    d = crear_despertador("base")
    silencio = np.zeros(8000, np.int16)
    audio = np.concatenate([silencio, voz_de_prueba(frase), silencio, silencio])
    d.procesar(audio.tobytes())
    fin = time.time() + 30
    resultado = None
    while resultado is None and time.time() < fin:
        resultado = d.tomar()
        time.sleep(0.05)
    assert resultado is not None and resultado[0], "no oyó Jarvis"
    assert pedido in resultado[1]
