"""Mide cuándo decide Jarvis que terminaste de hablar, con voz sintética en español y pausas naturales.

Para cada frase (las "|" son pausas de 0,5 s en medio, como cuando uno duda), mide:
- espera: desde que termina tu voz hasta que el turno pasa al cerebro.
- cortes: si una sola frase se partió en dos turnos (la IA recibiría media frase).
- pedidos al oído: cuántos trozos se mandan a transcribir (cada uno gasta un pedido del cupo de Groq).

    PYTHONPATH=src:tests python -m evaluacion.turnos
"""

from __future__ import annotations

import asyncio
import statistics
import sys
import time
from dataclasses import dataclass

import numpy as np
from pipecat.frames.frames import Frame, LLMContextFrame, SystemFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

FRASES = [
    "Abre Spotify.",
    "Prende la luz del cuarto.",
    "¿Qué hora es?",
    "Pon una alarma a las seis y media.",
    "Abre Chrome | y busca vuelos baratos a Cusco.",
    "Recuérdame mañana | llamar al banco.",
    "Sube el volumen.",
    "Busca en Google | cómo hacer ceviche.",
    "Mmm | abre | el último archivo que descargué.",
    "¿Cuánto falta para que abra el mercado de Nueva York?",
    "Pon Netflix en la tele.",
    "Apaga las luces | de la sala.",
    "Explícame qué es el VWAP | en dos frases.",
    "Dale clic | al botón de enviar.",
    "Cierra Spotify.",
]


@dataclass
class MarcaFinDeVoz(SystemFrame):
    pass


class Reloj(FrameProcessor):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.fin_voz = None
        self.turnos: list[float] = []

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, MarcaFinDeVoz):
            self.fin_voz = time.monotonic()
            return
        if isinstance(frame, LLMContextFrame):
            self.turnos.append(time.monotonic())
            return
        await self.push_frame(frame, direction)


def _voz(frase: str) -> np.ndarray:
    from test_voz import voz_de_prueba

    partes = []
    for i, trozo in enumerate(frase.split("|")):
        if i:
            partes.append(np.zeros(8000, np.int16))  # 0,5 s de duda
        voz = voz_de_prueba(trozo.strip())
        # recorta el silencio que deja el sintetizador al inicio y al final (Edge deja más que Kokoro),
        # para que la pausa entre trozos sea exactamente la que decimos
        activo = np.nonzero(np.abs(voz) > 300)[0]
        partes.append(voz[activo[0]: activo[-1] + 1] if len(activo) else voz)
    return np.concatenate(partes)


async def medir_frase(frase: str, vad, estrategias=None) -> dict:
    from pipecat.processors.aggregators.llm_context import LLMContext
    from pipecat.processors.aggregators.llm_response_universal import (
        LLMContextAggregatorPair,
        LLMUserAggregatorParams,
    )
    from pipecat.audio.vad.silero import SileroVADAnalyzer
    from pipecat.pipeline.pipeline import Pipeline
    from pipecat.tests.utils import SleepFrame, run_test
    from test_tuberia import OidoFalso, frames_de

    from jarvis.voz.filtro import FiltroOido

    oido = OidoFalso(frase.replace("|", ""))
    params = LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer(params=vad))
    if estrategias is not None:
        params.user_turn_strategies = estrategias()
    usuario, _ = LLMContextAggregatorPair(LLMContext(), user_params=params)
    reloj = Reloj()
    voz = await asyncio.to_thread(_voz, frase)
    frames = frames_de(np.zeros(8000, np.int16)) + frames_de(voz) + [MarcaFinDeVoz()] + \
        frames_de(np.zeros(16000 * 4, np.int16)) + [SleepFrame(0.5)]
    await run_test(Pipeline([oido, FiltroOido(), usuario, reloj]), frames_to_send=frames)
    espera = (reloj.turnos[-1] - reloj.fin_voz) if reloj.turnos and reloj.fin_voz else None
    return {"frase": frase, "espera": espera, "turnos": len(reloj.turnos), "segmentos": oido.segmentos,
            "cortado": any(t < reloj.fin_voz for t in reloj.turnos) if reloj.fin_voz else False}


async def medir(vad, estrategias=None, frases=FRASES) -> dict:
    filas = [await medir_frase(f, vad, estrategias) for f in frases]
    esperas = [f["espera"] for f in filas if f["espera"] is not None]
    return {
        "filas": filas,
        "mediana": statistics.median(esperas) if esperas else None,
        "peor": max(esperas) if esperas else None,
        "cortes": sum(1 for f in filas if f["cortado"] or f["turnos"] > 1),
        "sin_turno": sum(1 for f in filas if not f["turnos"]),
        "segmentos": sum(f["segmentos"] for f in filas),
    }


def _imprimir(nombre: str, r: dict) -> None:
    print(f"\n== {nombre}: espera mediana {r['mediana']:.2f} s, peor {r['peor']:.2f} s, "
          f"frases partidas {r['cortes']}/{len(r['filas'])}, sin turno {r['sin_turno']}, pedidos al oído {r['segmentos']}")
    for f in r["filas"]:
        e = f"{f['espera']:.2f} s" if f["espera"] is not None else "—"
        print(f"   {e:>7}  turnos={f['turnos']} trozos={f['segmentos']}  {f['frase']}")


if __name__ == "__main__":
    from loguru import logger

    logger.remove()
    logger.add(sys.stderr, level="WARNING")
    from pipecat.audio.vad.vad_analyzer import VADParams

    from jarvis.asistente import PARAMETROS_VAD
    from jarvis.voz.turnos import PARAMETROS_VAD_NUEVOS, estrategias_de_turno  # noqa: F401

    async def principal():
        _imprimir("antes", await medir(VADParams(confidence=0.6, start_secs=0.2, stop_secs=0.3, min_volume=0.35)))
        _imprimir("ahora", await medir(PARAMETROS_VAD, estrategias_de_turno))

    asyncio.run(principal())
