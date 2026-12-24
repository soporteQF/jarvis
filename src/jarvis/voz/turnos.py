"""Cuándo decide Jarvis que terminaste de hablar.

Medido con voz en español y pausas de duda de medio segundo (tests/evaluacion/turnos.py):
con el detector parando a los 0,3 s, 7 de cada 15 frases con una duda se partían en dos turnos
("Abre Chrome" | "y busca vuelos") y, cuando el modelo de turnos creía que faltaba algo, esperaba
3 s enteros antes de pensar. Ahora el detector tolera las dudas normales y la espera máxima es corta.
"""

from __future__ import annotations

from pipecat.audio.vad.vad_analyzer import VADParams

SILENCIO_FIN = 0.6  # pausa que todavía cuenta como "sigo hablando"
ESPERA_MAXIMA = 1.0  # si el modelo cree que faltaba algo, espera esto como mucho

PARAMETROS_VAD_NUEVOS = VADParams(confidence=0.6, start_secs=0.2, stop_secs=SILENCIO_FIN, min_volume=0.35)


def estrategias_de_turno(silencio_maximo: float = ESPERA_MAXIMA):
    from pipecat.audio.turn.smart_turn.base_smart_turn import SmartTurnParams
    from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3
    from pipecat.turns.user_stop.turn_analyzer_user_turn_stop_strategy import TurnAnalyzerUserTurnStopStrategy
    from pipecat.turns.user_turn_strategies import UserTurnStrategies

    analizador = LocalSmartTurnAnalyzerV3(params=SmartTurnParams(stop_secs=silencio_maximo))
    return UserTurnStrategies(stop=[TurnAnalyzerUserTurnStopStrategy(turn_analyzer=analizador)])
