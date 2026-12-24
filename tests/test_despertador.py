"""El despertador por transcripción: "Jarvis" dicho en español también despierta."""

import time

import numpy as np
import pytest
from pipecat.frames.frames import InputAudioRawFrame, LLMMessagesAppendFrame
from pipecat.tests.utils import SleepFrame, run_test

from jarvis.voz.compuerta import CompuertaActivacion, Estado
from jarvis.voz.despertador import DespertadorPorVoz, buscar_palabra
from jarvis.voz.palabra_clave import Deteccion


@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("Oye Jarvis", (True, "")),
        ("Hey, Yarvis, abre Spotify.", (True, "abre spotify")),
        ("harvis sube el volumen", (True, "sube el volumen")),
        ("Jarbis.", (True, "")),
        ("Ok Jarvis, ¿qué hora es?", (True, "que hora es")),
        ("Vamos a comer arvejas", (False, "")),
        ("El servicio está lento", (False, "")),
    ],
)
def test_buscar_palabra(texto, esperado):
    assert buscar_palabra(texto) == esperado


def voz(segundos: float) -> bytes:
    return (np.full(int(16000 * segundos), 9000, np.int16)).tobytes()


def silencio(segundos: float) -> bytes:
    return np.zeros(int(16000 * segundos), np.int16).tobytes()


def confianza(trozo: bytes) -> float:
    return 1.0 if np.abs(np.frombuffer(trozo, np.int16)).max() > 1000 else 0.0


def esperar(d: DespertadorPorVoz, segundos: float = 2.0):
    fin = time.time() + segundos
    while time.time() < fin:
        r = d.tomar()
        if r is not None:
            return r
        time.sleep(0.01)
    return None


def test_transcribe_frases_cortas_y_encuentra_jarvis():
    oidos = []

    def transcribir(audio):
        oidos.append(len(audio))
        return "Oye Jarvis, abre Spotify"

    d = DespertadorPorVoz(transcribir, confianza)
    d.procesar(silencio(0.5) + voz(1.0) + silencio(0.6))
    assert esperar(d) == (True, "abre spotify")
    assert len(oidos) == 1
    assert oidos[0] >= 1.0 * 16000 * 2  # incluye toda la frase


def test_ignora_charla_larga_y_ruidos_cortos():
    llamadas = []
    d = DespertadorPorVoz(lambda a: llamadas.append(a) or "Jarvis", confianza)
    d.procesar(voz(7.0) + silencio(0.6))  # alguien habla largo: no es para Jarvis
    d.procesar(voz(0.1) + silencio(0.6))  # un golpe: muy corto
    time.sleep(0.1)
    assert d.tomar() is None
    assert llamadas == []


def test_frase_sin_jarvis_no_despierta():
    d = DespertadorPorVoz(lambda a: "qué rico está el café", confianza)
    d.procesar(voz(1.0) + silencio(0.6))
    time.sleep(0.2)
    assert d.tomar() is None


class DetectorSordo:
    """El modelo inglés no reconoce la pronunciación española."""

    def procesar(self, pcm):
        return Deteccion(0.2, False)

    def reiniciar(self):
        pass


def frames(pcm: bytes, n: int = 640):
    return [InputAudioRawFrame(audio=pcm[i : i + n], sample_rate=16000, num_channels=1)
            for i in range(0, len(pcm), n)]


async def test_dormido_despierta_por_transcripcion_y_atiende_el_pedido():
    pedidos, casis = [], []
    d = DespertadorPorVoz(lambda a: "Oye Jarvis, abre Spotify", confianza)
    compuerta = CompuertaActivacion(DetectorSordo(), despertador=d, al_pedido=pedidos.append,
                                    al_casi=casis.append)
    audio = silencio(0.3) + voz(1.0) + silencio(0.6)
    envio = [*frames(audio), SleepFrame(0.3), *frames(silencio(0.1))]
    abajo, _ = await run_test(compuerta, frames_to_send=envio)
    assert compuerta.estado != Estado.DORMIDO
    append = [f for f in abajo if isinstance(f, LLMMessagesAppendFrame)]
    assert len(append) == 1
    assert append[0].messages == [{"role": "user", "content": "abre spotify"}]
    assert pedidos == ["abre spotify"]
    assert casis  # avisó en consola que casi lo oyó


async def test_solo_jarvis_despierta_sin_pedido():
    d = DespertadorPorVoz(lambda a: "Jarvis.", confianza)
    compuerta = CompuertaActivacion(DetectorSordo(), despertador=d)
    envio = [*frames(voz(0.8) + silencio(0.6)), SleepFrame(0.3), *frames(silencio(0.1))]
    abajo, _ = await run_test(compuerta, frames_to_send=envio)
    assert compuerta.estado == Estado.ESCUCHANDO
    assert not [f for f in abajo if isinstance(f, LLMMessagesAppendFrame)]


def test_con_otro_nombre():
    from jarvis.enrutador import interpretar, limpiar, poner_nombre

    assert buscar_palabra("Oye Nova, abre Spotify.", "Nova") == (True, "abre spotify")
    assert buscar_palabra("Hey Noba, qué hora es", "Nova") == (True, "que hora es")
    assert buscar_palabra("Hey Jarvis", "Nova")[0]  # "Hey Jarvis" sigue funcionando
    assert buscar_palabra("la nueva casa", "Nova") == (False, "")
    assert buscar_palabra("Oye Ada", "Ada") == (True, "")
    assert buscar_palabra("Oye nada", "Ada") == (False, "")
    try:
        poner_nombre("Nova")
        assert limpiar("Oye Nova, abre Spotify por favor") == "abre spotify"
        assert interpretar("Nova, prende la luz de la sala").habilidad == "luces"
    finally:
        poner_nombre("Jarvis")


async def test_pedido_de_corrido_se_transcribe_con_el_oido_bueno():
    """El Whisper chico del despertador oye "Jarvis" pero entiende mal el resto; el pedido se vuelve a
    transcribir con el oído bueno (Groq) antes de atenderlo."""
    vistos = []

    async def oido_bueno(audio):
        vistos.append(len(audio))
        return "Jarvis, abre la carpeta de descargas."

    d = DespertadorPorVoz(lambda a: "Jarvis, abre la carpa de des cargas", confianza)
    compuerta = CompuertaActivacion(DetectorSordo(), despertador=d, mejorar_pedido=oido_bueno)
    envio = [*frames(silencio(0.3) + voz(1.0) + silencio(0.6)), SleepFrame(0.3), *frames(silencio(0.1))]
    abajo, _ = await run_test(compuerta, frames_to_send=envio)
    append = [f for f in abajo if isinstance(f, LLMMessagesAppendFrame)]
    assert vistos and vistos[0] > 16000  # le pasó el audio de la frase
    assert append[0].messages == [{"role": "user", "content": "abre la carpeta de descargas"}]
