"""Hace sonar las alarmas, temporizadores y recordatorios a su hora.

Corre dentro de Jarvis (también con la ventana cerrada, desde la bandeja). Si la laptop
está suspendida, Windows la despierta un minuto antes con una tarea programada
(ver ``Plataforma.programar_despertar``); apagada o en hibernación, no hay forma.
"""

from __future__ import annotations

import asyncio
import io
import math
import time
import wave
from datetime import datetime
from zoneinfo import ZoneInfo

from loguru import logger

from .agenda import Agenda, Aviso

PERDIDA = 15 * 60  # una alarma con más de 15 min de atraso ya no suena (la laptop estaba apagada)
MAX_SONANDO = 10 * 60


def sonido_alarma(tasa: int = 22050) -> bytes:
    """Un timbre suave de tres notas que sube, con pausa, en WAV."""
    import numpy as np

    partes = []
    for frecuencia in (660.0, 880.0, 1046.5):
        t = np.arange(int(tasa * 0.22)) / tasa
        envolvente = np.minimum(1, t * 40) * np.exp(-t * 5)
        partes.append(0.45 * envolvente * np.sin(2 * math.pi * frecuencia * t))
        partes.append(np.zeros(int(tasa * 0.06)))
    partes.append(np.zeros(int(tasa * 0.9)))
    muestras = (np.concatenate(partes) * 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(tasa)
        w.writeframes(muestras.tobytes())
    return buf.getvalue()


def clave_despertar(aviso: Aviso) -> str:
    return f"jarvis-aviso-{aviso.id}"


class Avisador:
    def __init__(self, agenda: Agenda, plataforma, zona: str, decir, orden=None, publicar=None, resumen=None,
                 nombre: str = ""):
        self.agenda = agenda
        self.plataforma = plataforma
        self.zona = zona
        self._decir = decir  # async (texto) -> None
        self._orden = orden  # async (accion de la compuerta) -> None
        self._publicar = publicar or (lambda *a, **k: None)
        self._resumen = resumen  # async () -> str | None: resumen de la mañana
        self.nombre = nombre
        self.sonando: Aviso | None = None
        self._desde = 0.0
        self._ultimo_toque = 0.0
        self._inicio = True

    def sincronizar(self) -> None:
        """Al arrancar: que cada alarma futura tenga su despertar de la laptop programado."""
        for aviso in self.agenda.activos():
            if aviso.tipo in ("alarma", "temporizador") and aviso.momento and aviso.momento - time.time() > 120:
                self._actualizar_despertar(aviso)

    # ------------------------------------------------------------ bucle
    async def correr(self, cada: float = 1.0) -> None:
        while True:
            try:
                await self.revisar()
            except Exception as e:  # noqa: BLE001
                logger.warning(f"Avisador: {e}")
            await asyncio.sleep(cada)

    async def revisar(self, ahora: float | None = None) -> None:
        ahora = ahora or time.time()
        if self.sonando is not None:
            if ahora - self._desde > MAX_SONANDO:
                await self.apagar(automatico=True)
            elif self._orden and ahora - self._ultimo_toque > 5:
                self._ultimo_toque = ahora
                await self._orden("despertar_silencioso")  # que te escuche decir "apágala" sin "Jarvis"
            return
        perdidos = []
        for aviso in self.agenda.vencidos(ahora):
            atraso = ahora - (aviso.momento or ahora)
            if atraso > PERDIDA:
                perdidos.append(aviso)
                self.agenda.avisado(aviso, self.zona)
                continue
            if aviso.tipo == "recordatorio":
                await self._recordar(aviso)
            else:
                await self._sonar(aviso)
                break  # una alarma a la vez
        if perdidos:
            textos = [a.texto for a in perdidos if a.tipo == "recordatorio" and a.texto]
            alarmas = [a for a in perdidos if a.tipo != "recordatorio"]
            partes = []
            if textos:
                partes.append("Mientras la laptop estaba apagada tenías que: " + "; ".join(textos[:4]) + ".")
            if alarmas:
                partes.append(f"No pude sonar {len(alarmas)} alarma" + ("s" if len(alarmas) > 1 else "") +
                              " porque la laptop estaba apagada o suspendida.")
            if partes:
                self._publicar("aviso", texto=" ".join(partes))
                await self._decir(" ".join(partes))
        self._inicio = False

    # ------------------------------------------------------------ avisos
    async def _recordar(self, aviso: Aviso) -> None:
        self.agenda.avisado(aviso, self.zona)
        await asyncio.to_thread(self.plataforma.sonido_aviso)
        if aviso.texto:
            texto = f"{self.nombre}, te recuerdo: {aviso.texto}." if self.nombre else f"Te recuerdo: {aviso.texto}."
        else:
            texto = f"{self.nombre}, tenías un recordatorio." if self.nombre else "Tenías un recordatorio."
        self._publicar("aviso", texto=texto, clase="recordatorio", id=aviso.id)
        await self._decir(texto)

    async def _sonar(self, aviso: Aviso) -> None:
        self.sonando = aviso
        self._desde = time.time()
        self._ultimo_toque = 0.0
        hora = datetime.now(ZoneInfo(self.zona))
        if aviso.tipo == "temporizador":
            texto = f"Se acabó el tiempo{': ' + aviso.texto if aviso.texto else ''}."
        else:
            saludo = "Buenos días" if 4 <= hora.hour < 12 else "Buenas tardes" if hora.hour < 19 else "Buenas noches"
            texto = f"{saludo}{', ' + self.nombre if self.nombre else ''}. Son las {hora.hour}:{hora.minute:02d}." + (
                f" {aviso.texto}." if aviso.texto and aviso.texto.lower() not in ("alarma", "despertar") else "")
        self._publicar("alarma", texto=texto, id=aviso.id, clase=aviso.tipo)
        if self._orden:
            await self._orden("despertar_silencioso")
        await self._decir(texto + " Di apágala o pospón.")
        await asyncio.sleep(3.5)
        if self.sonando is aviso:
            await asyncio.to_thread(self.plataforma.sonar_alarma, True)

    async def apagar(self, automatico: bool = False) -> str:
        aviso, self.sonando = self.sonando, None
        await asyncio.to_thread(self.plataforma.sonar_alarma, False)
        if aviso is None:
            return "No hay ninguna alarma sonando."
        self.agenda.avisado(aviso, self.zona)
        self._actualizar_despertar(aviso)
        self._publicar("alarma_fin", id=aviso.id)
        if automatico:
            return "Apagué la alarma."
        hora = datetime.now(ZoneInfo(self.zona))
        if aviso.tipo == "alarma" and 4 <= hora.hour < 12 and self._resumen is not None:
            try:
                resumen = await self._resumen()
            except Exception as e:  # noqa: BLE001
                logger.warning(f"Resumen de la mañana: {e}")
                resumen = None
            if resumen:
                return "Listo. " + resumen
        return "Listo, alarma apagada."

    async def posponer(self, minutos: int = 10) -> str:
        aviso, self.sonando = self.sonando, None
        await asyncio.to_thread(self.plataforma.sonar_alarma, False)
        if aviso is None:
            return "No hay ninguna alarma sonando."
        minutos = max(1, min(int(minutos or 10), 60))
        nuevo = time.time() + minutos * 60
        if aviso.repetir:
            # Una alarma diaria no cambia su hora de siempre: se crea un aviso suelto para el pospuesto.
            self.agenda.avisado(aviso, self.zona)
            self._actualizar_despertar(aviso)
            extra = self.agenda.agregar("alarma", aviso.texto, datetime.fromtimestamp(nuevo, ZoneInfo(self.zona)))
            self._actualizar_despertar(extra)
        else:
            self.agenda.mover(aviso.id, nuevo, pospuesto=True)
            self._actualizar_despertar(self.agenda.obtener(aviso.id))
        self._publicar("alarma_fin", id=aviso.id)
        return f"Te la pospongo {minutos} minutos."

    def _actualizar_despertar(self, aviso: Aviso | None) -> None:
        """Mantiene al día la tarea que despierta la laptop para esta alarma."""
        if aviso is None:
            return
        actual = self.agenda.obtener(aviso.id)
        try:
            if actual is None or actual.hecho or not actual.momento:
                self.plataforma.quitar_despertar(clave_despertar(aviso))
            else:
                self.plataforma.programar_despertar(clave_despertar(actual),
                                                    datetime.fromtimestamp(actual.momento, ZoneInfo(self.zona)),
                                                    actual.repetir)
        except Exception as e:  # noqa: BLE001
            logger.debug(f"Despertar de la laptop: {e}")
