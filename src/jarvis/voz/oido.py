"""Oído que no se queda sordo.

Antes, si Whisper en Groq fallaba (cupo gratis: 10 pedidos por minuto y 100 por día por modelo, o un corte
de internet), el pedido se perdía en silencio y Jarvis quedaba "pensando". Ahora:
- sin reintentos escondidos y con tiempo máximo por pedido;
- si un modelo de Groq se queda sin cupo, pasa al otro (cada uno tiene el suyo);
- si la nube no responde, transcribe en tu PC con Whisper local (el que bajó el instalador);
- si nada funciona, o la voz llegó y no salió texto, te lo dice en vez de callar.
"""

from __future__ import annotations

import asyncio
import io
import time
import wave

import numpy as np
from loguru import logger
from pipecat.frames.frames import ErrorFrame, TranscriptionFrame, TTSSpeakFrame
from pipecat.services.groq.stt import GroqSTTService
from pipecat.utils.time import time_now_iso8601

NO_TE_OI = "No te escuché bien, ¿me lo repites?"
SORDO = "No pude entenderte: mi oído en la nube no responde y el de tu PC tampoco. Revisa el internet."


def pcm_de_wav(datos: bytes) -> bytes:
    if datos[:4] != b"RIFF":
        return datos
    with wave.open(io.BytesIO(datos)) as w:
        return w.readframes(w.getnframes())


class WhisperLocal:
    """faster-whisper en la CPU, cargado recién cuando hace falta (unos 500 MB de RAM con small)."""

    def __init__(self, modelo: str = "small", idioma: str = "es", pista: str | None = None):
        self._nombre = modelo
        self._idioma = idioma
        self._pista = pista
        self._modelo = None

    def _cargar(self):
        if self._modelo is None:
            from faster_whisper import WhisperModel

            nombre = "deepdml/faster-whisper-large-v3-turbo-ct2" if self._nombre == "large-v3-turbo" else self._nombre
            self._modelo = WhisperModel(nombre, device="cpu", compute_type="int8")
        return self._modelo

    def transcribir(self, pcm: bytes) -> str:
        modelo = self._cargar()
        audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        segmentos, _ = modelo.transcribe(audio, language=self._idioma, initial_prompt=self._pista, beam_size=1)
        return " ".join(s.text.strip() for s in segmentos if s.no_speech_prob < 0.6).strip()


class OidoResiliente(GroqSTTService):
    TIEMPO = 8.0  # segundos máximos por pedido a la nube
    MINIMO_PARA_AVISAR = 1.2  # segundos de voz: menos que eso suele ser ruido, no se avisa
    CADA = 20.0  # no repetir el aviso de "no te escuché" más seguido que esto

    def __init__(self, *, api_key: str, modelos: list[str], local: WhisperLocal | None = None, reloj=time.monotonic,
                 **kwargs):
        super().__init__(api_key=api_key, **kwargs)
        from openai import AsyncOpenAI

        self._client = AsyncOpenAI(api_key=api_key, base_url=kwargs.get("base_url", "https://api.groq.com/openai/v1"),
                                   max_retries=0, timeout=self.TIEMPO)
        self._modelos = [m for m in dict.fromkeys(modelos) if m]
        self._local = local
        self._agotados: dict[str, float] = {}
        self._reloj = reloj
        self._ultimo_aviso = -1e9
        self.ultimo_origen = ""  # "groq:<modelo>" o "local" (para el diagnóstico)
        self.ultimo_error = ""

    async def _nube(self, audio: bytes) -> str | None:
        from ..cerebro.resiliente import clasificar, espera_pedida

        for modelo in self._modelos:
            if self._agotados.get(modelo, 0) > self._reloj():
                continue
            self._settings.model = modelo
            try:
                respuesta = await self._transcribe(audio)
                self.ultimo_origen = f"groq:{modelo}"
                return (respuesta.text or "").strip()
            except Exception as e:  # noqa: BLE001
                tipo = clasificar(e)
                self.ultimo_error = f"{tipo}: {str(e)[:160]}"
                logger.warning(f"Oído en Groq ({modelo}) falló ({tipo}): {str(e)[:160]}")
                if tipo == "limite":
                    self._agotados[modelo] = self._reloj() + max(espera_pedida(e) or 60.0, 10.0)
                    continue
                if tipo in ("llave", "modelo"):
                    self._agotados[modelo] = self._reloj() + 3600
                    continue
                return None  # corte de internet o demora: no tiene sentido probar otro modelo de la misma nube
        return None

    async def transcribir_pcm(self, pcm: bytes) -> str | None:
        """Para el despertador: transcribe con el oído bueno un audio crudo de 16 kHz."""
        from pipecat.audio.utils import pcm_to_wav

        texto = await self._nube(pcm_to_wav(pcm, 16000))
        if texto is None and self._local is not None:
            texto = await asyncio.to_thread(self._local.transcribir, pcm)
        return texto

    async def run_stt(self, audio: bytes):
        pcm = pcm_de_wav(audio)
        segundos = len(pcm) / 2 / 16000
        await self.start_processing_metrics()
        texto = await self._nube(audio)
        if texto is None and self._local is not None:
            try:
                texto = await asyncio.to_thread(self._local.transcribir, pcm)
                self.ultimo_origen = "local"
                logger.info("Oído: transcribí en la PC porque la nube no respondió")
            except Exception as e:  # noqa: BLE001
                logger.warning(f"Whisper local tampoco pudo: {e}")
                self.ultimo_error += f" | local: {e}"
        await self.stop_processing_metrics()
        if texto is None:
            yield ErrorFrame(error=f"Oído sin respuesta: {self.ultimo_error}")
            if self._avisar():
                yield TTSSpeakFrame(SORDO)
            return
        if not texto:
            if segundos >= self.MINIMO_PARA_AVISAR and self._avisar():
                yield TTSSpeakFrame(NO_TE_OI)
            return
        await self._handle_transcription(texto, True, self._settings.language)
        yield TranscriptionFrame(texto, self._user_id, time_now_iso8601(), self._settings.language)

    def _avisar(self) -> bool:
        if self._reloj() - self._ultimo_aviso < self.CADA:
            return False
        self._ultimo_aviso = self._reloj()
        return True
