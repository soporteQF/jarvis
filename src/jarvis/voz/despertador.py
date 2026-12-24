"""Segundo detector de "Jarvis": entiende la palabra dicha en español.

El modelo "hey jarvis" de openWakeWord está entrenado con pronunciación inglesa,
así que a veces no reconoce un "oye Jarvis" dicho con j española. Este detector
escucha frases cortas mientras Jarvis duerme (con Silero, solo cuando hay voz),
las transcribe en tu PC con Whisper pequeño y busca "Jarvis" en el texto.

Todo pasa en tu laptop: nada sale a internet. Y si dijiste el pedido de corrido
("Jarvis, abre Spotify"), el pedido se atiende sin repetirlo.
"""

from __future__ import annotations

import re
from collections import deque
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor

import numpy as np
from loguru import logger

from ..texto import normalizar

TASA = 16000
TROZO = 512  # Silero trabaja con 32 ms a 16 kHz

_PALABRA = re.compile(
    r"\b(?:(?:oye|hey|hei|ey|ei|ok|okay|hola)\s+)?"
    r"(jarvis|jarvi|yarvis|yarvi|harvis|jarbis|yarbis|jarbi|charvis|chavis|jervis|yervis|garvis|jarviz|yarviz)\b"
)


def buscar_palabra(texto: str, nombre: str = "Jarvis") -> tuple[bool, str]:
    """¿Dijo "Jarvis" (o el nombre que le pusiste)? Devuelve (sí/no, lo que dijo después)."""
    t = normalizar(texto)
    m = _PALABRA.search(t)
    if m:
        return True, t[m.end():].strip(" ,.")
    propio = normalizar(nombre).strip()
    if propio and propio != "jarvis":
        from rapidfuzz import fuzz

        palabras = re.findall(r"[a-z0-9ñ]+", t)
        largo = len(propio.split())
        for i in range(len(palabras) - largo + 1):
            candidato = " ".join(palabras[i:i + largo])
            corte = 100 if len(propio) <= 3 else 75 if len(propio) <= 5 else 80
            if fuzz.ratio(candidato, propio) >= corte:
                resto = " ".join(palabras[i + largo:])
                return True, resto
    return False, ""


class DespertadorPorVoz:
    def __init__(
        self,
        transcribir: Callable[[bytes], str],
        confianza_voz: Callable[[bytes], float],
        *,
        nombre: str = "Jarvis",
        umbral_voz: float = 0.6,
        min_segundos: float = 0.3,
        max_segundos: float = 6.0,
        silencio_fin: float = 0.45,
    ):
        self._transcribir = transcribir
        self._confianza = confianza_voz
        self._nombre = nombre
        self._umbral = umbral_voz
        self._min = int(min_segundos * TASA)
        self._max = int(max_segundos * TASA)
        self._silencio_fin = int(silencio_fin * TASA / TROZO)
        self._hilo = ThreadPoolExecutor(max_workers=1, thread_name_prefix="despertador")
        self._en_curso: Future | None = None
        self._audio_en_curso = b""
        self.ultimo_audio = b""  # el audio de la última frase con "Jarvis" (para transcribirla mejor)
        self.reiniciar()

    def reiniciar(self) -> None:
        self._pendiente = b""
        self._previo: deque[bytes] = deque(maxlen=16)  # ~0,5 s antes de que empiece la voz
        self._segmento: list[bytes] | None = None
        self._voz_seguida = 0
        self._silencio = 0
        self._con_voz = 0
        self._ignorar = False  # tras una charla larga, se espera a que haya silencio
        if self._en_curso is not None:
            self._en_curso.cancel()
        self._en_curso = None

    def procesar(self, pcm: bytes) -> None:
        """Recibe audio del micrófono (16 kHz, 16 bits). Es barato: solo un VAD."""
        self._pendiente += pcm
        n = TROZO * 2
        while len(self._pendiente) >= n:
            trozo, self._pendiente = self._pendiente[:n], self._pendiente[n:]
            self._trozo(trozo)

    def _trozo(self, trozo: bytes) -> None:
        hay_voz = self._confianza(trozo) >= self._umbral
        if self._ignorar:
            self._silencio = 0 if hay_voz else self._silencio + 1
            if self._silencio >= self._silencio_fin:
                self._ignorar = False
                self._voz_seguida = 0
            return
        if self._segmento is None:
            self._previo.append(trozo)
            self._voz_seguida = self._voz_seguida + 1 if hay_voz else 0
            if self._voz_seguida >= 2:
                self._segmento = list(self._previo)
                self._silencio = 0
                self._con_voz = 2
            return
        self._segmento.append(trozo)
        self._silencio = 0 if hay_voz else self._silencio + 1
        self._con_voz += 1 if hay_voz else 0
        largo = len(self._segmento) * TROZO
        if largo > self._max:  # alguien habla largo (la tele, una reunión): no es para Jarvis
            self._segmento = None
            self._ignorar = True
            self._silencio = 0
            return
        if self._silencio >= self._silencio_fin:
            audio = b"".join(self._segmento)
            self._segmento = None
            self._voz_seguida = 0
            if self._con_voz * TROZO >= self._min and (self._en_curso is None or self._en_curso.done()):
                self._en_curso = self._hilo.submit(self._transcribir, audio)
                self._audio_en_curso = audio

    def tomar(self) -> tuple[bool, str] | None:
        """Si terminó una transcripción, devuelve (dijo Jarvis, pedido). Si no, None."""
        f = self._en_curso
        if f is None or not f.done():
            return None
        self._en_curso = None
        try:
            texto = f.result()
        except Exception as e:  # noqa: BLE001
            logger.debug(f"El despertador no pudo transcribir: {e}")
            return None
        encontrado, resto = buscar_palabra(texto or "", self._nombre)
        self.ultimo_audio = self._audio_en_curso if encontrado else b""
        if texto:
            logger.debug(f"Dormido, oí: {texto!r} -> {'¡Jarvis!' if encontrado else 'nada'}")
        return (encontrado, resto) if encontrado else None


def crear_despertador(modelo: str = "base", nombre: str = "Jarvis") -> DespertadorPorVoz:
    """Arma el despertador con Silero (incluido en Pipecat) y Whisper chico en la CPU."""
    from faster_whisper import WhisperModel
    from pipecat.audio.vad.silero import SileroVADAnalyzer

    vad = SileroVADAnalyzer(sample_rate=TASA)
    vad.set_sample_rate(TASA)
    whisper = WhisperModel(modelo, device="cpu", compute_type="int8", cpu_threads=2)

    def transcribir(audio: bytes) -> str:
        muestras = np.frombuffer(audio, dtype=np.int16).astype(np.float32) / 32768.0
        segmentos, _ = whisper.transcribe(
            muestras, language="es", beam_size=1, condition_on_previous_text=False,
            initial_prompt=f"{nombre}, qué hora es. {nombre}, abre Chrome.",
        )
        return " ".join(s.text for s in segmentos).strip()

    return DespertadorPorVoz(transcribir, vad.voice_confidence, nombre=nombre)
