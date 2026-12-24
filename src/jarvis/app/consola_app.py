"""La "consola" de Jarvis cuando corre con ventana: en lugar de imprimir, publica
cada cosa en el bus para que la ventana la muestre, y la anota en el registro."""

from __future__ import annotations

from loguru import logger

from ..voz.compuerta import Estado
from .bus import Bus


class ConsolaApp:
    def __init__(self, bus: Bus, nombre: str = "Jarvis"):
        self.bus = bus
        self.nombre = nombre

    def titulo(self, texto: str) -> None:
        self.bus.publicar("listo", texto=texto)

    def info(self, texto: str) -> None:
        logger.info(texto)
        self.bus.publicar("info", texto=texto)

    def aviso(self, texto: str) -> None:
        logger.warning(texto)
        self.bus.publicar("aviso", texto=texto)

    def error(self, texto: str) -> None:
        logger.error(texto)
        self.bus.publicar("error", texto=texto)

    def estado(self, estado: Estado) -> None:
        self.bus.publicar("estado", estado=estado.value)

    def casi(self, puntaje: float) -> None:
        self.bus.publicar("casi", puntaje=round(puntaje, 2))

    def tu(self, texto: str, audio: dict | None = None) -> None:
        if texto.strip():
            self.bus.publicar("tu", texto=texto.strip(), **({"audio": audio} if audio else {}))

    def guardar_audio(self, audio: bytes, tasa: int) -> dict:
        return self.bus.grabaciones.guardar(audio, tasa)

    def jarvis(self, texto: str) -> None:
        if texto.strip():
            self.bus.publicar("jarvis", texto=texto.strip())

    def tarjeta(self, tarjeta: dict) -> None:
        self.bus.publicar("tarjeta", tarjeta=tarjeta)

    def jarvis_parcial(self, texto: str) -> None:
        self.bus.publicar("jarvis_parcial", texto=texto)

    def tiempos(self, etapas: dict[str, float]) -> None:
        self.bus.publicar("tiempos", etapas={k: round(v, 2) for k, v in etapas.items()})

    def atajo(self, texto: str, resultado, ms: float) -> None:
        self.bus.publicar("atajo", ok=bool(resultado.ok), ms=round(ms))

    def niveles(self, microfono: float | None = None, voz: float | None = None) -> None:
        datos = {}
        if microfono is not None:
            datos["mic"] = round(microfono, 3)
        if voz is not None:
            datos["voz"] = round(voz, 3)
        self.bus.publicar("nivel", **datos)

    def cerebro(self, motor: str | None, modelo: str | None) -> None:
        self.bus.publicar("cerebro", motor=motor, modelo=modelo)

    def oido(self, texto: str) -> None:
        self.bus.publicar("oido", texto=texto)
