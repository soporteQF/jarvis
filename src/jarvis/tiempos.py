"""Mide cuánto tarda cada etapa de una respuesta, para saber dónde se va el tiempo.

Desde que dejas de hablar hasta que Jarvis empieza a sonar:
  oído    = dejar de hablar -> texto listo
  turno   = texto listo -> decidir que terminaste la frase
  cerebro = turno -> primera palabra de la IA (o respuesta del atajo)
  voz     = primera palabra -> primer sonido
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    LLMTextFrame,
    TranscriptionFrame,
    TTSSpeakFrame,
    UserStoppedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.observers.base_observer import BaseObserver, FramePushed


@dataclass
class Medicion:
    marcas: dict[str, float] = field(default_factory=dict)

    def marcar(self, nombre: str, t: float) -> None:
        self.marcas.setdefault(nombre, t)

    def resumen(self) -> dict[str, float] | None:
        m = self.marcas
        if "callaste" not in m or "sonido" not in m:
            return None
        orden = ["callaste", "texto", "turno", "respuesta", "sonido"]
        presentes = [k for k in orden if k in m]
        etapas = {}
        nombres = {"texto": "oído", "turno": "turno", "respuesta": "cerebro", "sonido": "voz"}
        for a, b in zip(presentes, presentes[1:]):
            etapas[nombres[b]] = max(0.0, m[b] - m[a])
        etapas["total"] = m["sonido"] - m["callaste"]
        return etapas


class ObservadorTiempos(BaseObserver):
    def __init__(self, mostrar: Callable[[dict[str, float]], None], reloj=time.monotonic, **kwargs):
        super().__init__(**kwargs)
        self._mostrar = mostrar
        self._reloj = reloj
        self._actual: Medicion | None = None
        self.ultimas: list[dict[str, float]] = []

    async def on_push_frame(self, data: FramePushed):
        if not data.first_push:
            return
        f = data.frame
        t = self._reloj()
        if isinstance(f, VADUserStoppedSpeakingFrame):
            self._actual = Medicion()
            self._actual.marcar("callaste", t)
        elif self._actual is None:
            return
        elif isinstance(f, TranscriptionFrame):
            self._actual.marcar("texto", t)
        elif isinstance(f, UserStoppedSpeakingFrame):
            self._actual.marcar("turno", t)
        elif isinstance(f, (LLMTextFrame, TTSSpeakFrame)):
            self._actual.marcar("respuesta", t)
        elif isinstance(f, BotStartedSpeakingFrame):
            self._actual.marcar("sonido", t)
            resumen = self._actual.resumen()
            self._actual = None
            if resumen:
                self.ultimas.append(resumen)
                self._mostrar(resumen)
