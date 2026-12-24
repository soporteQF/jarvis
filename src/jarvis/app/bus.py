"""Canal de eventos entre el motor de Jarvis y la ventana.

El motor (la tubería de voz) publica lo que pasa: estado, lo que dijiste, lo que
respondió, tiempos, niveles de audio. La ventana se suscribe por WebSocket.
Es seguro publicar desde cualquier hilo.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections import deque
from typing import Any

# Eventos que se guardan para quien abre la ventana más tarde (la conversación).
HISTORIAL = {"tu", "jarvis", "atajo", "tiempos", "aviso", "error", "info", "actualizacion", "tarjeta"}


class Grabaciones:
    """Las últimas frases tal como las oyó Jarvis (solo en memoria, nunca en disco)."""

    def __init__(self, maximo: int = 20):
        from collections import OrderedDict

        self._audios: OrderedDict[int, bytes] = OrderedDict()
        self._maximo = maximo
        self._siguiente = 1
        self._lock = threading.Lock()

    def guardar(self, audio: bytes, tasa: int) -> dict[str, Any]:
        import io
        import wave

        import numpy as np

        pcm = audio
        if audio[:4] == b"RIFF":  # ya viene como WAV
            with wave.open(io.BytesIO(audio)) as w:
                tasa = w.getframerate()
                pcm = w.readframes(w.getnframes())
        muestras = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
        pico = float(np.max(np.abs(muestras))) if len(muestras) else 0.0
        rms = float(np.sqrt(np.mean(muestras**2))) if len(muestras) else 0.0
        db = lambda v: round(20 * float(np.log10(max(v, 1.0) / 32768.0)), 1)  # noqa: E731
        saturado = float(np.mean(np.abs(muestras) >= 32000)) if len(muestras) else 0.0
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(tasa)
            w.writeframes(pcm)
        with self._lock:
            ident = self._siguiente
            self._siguiente += 1
            self._audios[ident] = buf.getvalue()
            while len(self._audios) > self._maximo:
                self._audios.popitem(last=False)
        return {"id": ident, "segundos": round(len(muestras) / tasa, 2), "pico_db": db(pico),
                "voz_db": db(rms), "saturado": round(saturado, 4)}

    def leer(self, ident: int) -> bytes | None:
        with self._lock:
            return self._audios.get(ident)


class Bus:
    def __init__(self, historial: int = 200):
        self._suscriptores: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = set()
        self._lock = threading.Lock()
        self.historial: deque[dict[str, Any]] = deque(maxlen=historial)
        self.ultimo: dict[str, dict[str, Any]] = {}  # último evento de cada tipo (estado, cerebro…)
        self._oyentes: list = []  # funciones normales (por ejemplo, el icono junto al reloj)
        self.grabaciones = Grabaciones()

    def publicar(self, tipo: str, **datos: Any) -> dict[str, Any]:
        evento = {"tipo": tipo, "t": time.time(), **datos}
        with self._lock:
            if tipo in HISTORIAL:
                self.historial.append(evento)
            elif tipo != "nivel":
                self.ultimo[tipo] = evento
            suscriptores = list(self._suscriptores)
        for oyente in list(self._oyentes):
            try:
                oyente(evento)
            except Exception:  # noqa: BLE001
                pass
        for bucle, cola in suscriptores:
            try:
                bucle.call_soon_threadsafe(_poner, cola, evento)
            except RuntimeError:  # el bucle ya cerró
                self.desuscribir(cola)
        return evento

    def al_publicar(self, funcion) -> None:
        self._oyentes.append(funcion)

    def suscribir(self, maximo: int = 500) -> asyncio.Queue:
        cola: asyncio.Queue = asyncio.Queue(maxsize=maximo)
        with self._lock:
            self._suscriptores.add((asyncio.get_running_loop(), cola))
        return cola

    def desuscribir(self, cola: asyncio.Queue) -> None:
        with self._lock:
            self._suscriptores = {s for s in self._suscriptores if s[1] is not cola}

    def foto(self) -> dict[str, Any]:
        """Todo lo necesario para pintar la ventana al abrirla."""
        with self._lock:
            return {"historial": list(self.historial), "ultimo": dict(self.ultimo)}


def _poner(cola: asyncio.Queue, evento: dict) -> None:
    if cola.full():
        if evento["tipo"] == "nivel":
            return  # los niveles de audio se pueden perder sin problema
        try:
            cola.get_nowait()
        except asyncio.QueueEmpty:
            pass
    cola.put_nowait(evento)
