"""Sonidos cortos de Jarvis (despertar, dormir), generados al vuelo, sin archivos.

Se reproducen por su propio canal de audio para que el micrófono no confunda el
sonido con que Jarvis está hablando.
"""

from __future__ import annotations

import threading

import numpy as np
from loguru import logger

TASA = 24000


def tono(notas: list[tuple[float, float]], volumen: float = 0.22) -> bytes:
    """Genera PCM 16 bits mono con una secuencia de (frecuencia Hz, duración s)."""
    partes = []
    for frecuencia, duracion in notas:
        t = np.arange(int(TASA * duracion)) / TASA
        onda = np.sin(2 * np.pi * frecuencia * t) + 0.3 * np.sin(4 * np.pi * frecuencia * t)
        envolvente = np.minimum(1, np.minimum(t / 0.008, (duracion - t) / 0.03))
        partes.append(onda * np.clip(envolvente, 0, 1))
    audio = np.concatenate(partes) / 1.3 * volumen
    return (audio * 32767).astype(np.int16).tobytes()


def campana(notas: list[tuple[float, float, float]], largo: float, volumen: float = 0.2) -> bytes:
    """Campanita suave: cada nota (Hz, inicio s, fuerza) con armónicos de campana, ataque
    blando y caída larga, más un brillo de aire que sube. Suena a "encendido", no a pitido."""
    n = int(TASA * largo)
    t = np.arange(n) / TASA
    audio = np.zeros(n)
    for frecuencia, inicio, fuerza in notas:
        tt = t - inicio
        activa = tt >= 0
        tt = np.where(activa, tt, 0)
        ataque = np.minimum(1, tt / 0.018)
        caida = np.exp(-tt * 5.5)
        onda = (np.sin(2 * np.pi * frecuencia * tt) + 0.35 * np.sin(2 * np.pi * frecuencia * 2.01 * tt) * np.exp(-tt * 9)
                + 0.12 * np.sin(2 * np.pi * frecuencia * 3.0 * tt) * np.exp(-tt * 14))
        audio += np.where(activa, onda * ataque * caida * fuerza, 0)
    # Brillo de aire: ruido filtrado muy bajo que entra y se va.
    rng = np.random.default_rng(7)
    aire = np.convolve(rng.standard_normal(n), np.ones(24) / 24, mode="same")
    aire *= np.sin(np.pi * np.clip(t / largo, 0, 1)) ** 2 * 0.06
    audio += aire
    final = np.minimum(1, (largo - t) / 0.08)
    audio *= np.clip(final, 0, 1)
    audio = audio / max(1e-6, np.abs(audio).max()) * volumen
    return (audio * 32767).astype(np.int16).tobytes()


# Despertar: dos notas que suben (mi y si, una quinta), suaves y con eco corto.
DESPERTAR = campana([(659.3, 0.0, 0.8), (987.8, 0.09, 1.0), (1318.5, 0.18, 0.35)], largo=0.75)
# Dormir: lo mismo bajando, más bajito.
DORMIR = campana([(987.8, 0.0, 0.9), (659.3, 0.1, 0.8)], largo=0.6, volumen=0.13)
ERROR = tono([(330, 0.15), (262, 0.2)], volumen=0.18)


class Reproductor:
    """Reproduce sonidos sin bloquear, en un hilo aparte."""

    def __init__(self, activo: bool = True, dispositivo: int | None = None):
        self._activo = activo
        self._dispositivo = dispositivo
        self._pa = None
        self._candado = threading.Lock()

    def reproducir(self, pcm: bytes) -> None:
        if not self._activo:
            return
        threading.Thread(target=self._tocar, args=(pcm,), daemon=True).start()

    def _tocar(self, pcm: bytes) -> None:
        try:
            import pyaudio

            with self._candado:
                if self._pa is None:
                    self._pa = pyaudio.PyAudio()
                flujo = self._pa.open(
                    format=pyaudio.paInt16, channels=1, rate=TASA, output=True,
                    output_device_index=self._dispositivo,
                )
                flujo.write(pcm)
                flujo.stop_stream()
                flujo.close()
        except Exception as e:  # noqa: BLE001
            logger.debug(f"No pude reproducir un sonido: {e}")
            self._activo = False
