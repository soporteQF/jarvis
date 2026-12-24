"""Niveles de audio (micrófono y voz de Jarvis) para animar la esfera de la ventana."""

from __future__ import annotations

import time
from collections.abc import Callable

import numpy as np
from pipecat.frames.frames import InputAudioRawFrame, OutputAudioRawFrame
from pipecat.observers.base_observer import BaseObserver, FramePushed


def nivel(pcm: bytes) -> float:
    """Volumen de 0 a 1 (escala suave, como lo percibe el oído)."""
    if not pcm:
        return 0.0
    muestras = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
    rms = float(np.sqrt(np.mean(muestras * muestras))) / 32768.0
    if rms <= 1e-5:
        return 0.0
    db = 20 * np.log10(rms)  # -100 .. 0
    return float(np.clip((db + 55) / 45, 0.0, 1.0))


class ObservadorNiveles(BaseObserver):
    def __init__(self, mostrar: Callable[..., None], por_segundo: float = 30, reloj=time.monotonic, **kwargs):
        super().__init__(**kwargs)
        self._mostrar = mostrar
        self._cada = 1.0 / por_segundo
        self._reloj = reloj
        self._ultimo = {"mic": 0.0, "voz": 0.0}

    async def on_push_frame(self, data: FramePushed):
        if not data.first_push:
            return
        f = data.frame
        if isinstance(f, InputAudioRawFrame):
            clave = "mic"
        elif isinstance(f, OutputAudioRawFrame):
            clave = "voz"
        else:
            return
        ahora = self._reloj()
        if ahora - self._ultimo[clave] < self._cada:
            return
        self._ultimo[clave] = ahora
        valor = nivel(f.audio)
        if clave == "mic":
            self._mostrar(microfono=valor)
        else:
            self._mostrar(voz=valor)
