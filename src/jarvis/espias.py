"""Procesadores que solo miran lo que pasa para mostrarlo en la consola."""

from __future__ import annotations

from collections.abc import Callable

from pipecat.frames.frames import (
    Frame,
    InterruptionFrame,
    LLMFullResponseEndFrame,
    LLMTextFrame,
    TranscriptionFrame,
    TTSSpeakFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor


class EspiaUsuario(FrameProcessor):
    """Muestra lo que Jarvis entendió que dijiste."""

    def __init__(self, mostrar: Callable[[str], None], **kwargs):
        super().__init__(**kwargs)
        self._mostrar = mostrar

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, TranscriptionFrame) and frame.text.strip():
            audio = getattr(frame, "jarvis_audio", None)
            if audio:
                self._mostrar(frame.text, audio=audio)
            else:
                self._mostrar(frame.text)
        await self.push_frame(frame, direction)


class EspiaRespuesta(FrameProcessor):
    """Junta la respuesta de la IA (o de un atajo) y la muestra completa."""

    def __init__(self, mostrar: Callable[[str], None], parcial: Callable[[str], None] | None = None, **kwargs):
        super().__init__(**kwargs)
        self._mostrar = mostrar
        self._parcial = parcial  # para ver la respuesta escribirse en vivo en la ventana
        self._partes: list[str] = []

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if direction == FrameDirection.DOWNSTREAM:
            if isinstance(frame, LLMTextFrame):
                self._partes.append(frame.text)
                if self._parcial:
                    self._parcial("".join(self._partes))
            elif isinstance(frame, LLMFullResponseEndFrame):
                self._vaciar()
            elif isinstance(frame, TTSSpeakFrame) and frame.text.strip():
                self._mostrar(frame.text)
            elif isinstance(frame, InterruptionFrame):
                self._vaciar(" …")
        await self.push_frame(frame, direction)

    def _vaciar(self, sufijo: str = "") -> None:
        texto = "".join(self._partes).strip()
        self._partes.clear()
        if texto:
            self._mostrar(texto + sufijo)
