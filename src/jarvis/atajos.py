"""Procesador del enrutador rápido dentro de la conversación.

Va entre el agregador de turnos y la IA. Cuando terminas de hablar, mira lo que
dijiste: si es un pedido conocido lo resuelve al instante y responde con voz; si
no, deja pasar el turno a la IA. También maneja el "¿seguro?" de las acciones
riesgosas.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Callable

from loguru import logger
from pipecat.frames.frames import ErrorFrame, Frame, LLMContextFrame, TTSSpeakFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from .enrutador import interpretar, interpretar_pasos, limpiar
from .enrutador import es_no, es_si
from .habilidades import Registro, Resultado
from .voz.compuerta import OrdenJarvisFrame


def ultimo_mensaje_usuario(contexto) -> str:
    for mensaje in reversed(contexto.get_messages()):
        if not isinstance(mensaje, dict) or mensaje.get("role") != "user":
            continue
        contenido = mensaje.get("content")
        if isinstance(contenido, str):
            return contenido
        if isinstance(contenido, list):
            return " ".join(p.get("text", "") for p in contenido if isinstance(p, dict))
        return ""
    return ""


CEREBRO_CAIDO = (
    "Perdón, no pude conectarme con mi cerebro. Revisa tu internet o tu llave en el archivo punto env. "
    "Las órdenes directas, como abrir apps o el volumen, siguen funcionando."
)
# Lo que dice según por qué falló de verdad (antes todo sonaba a "revisa tu internet").
AVISOS_ERROR = {
    "limite": "Mi cerebro gratis llegó a su límite por un momento. Dame unos segundos y me lo repites.",
    "conexion": "No pude llegar a mi cerebro en la nube. Revisa el internet; las órdenes directas siguen funcionando.",
    "tiempo": "Mi cerebro tardó demasiado en contestar. ¿Me lo repites?",
    "servidor": "La nube de mi cerebro está fallando ahora mismo. Inténtalo en un momento.",
    "herramienta": "Me trabé armando esa acción. ¿Me lo repites con otras palabras?",
    "vacio": "No te entendí bien. ¿Me lo dices de otra forma?",
    "otro": "Me trabé pensando esa respuesta. ¿Me lo repites?",
}


def aviso_de_limite(espera: float | None, diario: bool) -> str:
    """El cupo gratis de la nube se acabó: cuánto falta de verdad, en palabras."""
    if not diario and (espera is None or espera < 90):
        return AVISOS_ERROR["limite"]
    if espera is None:
        cuando = "más tarde"
    elif espera < 90:
        cuando = "en un minuto"
    elif espera < 3600:
        cuando = f"en unos {round(espera / 60)} minutos"
    else:
        horas = round(espera / 3600)
        cuando = "en una hora" if horas <= 1 else f"en unas {horas} horas"
    return (f"Por ahora se me acabó el cupo gratis para pensar; vuelvo {cuando}. "
            "Mientras, las órdenes directas como abrir apps, luces o volumen siguen funcionando.")
AVISO_REPETIDO = "Sigo sin poder pensar esa. Dame unos segundos."
CEREBRO_RECHAZADO = (
    "Mi cerebro en la nube rechazó la conexión: puede que el modelo ya no exista o que la llave no sirva. "
    "Revisa la configuración. Mientras tanto sigo con las órdenes directas, como abrir apps o el volumen."
)
SIN_CEREBRO = (
    "Todavía no tengo cerebro conectado, así que por ahora solo entiendo órdenes directas, "
    "como abrir apps, el volumen o la hora. Para conversar, pon tu llave gratis de Groq en el archivo punto env."
)


MAX_RESULTADO_VIEJO = 400  # caracteres que se guardan de un resultado de herramienta de turnos anteriores


def recortar_historial(contexto, maximo: int) -> None:
    """Deja solo los últimos mensajes, empezando siempre en uno tuyo, y achica los resultados largos de
    herramientas de turnos anteriores (una página leída son miles de tokens que se reenviaban en cada
    pedido y agotaban el límite por minuto del plan gratis)."""
    mensajes = contexto.get_messages()
    cambiado = False
    if maximo > 0 and len(mensajes) > maximo:
        recorte = mensajes[-maximo:]
        while recorte and not (isinstance(recorte[0], dict) and recorte[0].get("role") == "user"):
            recorte = recorte[1:]
        if recorte:
            mensajes, cambiado = recorte, True
    ultimo_tuyo = max((i for i, m in enumerate(mensajes) if isinstance(m, dict) and m.get("role") == "user"),
                      default=-1)
    nuevos = []
    for i, m in enumerate(mensajes):
        contenido = m.get("content") if isinstance(m, dict) else None
        if (i < ultimo_tuyo and m.get("role") == "tool" and isinstance(contenido, str)
                and len(contenido) > MAX_RESULTADO_VIEJO):
            m = {**m, "content": contenido[:MAX_RESULTADO_VIEJO] + "… (recortado)"}
            cambiado = True
        nuevos.append(m)
    if cambiado:
        contexto.set_messages(nuevos)


class ProcesadorAtajos(FrameProcessor):
    def __init__(
        self,
        registro: Registro,
        *,
        al_resolver: Callable[[str, Resultado, float], None] | None = None,
        historial: int = 30,
        anotar_respuesta: bool = False,
        sin_cerebro: bool = False,
        instrucciones: Callable[[], str] | None = None,
        elegir_herramientas: bool = False,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._elegir_herramientas = elegir_herramientas
        self._ultimo_tipo_aviso: str | None = None
        # Instrucciones que cambian (la memoria, la fecha): se actualizan antes de cada respuesta.
        self._instrucciones = instrucciones
        self._instrucciones_actuales = instrucciones() if instrucciones else None
        self._registro = registro
        self._historial = historial
        # Sin voz, nadie anota en el historial lo que respondió el atajo: lo hacemos aquí.
        self._anotar = anotar_respuesta
        # Sin IA conectada, lo que no es un atajo recibe una explicación en vez de silencio.
        self._sin_cerebro = sin_cerebro
        self._ultimo_aviso_error = 0.0
        self._al_resolver = al_resolver
        self._pedidos = 0  # cuántos pedidos (turnos con texto) llegaron

    ESPERA_SIN_PEDIDO = 3.0

    async def _vigilar_turno(self, marca: int) -> None:
        """Terminaste de hablar pero no salió ningún pedido (era ruido o el oído no entendió nada):
        Jarvis vuelve a escuchar en vez de quedarse "pensando" 25 s."""
        await asyncio.sleep(self.ESPERA_SIN_PEDIDO)
        if self._pedidos == marca:
            await self.push_frame(OrdenJarvisFrame(accion="escuchar"), FrameDirection.UPSTREAM)

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        from pipecat.frames.frames import UserStoppedSpeakingFrame

        if isinstance(frame, UserStoppedSpeakingFrame) and direction == FrameDirection.DOWNSTREAM:
            self.create_task(self._vigilar_turno(self._pedidos))
        elif isinstance(frame, LLMContextFrame) and direction == FrameDirection.DOWNSTREAM:
            self._pedidos += 1
        if isinstance(frame, ErrorFrame) and direction == FrameDirection.UPSTREAM:
            await self._error_de_la_ia(frame)
            await self.push_frame(frame, direction)
            return
        if (
            isinstance(frame, LLMContextFrame)
            and direction == FrameDirection.DOWNSTREAM
            and not frame.speculation
        ):
            texto = ultimo_mensaje_usuario(frame.context)
            if await self._resolver(texto, frame.context):
                return  # resuelto sin la IA
            recortar_historial(frame.context, self._historial)
        if isinstance(frame, LLMContextFrame) and direction == FrameDirection.DOWNSTREAM:
            await self._actualizar_instrucciones()
            if self._elegir_herramientas:
                self._poner_herramientas(frame.context)
        await self.push_frame(frame, direction)

    def _poner_herramientas(self, contexto) -> None:
        """Solo las herramientas que tocan con lo que dijiste: el pedido pesa menos y no agota el cupo."""
        try:
            from .habilidades.seleccion import elegir

            nombres = elegir(self._registro, contexto.get_messages())
            contexto.set_tools(self._registro.herramientas(nombres))
        except Exception as e:  # noqa: BLE001
            logger.debug(f"No pude elegir herramientas: {e}")

    async def _actualizar_instrucciones(self) -> None:
        if self._instrucciones is None:
            return
        try:
            nuevas = self._instrucciones()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"No pude actualizar las instrucciones: {e}")
            return
        if nuevas != self._instrucciones_actuales:
            from pipecat.frames.frames import LLMUpdateSettingsFrame
            from pipecat.services.settings import LLMSettings

            self._instrucciones_actuales = nuevas
            await self.push_frame(LLMUpdateSettingsFrame(delta=LLMSettings(system_instruction=nuevas)))

    async def _error_de_la_ia(self, frame: ErrorFrame) -> None:
        """La IA falló: decir por qué de verdad, confirmar lo que sí se hizo y nunca quedarse callado."""
        from .cerebro.resiliente import clasificar

        procesador = frame.processor
        from pipecat.services.stt_service import STTService
        from pipecat.services.tts_service import TTSService

        if isinstance(procesador, (TTSService, STTService)):
            return  # una falla de la voz o del oído no es "el cerebro" (se avisa donde ocurre)
        definitivo = procesador is not None and getattr(procesador, "is_usable", True) is False
        if definitivo:
            # Llave rechazada o modelo que no existe: la IA ya no aceptará más trabajo.
            logger.error(
                f"El cerebro dejó de funcionar: {frame.error}\n"
                "Revisa cerebro.modelo en config/jarvis.yaml y tu llave en .env (jarvis doctor te ayuda)."
            )
            self._sin_cerebro = True
            await self.push_frame(TTSSpeakFrame(CEREBRO_RECHAZADO))
            return
        hecho = self._registro.ultimo_hecho
        ahora = time.monotonic()
        if hecho is not None and ahora - hecho[0] < 30:
            # La acción sí se hizo; lo que falló fue la frase de después.
            self._registro.ultimo_hecho = None
            await self.push_frame(TTSSpeakFrame(hecho[2].texto))
            return
        excepcion = getattr(frame, "exception", None)
        tipo = clasificar(excepcion if excepcion is not None else RuntimeError(str(frame.error)))
        if "timeout" in str(frame.error).lower():
            tipo = "tiempo"
        logger.warning(f"El cerebro falló ({tipo}): {frame.error}")
        repetido = tipo == self._ultimo_tipo_aviso and ahora - self._ultimo_aviso_error < 20
        self._ultimo_aviso_error, self._ultimo_tipo_aviso = ahora, tipo
        if tipo == "limite":
            from .cerebro.resiliente import es_limite_diario, espera_pedida

            causa = excepcion if excepcion is not None else getattr(procesador, "ultimo_error", None)
            texto = aviso_de_limite(espera_pedida(causa) if causa else None, bool(causa) and es_limite_diario(causa))
            await self.push_frame(TTSSpeakFrame(AVISO_REPETIDO if repetido and texto == AVISOS_ERROR["limite"] else texto))
            return
        await self.push_frame(TTSSpeakFrame(AVISO_REPETIDO if repetido else AVISOS_ERROR.get(tipo, AVISOS_ERROR["otro"])))

    async def _resolver(self, texto: str, contexto=None) -> bool:
        inicio = time.perf_counter()

        if self._registro.pendiente is not None:
            accion, self._registro.pendiente = self._registro.pendiente, None
            if es_si(texto):
                await self._responder(texto, await accion(), inicio, contexto)
                return True
            if es_no(texto) or not limpiar(texto):
                await self._responder(texto, Resultado("Entendido, no lo hago."), inicio, contexto)
                return True
            # Dijo otra cosa: se cancela lo pendiente y se atiende lo nuevo.

        # Una alarma sonando: "para", "ya", "apágala" la apagan; "pospón", "cinco minutos más" la posponen.
        avisador = getattr(self._registro, "avisador", None)
        if avisador is not None and avisador.sonando is not None and limpiar(texto):
            intencion = interpretar(texto)
            t = limpiar(texto)
            if (intencion and intencion.habilidad == "posponer_alarma") or re.search(r"\bpospon|\bminutos mas\b", t):
                minutos = intencion.argumentos.get("minutos", 10) if intencion and intencion.argumentos else 10
                await self._responder(texto, Resultado(await avisador.posponer(minutos)), inicio, contexto)
                return True
            if (intencion and intencion.habilidad in ("callar", "dormir", "apagar_alarma", "buenas_noches")) or \
                    re.fullmatch(r"(ya|ok|listo|basta|ya basta|gracias|ya estoy|ya voy|apaga|apagala|stop|detente|"
                                 r"callate|silencio|ya me levante|ya estoy despierto)( gracias)?", t):
                await self._responder(texto, Resultado(await avisador.apagar()), inicio, contexto)
                return True

        if not limpiar(texto):
            # Solo dijiste "Hey Jarvis": no hay pedido, sigue escuchando sin responder.
            await self.push_frame(OrdenJarvisFrame(accion="escuchar"), FrameDirection.UPSTREAM)
            return True

        pasos = interpretar_pasos(texto)
        if pasos:
            await self._varios_pasos(texto, pasos, inicio, contexto)
            return True

        intencion = interpretar(texto)
        if intencion is None:
            if self._sin_cerebro and limpiar(texto):
                await self._responder(texto, Resultado(SIN_CEREBRO, ok=False), inicio, contexto)
                return True
            logger.debug(f"A la IA: {limpiar(texto)!r}")
            return False

        resultado = await self._registro.ejecutar(intencion.habilidad, **intencion.argumentos)
        resultado.habilidad = intencion.habilidad
        if resultado.confirmar is not None:
            self._registro.pendiente = resultado.confirmar
        await self._responder(texto, resultado, inicio, contexto)
        return True

    async def _varios_pasos(self, texto: str, pasos, inicio: float, contexto=None) -> None:
        """Hace cada paso en orden; si uno falla o pide tu sí, se detiene ahí."""
        dichos: list[str] = []
        final = Resultado("")
        for i, paso in enumerate(pasos):
            final = await self._registro.ejecutar(paso.habilidad, **paso.argumentos)
            dichos.append(final.texto)
            if final.confirmar is not None:
                self._registro.pendiente = final.confirmar
                break
            if not final.ok:
                break
            if i < len(pasos) - 1:
                await asyncio.sleep(0.6)  # que la ventana anterior alcance a abrirse
        # Solo se dice lo importante: los "Abriendo X" intermedios sobran si el último salió bien.
        hablado = final.texto if final.ok and final.confirmar is None else " ".join(d for d in dichos if d)
        await self._responder(texto, Resultado(hablado, ok=final.ok, datos=final.datos), inicio, contexto)

    async def _responder(self, texto: str, resultado: Resultado, inicio: float, contexto=None) -> None:
        ms = (time.perf_counter() - inicio) * 1000
        logger.info(f"Atajo en {ms:.0f} ms: {texto!r} -> {resultado.texto!r}")
        if self._al_resolver:
            self._al_resolver(texto, resultado, ms)
        if resultado.control == "callar":
            await self.broadcast_interruption()
            await self.push_frame(OrdenJarvisFrame(accion="escuchar"), FrameDirection.UPSTREAM)
            return
        if resultado.texto:
            await self.push_frame(TTSSpeakFrame(resultado.texto))
            if self._anotar and contexto is not None:
                contexto.add_message({"role": "assistant", "content": resultado.texto})
        if resultado.control == "dormir":
            await self.push_frame(OrdenJarvisFrame(accion="dormir"), FrameDirection.UPSTREAM)



class NuncaCallado(FrameProcessor):
    """Va después de la IA. Si una herramienta se ejecutó y la IA terminó sin decir nada, confirma en voz
    lo que se hizo (gpt-oss a veces responde vacío después de usar una herramienta)."""

    def __init__(self, registro: Registro, **kwargs):
        super().__init__(**kwargs)
        self._registro = registro
        self._texto = 0
        self._llamadas = 0
        self._tras_herramienta: float | None = None

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        from pipecat.frames.frames import (
            FunctionCallResultFrame, FunctionCallsStartedFrame, LLMFullResponseEndFrame, LLMFullResponseStartFrame,
            LLMTextFrame,
        )

        await super().process_frame(frame, direction)
        if isinstance(frame, FunctionCallResultFrame) and direction == FrameDirection.DOWNSTREAM:
            texto = self._registro.para_decir.pop(frame.tool_call_id, None)
            await self.push_frame(frame, direction)
            if texto:
                # La acción ya se explica sola: se dice directo, sin otra vuelta de la IA.
                self._registro.ultimo_hecho = None
                self._tras_herramienta = None
                await self.push_frame(TTSSpeakFrame(texto))
            return
        # Los contadores se reinician al terminar cada respuesta (el aviso de herramienta es urgente y
        # puede llegar antes que el inicio de la respuesta).
        if isinstance(frame, LLMFullResponseStartFrame):
            pass
        elif isinstance(frame, LLMTextFrame) and frame.text.strip():
            self._texto += 1
        elif isinstance(frame, FunctionCallsStartedFrame):
            self._llamadas += 1
            self._tras_herramienta = time.monotonic()
        elif isinstance(frame, LLMFullResponseEndFrame) and direction == FrameDirection.DOWNSTREAM:
            await self.push_frame(frame, direction)
            if self._texto:
                self._tras_herramienta = None
            elif not self._llamadas and self._tras_herramienta is not None:
                hecho = self._registro.ultimo_hecho
                if hecho is not None and hecho[0] >= self._tras_herramienta - 1:
                    self._registro.ultimo_hecho = None
                    await self.push_frame(TTSSpeakFrame(hecho[2].texto))
                self._tras_herramienta = None
            self._texto, self._llamadas = 0, 0
            return
        await self.push_frame(frame, direction)
