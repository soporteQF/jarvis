"""Voz neuronal de Microsoft (la de Edge), gratis vía edge-tts.

Tiene voces peruanas muy naturales (es-PE-AlexNeural, es-PE-CamilaNeural).
Necesita internet; si falla, Jarvis usa Kokoro, que es 100% local.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import AsyncGenerator

import numpy as np
from loguru import logger
from pipecat.frames.frames import ErrorFrame, Frame, TTSAudioRawFrame
from pipecat.services.settings import TTSSettings
from pipecat.services.tts_service import TTSService

TASA = 24000


def decodificar_mp3(datos: bytes, tasa: int = TASA) -> bytes:
    import miniaudio

    sonido = miniaudio.decode(
        datos, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=tasa
    )
    return np.asarray(sonido.samples, dtype=np.int16).tobytes()


class DecodificadorProgresivo:
    """Convierte el MP3 de Edge en audio a medida que llega, para empezar a hablar
    apenas llega el primer pedazo y no esperar la frase completa."""

    MARGEN = 1152 * 2  # una trama MP3 de reserva, por si la última llegó a medias

    def __init__(self, tasa: int = TASA):
        self._tasa = tasa
        self._mp3 = bytearray()
        self._entregado = 0

    def _decodificar(self) -> bytes:
        try:
            return decodificar_mp3(bytes(self._mp3), self._tasa)
        except Exception:  # noqa: BLE001  (MP3 todavía muy corto)
            return b""

    def agregar(self, datos: bytes) -> bytes:
        self._mp3.extend(datos)
        pcm = self._decodificar()
        hasta = len(pcm) - self.MARGEN
        if hasta <= self._entregado:
            return b""
        hasta -= hasta % 2
        nuevo = pcm[self._entregado : hasta]
        self._entregado = hasta
        return nuevo

    def terminar(self) -> bytes:
        pcm = self._decodificar()
        nuevo = pcm[self._entregado :]
        self._entregado = len(pcm)
        return nuevo


async def sintetizar(texto: str, voz: str, velocidad: str = "+0%") -> bytes:
    """Devuelve PCM 16 bits mono a 24 kHz."""
    import edge_tts

    comunicar = edge_tts.Communicate(texto, voz, rate=velocidad)
    mp3 = bytearray()
    async for parte in comunicar.stream():
        if parte["type"] == "audio":
            mp3.extend(parte["data"])
    if not mp3:
        raise RuntimeError("edge-tts no devolvió audio")
    return decodificar_mp3(bytes(mp3))


class EdgeTTSService(TTSService):
    """Voz de Edge que empieza a sonar con el primer pedazo de audio y recuerda las
    frases cortas que ya dijo (las repite al instante)."""

    MAX_CACHE = 300

    TIEMPO_PRIMER_AUDIO = 6.0  # si Edge no manda nada en este tiempo, se usa el respaldo

    def __init__(self, *, voz: str = "es-PE-AlexNeural", velocidad: str = "+0%", respaldo=None, **kwargs):
        super().__init__(
            push_start_frame=True,
            push_stop_frames=True,
            sample_rate=TASA,
            settings=TTSSettings(model=None, voice=voz, language=None),
            **kwargs,
        )
        self._voz = voz
        self._velocidad = velocidad
        self._cache: OrderedDict[str, bytes] = OrderedDict()
        # Voz local (Kokoro) para cuando Edge falla a mitad de la conversación: antes esa frase no sonaba.
        self._respaldo = respaldo
        self.fallas = 0

    def can_generate_metrics(self) -> bool:
        return True

    @staticmethod
    def _clave(texto: str) -> str:
        return " ".join(texto.split())

    def _guardar(self, texto: str, audio: bytes) -> None:
        if len(texto) <= 120 and audio:
            self._cache[self._clave(texto)] = audio
            while len(self._cache) > self.MAX_CACHE:
                self._cache.popitem(last=False)

    async def precalentar(self, frases: list[str]) -> None:
        """Deja listas de antemano las frases que más se repiten."""
        for frase in frases:
            if self._clave(frase) in self._cache:
                continue
            try:
                self._guardar(frase, await sintetizar(frase, self._voz, self._velocidad))
            except Exception as e:  # noqa: BLE001
                logger.debug(f"No pude precalentar {frase!r}: {e}")
                return

    def _trozos(self, audio: bytes, context_id: str):
        paso = TASA // 10 * 2  # 100 ms
        for i in range(0, len(audio), paso):
            yield TTSAudioRawFrame(audio=audio[i : i + paso], sample_rate=TASA, num_channels=1, context_id=context_id)

    async def _edge(self, text: str, context_id: str):
        import edge_tts

        decodificador = DecodificadorProgresivo()
        completo = bytearray()
        comunicar = edge_tts.Communicate(text, self._voz, rate=self._velocidad)
        flujo = comunicar.stream().__aiter__()
        primero = True
        while True:
            try:
                parte = await asyncio.wait_for(flujo.__anext__(), self.TIEMPO_PRIMER_AUDIO if primero else 15.0)
            except StopAsyncIteration:
                break
            if parte["type"] != "audio":
                continue
            nuevo = decodificador.agregar(parte["data"])
            if nuevo:
                primero = False
                await self.stop_ttfb_metrics()
                completo.extend(nuevo)
                for f in self._trozos(nuevo, context_id):
                    yield f
        resto = decodificador.terminar()
        if resto:
            completo.extend(resto)
            for f in self._trozos(resto, context_id):
                yield f
        if not completo:
            raise RuntimeError("edge-tts no devolvió audio")
        self._guardar(text, bytes(completo))

    async def run_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame, None]:
        sono = False
        try:
            await self.start_tts_usage_metrics(text)
            guardado = self._cache.get(self._clave(text))
            if guardado:
                self._cache.move_to_end(self._clave(text))
                await self.stop_ttfb_metrics()
                for f in self._trozos(guardado, context_id):
                    yield f
                return
            async for f in self._edge(text, context_id):
                sono = True
                yield f
        except Exception as e:  # noqa: BLE001
            self.fallas += 1
            logger.warning(f"Voz de Edge falló: {e!r}")
            if sono:
                return  # ya dijo parte de la frase; repetirla con otra voz suena peor
            audio = await self._con_respaldo(text)
            if audio:
                await self.stop_ttfb_metrics()
                for f in self._trozos(audio, context_id):
                    yield f
            else:
                yield ErrorFrame(error=f"Voz de Edge falló: {e}")
        finally:
            await self.stop_ttfb_metrics()

    async def _con_respaldo(self, texto: str) -> bytes | None:
        if self._respaldo is None:
            return None
        try:
            return await asyncio.to_thread(self._respaldo, texto)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"La voz de respaldo tampoco pudo: {e}")
            return None


def respaldo_kokoro(modelo: str, voces: str, voz: str = "em_alex", velocidad: float = 1.05):
    """Devuelve una función texto -> PCM 24 kHz con Kokoro (se carga la primera vez que se usa)."""
    estado = {"motor": None}

    def decir(texto: str) -> bytes:
        if estado["motor"] is None:
            from kokoro_onnx import Kokoro

            estado["motor"] = Kokoro(modelo, voces)
        muestras, tasa = estado["motor"].create(texto, voice=voz, speed=velocidad, lang="es")
        return (np.clip(muestras, -1, 1) * 32767).astype(np.int16).tobytes()

    return decir
