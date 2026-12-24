"""Compuerta de activación: decide cuándo Jarvis escucha.

- Dormido: solo corre el detector de "Hey Jarvis" (muy liviano). Nada llega a la
  transcripción ni a la IA, así que no gasta CPU ni escucha conversaciones ajenas.
- Escuchando: el audio pasa a la conversación. Después de cada respuesta sigue
  escuchando unos segundos, para que hables con naturalidad sin repetir "Hey Jarvis".
- Hablando: con ``interrupcion="palabra"`` el micrófono no pasa mientras Jarvis
  habla (así no se escucha a sí mismo por los parlantes) y lo cortas diciendo
  "Hey Jarvis". Con ``interrupcion="voz"`` (audífonos) lo cortas con solo hablar.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from loguru import logger
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    Frame,
    InputAudioRawFrame,
    LLMMessagesAppendFrame,
    StartFrame,
    SystemFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from . import sonidos


TASA = 16000


class Estado(str, Enum):
    DORMIDO = "dormido"
    ESCUCHANDO = "escuchando"
    PENSANDO = "pensando"
    HABLANDO = "hablando"


@dataclass
class OrdenJarvisFrame(SystemFrame):
    """Orden para la compuerta desde otras partes (los atajos o la ventana):
    'dormir', 'despertar', 'escuchar', 'pensar', 'callar', 'silenciar' o 'activar_microfono'."""

    accion: str = ""


class CompuertaActivacion(FrameProcessor):
    def __init__(
        self,
        detector,
        *,
        segundos_conversacion: float = 8.0,
        interrupcion: str = "palabra",
        reproductor: sonidos.Reproductor | None = None,
        al_cambiar: Callable[[Estado], None] | None = None,
        despierto_al_iniciar: bool = False,
        max_espera_respuesta: float = 25.0,
        reloj: Callable[[], float] = time.monotonic,
        despertador=None,
        al_casi: Callable[[float], None] | None = None,
        al_pedido: Callable[[str], None] | None = None,
        mejorar_pedido=None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._detector = detector
        self._segundos = segundos_conversacion
        self._interrupcion = interrupcion
        self._sonidos = reproductor or sonidos.Reproductor(activo=False)
        self._al_cambiar = al_cambiar
        self._max_espera = max_espera_respuesta
        self._reloj = reloj
        # Segundo detector, por transcripción: entiende "Jarvis" dicho en español.
        self._despertador = despertador
        self._al_casi = al_casi
        self._al_pedido = al_pedido
        # "Jarvis, abre Spotify" de corrido: el detector local entiende "Jarvis" pero transcribe el pedido con un
        # Whisper chico; si hay oído bueno (Groq), el pedido se vuelve a transcribir con él.
        self._mejorar_pedido = mejorar_pedido
        self._ultimo_casi = 0.0

        self._despierto = despierto_al_iniciar
        self._silenciado = False
        self._eco_hasta = 0.0  # tras hablar, ignora unos ms la cola de su voz en los parlantes
        self._usuario_hablando = False
        self._bot_hablando = False
        self._esperando_desde: float | None = None
        self._ultima_actividad = reloj()
        self._estado: Estado | None = None

    # ------------------------------------------------------------------ estado
    @property
    def silenciado(self) -> bool:
        return self._silenciado

    @property
    def estado(self) -> Estado:
        if not self._despierto:
            return Estado.DORMIDO
        if self._bot_hablando:
            return Estado.HABLANDO
        if self._esperando_desde is not None and not self._usuario_hablando:
            return Estado.PENSANDO
        return Estado.ESCUCHANDO

    def _avisar(self) -> None:
        estado = self.estado
        if estado != self._estado:
            self._estado = estado
            logger.debug(f"Jarvis: {estado.value}")
            if self._al_cambiar:
                self._al_cambiar(estado)

    def _actividad(self) -> None:
        self._ultima_actividad = self._reloj()

    async def despertar(self, sonido: bool = True) -> None:
        if self._despertador is not None:
            self._despertador.reiniciar()
        if sonido:
            self._sonidos.reproducir(sonidos.DESPERTAR)
            if getattr(self._sonidos, "_activo", False):
                self._eco_hasta = self._reloj() + 0.35  # que la campanita no entre como voz
        if not self._despierto:
            await self._vaciar_oido()
        self._despierto = True
        self._actividad()
        self._avisar()

    async def dormir(self, sonido: bool = True) -> None:
        if self._despierto and sonido:
            self._sonidos.reproducir(sonidos.DORMIR)
        self._despierto = False
        self._usuario_hablando = False
        self._esperando_desde = None
        self._detector.reiniciar()
        if self._despertador is not None:
            self._despertador.reiniciar()
        self._avisar()

    def _hay_que_dormir(self) -> bool:
        if not self._despierto or self._usuario_hablando or self._bot_hablando:
            return False
        ahora = self._reloj()
        if self._esperando_desde is not None:
            if ahora - self._esperando_desde < self._max_espera:
                return False  # la IA está pensando: esperamos
            self._esperando_desde = None
        return ahora - self._ultima_actividad > self._segundos

    # ------------------------------------------------------------------ frames
    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if isinstance(frame, InputAudioRawFrame):
            await self._audio(frame, direction)
            return

        if isinstance(frame, OrdenJarvisFrame):
            if frame.accion == "dormir":
                await self.dormir()
            elif frame.accion == "despertar":
                await self.despertar()
            elif frame.accion == "despertar_silencioso":  # una alarma sonando: escucha sin pitido
                await self.despertar(sonido=False)
            elif frame.accion == "escuchar":  # no viene respuesta: deja de "pensar"
                self._esperando_desde = None
                self._actividad()
                self._avisar()
            elif frame.accion == "pensar":  # le escribiste desde la ventana
                self._despierto = True
                self._esperando_desde = self._reloj()
                self._actividad()
                self._avisar()
            elif frame.accion == "callar":
                if self._bot_hablando:
                    self._bot_hablando = False
                    self._actividad()
                    await self.broadcast_interruption()
                    self._avisar()
            elif frame.accion == "silenciar":
                self._silenciado = True
                self._usuario_hablando = False
                self._detector.reiniciar()
                if self._despertador is not None:
                    self._despertador.reiniciar()
            elif frame.accion == "activar_microfono":
                self._silenciado = False
            return  # la orden era solo para la compuerta

        if isinstance(frame, StartFrame):
            await self.push_frame(frame, direction)
            self._avisar()
            return

        if isinstance(frame, BotStartedSpeakingFrame):
            self._bot_hablando = True
            self._esperando_desde = None
            self._actividad()
            self._avisar()
        elif isinstance(frame, BotStoppedSpeakingFrame):
            if self._bot_hablando and self._interrupcion == "palabra":
                # El micrófono estuvo cerrado mientras hablaba: el oído guarda audio viejo
                # de antes, y los parlantes todavía suenan un instante. Se limpia ambas cosas.
                self._eco_hasta = self._reloj() + 0.3
                await self._vaciar_oido()
            self._bot_hablando = False
            self._actividad()
            self._avisar()
        elif isinstance(frame, UserStartedSpeakingFrame):
            self._usuario_hablando = True
            self._actividad()
            self._avisar()
        elif isinstance(frame, UserStoppedSpeakingFrame):
            if self._usuario_hablando:
                self._esperando_desde = self._reloj()
            self._usuario_hablando = False
            self._actividad()
            self._avisar()

        await self.push_frame(frame, direction)

    async def _vaciar_oido(self) -> None:
        """Manda un segundo de silencio al oído para que su memoria de "lo que había antes
        de que hablaras" no tenga audio viejo (de antes de dormir o de antes de que
        Jarvis hablara). Si no, el inicio de tu frase se mezcla con eso y Whisper se confunde."""
        await self.push_frame(
            InputAudioRawFrame(audio=bytes(TASA * 2), sample_rate=TASA, num_channels=1), FrameDirection.DOWNSTREAM
        )

    async def _mejor_pedido(self, pedido: str) -> str:
        audio = getattr(self._despertador, "ultimo_audio", b"")
        if self._mejorar_pedido is None or not audio:
            return pedido
        try:
            import asyncio

            texto = await asyncio.wait_for(self._mejorar_pedido(audio), timeout=4.0)
        except Exception as e:  # noqa: BLE001
            logger.debug(f"No pude mejorar el pedido: {e}")
            return pedido
        if not texto:
            return pedido
        from .despertador import buscar_palabra

        encontrado, resto = buscar_palabra(texto, getattr(self._despertador, "_nombre", "Jarvis"))
        mejor = resto if encontrado else texto
        logger.info(f"Pedido con el oído bueno: {mejor!r} (el detector oyó {pedido!r})")
        return mejor if len(mejor) >= 3 else pedido

    async def _pedido(self, texto: str) -> None:
        """Dijo "Jarvis, abre Spotify" de corrido: se atiende el pedido sin repetirlo."""
        if self._al_pedido:
            self._al_pedido(texto)
        self._esperando_desde = self._reloj()
        self._avisar()
        await self.push_frame(
            LLMMessagesAppendFrame(messages=[{"role": "user", "content": texto}], run_llm=True)
        )

    async def _audio(self, frame: InputAudioRawFrame, direction: FrameDirection) -> None:
        if self._silenciado:  # micrófono apagado desde la ventana: no se escucha nada
            if self._hay_que_dormir():
                await self.dormir(sonido=False)
            return
        if not self._despierto:
            deteccion = self._detector.procesar(frame.audio)
            if deteccion.detectado:
                logger.info("¡Hey Jarvis!")
                await self.despertar()
                return
            if self._al_casi and deteccion.puntaje >= 0.15 and self._reloj() - self._ultimo_casi > 3:
                self._ultimo_casi = self._reloj()
                self._al_casi(deteccion.puntaje)
            if self._despertador is not None:
                self._despertador.procesar(frame.audio)
                oido = self._despertador.tomar()
                if oido:
                    logger.info(f"¡Jarvis! (por transcripción) pedido: {oido[1]!r}")
                    await self.despertar()
                    if len(oido[1]) >= 3:
                        await self._pedido(await self._mejor_pedido(oido[1]))
            return

        if self._reloj() < self._eco_hasta:  # cola del eco o del pitido: pasa como silencio
            frame = InputAudioRawFrame(audio=bytes(len(frame.audio)), sample_rate=frame.sample_rate,
                                       num_channels=frame.num_channels)

        if self._bot_hablando and self._interrupcion == "palabra":
            if self._detector.procesar(frame.audio).detectado:
                logger.info("Interrupción con Hey Jarvis")
                self._sonidos.reproducir(sonidos.DESPERTAR)
                self._bot_hablando = False
                self._actividad()
                await self.broadcast_interruption()
                self._avisar()
            return  # el micrófono no pasa mientras Jarvis habla

        await self.push_frame(frame, direction)
        if self._hay_que_dormir():
            await self.dormir()
