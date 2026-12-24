"""Arma y corre a Jarvis: la tubería de voz completa y el modo texto.

Voz:   micrófono -> compuerta (Hey Jarvis) -> Whisper -> turnos (Silero + Smart Turn)
       -> atajos rápidos -> IA con herramientas -> voz -> parlantes
Texto: teclado -> atajos rápidos -> IA con herramientas -> pantalla (y voz si quieres)
"""

from __future__ import annotations

import asyncio
import sys

from loguru import logger
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.frames.frames import EndWorkerFrame, Frame, LLMMessagesAppendFrame, StartFrame, TTSSpeakFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.utils.types import NOT_GIVEN
from pipecat.workers.runner import WorkerRunner

from .atajos import NuncaCallado, ProcesadorAtajos
from .cerebro.fabrica import crear_llm, elegir_cerebro
from .config import Config
from .consola import Consola
from .espias import EspiaRespuesta, EspiaUsuario
from .habilidades.fabrica import crear_registro
from .persona import instrucciones
from .niveles import ObservadorNiveles
from .voz.filtro import FiltroOido
from .tiempos import ObservadorTiempos
from .plataforma import Plataforma
from .plataforma import obtener as obtener_plataforma


def saludo(config: Config) -> str:
    from datetime import datetime
    from zoneinfo import ZoneInfo

    hora = datetime.now(ZoneInfo(config.usuario.zona_horaria)).hour
    parte = "Buenos días" if 5 <= hora < 12 else ("Buenas tardes" if hora < 19 else "Buenas noches")
    quien = f", {config.usuario.tratamiento}" if config.usuario.tratamiento else ""
    return f"{parte}{quien}. {config.nombre} en línea."


def abrir_memoria(config: Config):
    if not config.memoria:
        return None
    from .memoria import abrir

    try:
        return abrir()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Sin memoria: {e}")
        return None


def armar_cerebro(config: Config, plataforma: Plataforma, consola: Consola, llm=None, anotar=False, memoria=None):
    """Registro de habilidades, IA, contexto y atajos: lo común a voz y texto."""
    from .enrutador import poner_nombre

    poner_nombre(config.nombre)
    memoria = memoria if memoria is not None else abrir_memoria(config)
    registro, buscador = crear_registro(config, plataforma, memoria)
    if hasattr(consola, "tarjeta"):
        registro.al_tarjeta = consola.tarjeta
    if llm is None:
        motor, modelo, aviso = elegir_cerebro(config)
        if aviso:
            consola.aviso(aviso)
        if motor:
            consola.info(f"Cerebro: {motor} ({modelo})")
            llm = crear_llm(config, instrucciones(config, memoria=memoria), motor, modelo)
        if hasattr(consola, "cerebro"):
            consola.cerebro(motor, modelo)
    herramientas = registro.herramientas() if config.cerebro.herramientas else NOT_GIVEN
    contexto = LLMContext(tools=herramientas)
    atajos = ProcesadorAtajos(
        registro,
        al_resolver=consola.atajo,
        historial=config.cerebro.historial,
        anotar_respuesta=anotar,
        sin_cerebro=llm is None,
        instrucciones=(lambda: instrucciones(config, memoria=memoria)) if memoria is not None and llm else None,
        elegir_herramientas=bool(config.cerebro.herramientas and llm is not None),
    )
    atajos.memoria = memoria
    return registro, buscador, llm, contexto, atajos


def anotando(mostrar, memoria, rol: str):
    """Muestra y además deja lo dicho en el historial (para "¿qué te pedí ayer?")."""
    if memoria is None:
        return mostrar

    def funcion(texto: str, **extra):
        try:
            memoria.anotar(rol, texto)
        except Exception as e:  # noqa: BLE001
            logger.debug(f"No anoté en el historial: {e}")
        return mostrar(texto, **extra)

    return funcion


class Controles:
    """Órdenes que llegan desde la ventana (escribir, despertar, silenciar, callar)."""

    def __init__(self):
        self.cola: asyncio.Queue = asyncio.Queue()
        self.silenciado = False
        self.memoria = None
        self.avisador = None  # alarmas: lo pone la tubería de voz

    def enviar(self, orden: str, valor=None) -> None:
        self.cola.put_nowait((orden, valor))

    async def atender(self, worker: PipelineWorker, consola) -> None:
        from .voz.compuerta import OrdenJarvisFrame

        if self.silenciado:  # tras un reinicio, el micrófono sigue como lo dejaste
            await worker.queue_frame(OrdenJarvisFrame(accion="silenciar"))
        while True:
            orden, valor = await self.cola.get()
            try:
                if orden == "detener":
                    await worker.queue_frame(EndWorkerFrame())
                    return
                if orden == "texto" and str(valor or "").strip():
                    texto = str(valor).strip()
                    anotando(consola.tu, self.memoria, "tu")(texto)
                    await worker.queue_frames([
                        OrdenJarvisFrame(accion="pensar"),
                        LLMMessagesAppendFrame(messages=[{"role": "user", "content": texto}], run_llm=True),
                    ])
                elif orden == "alarma" and self.avisador is not None:
                    texto = await (self.avisador.posponer() if valor == "posponer" else self.avisador.apagar())
                    if hasattr(consola, "jarvis"):
                        consola.jarvis(texto)
                    await worker.queue_frames([TTSSpeakFrame(texto)])
                elif orden in ("despertar", "dormir", "callar"):
                    await worker.queue_frame(OrdenJarvisFrame(accion=orden))
                elif orden == "silenciar":
                    self.silenciado = bool(valor)
                    await worker.queue_frame(
                        OrdenJarvisFrame(accion="silenciar" if self.silenciado else "activar_microfono")
                    )
                    if hasattr(consola, "bus"):
                        consola.bus.publicar("microfono", silenciado=self.silenciado)
            except Exception as e:  # noqa: BLE001
                logger.exception(f"Orden {orden} falló: {e}")


async def correr_voz(config: Config, consola: Consola, controles: Controles | None = None) -> None:
    from pipecat.transports.local.audio import LocalAudioTransport, LocalAudioTransportParams

    from .voz import sonidos
    from .voz.compuerta import CompuertaActivacion
    from .voz.fabrica import crear_oido, crear_voz
    from .voz.palabra_clave import DetectorPalabraClave

    plataforma = obtener_plataforma()
    registro, buscador, llm, contexto, atajos = armar_cerebro(config, plataforma, consola)
    precarga = asyncio.create_task(buscador.precargar())

    consola.info("Cargando el detector de 'Hey Jarvis'…")
    a = config.activacion
    detector = DetectorPalabraClave(config.carpeta_modelos / "palabra", a.modelo, a.umbral)
    from .config import llave

    hay_groq = bool(llave("GROQ_API_KEY"))
    if config.oido.motor in ("auto", "groq") and hay_groq:
        consola.info("Oído: Whisper grande en Groq (rápido).")
        if hasattr(consola, "oido"):
            consola.oido("Groq · Whisper grande")
    else:
        if hasattr(consola, "oido"):
            consola.oido(f"Tu PC · Whisper {config.oido.modelo}")
        consola.info(f"Oído: Whisper {config.oido.modelo} en tu PC… la primera vez tarda en descargarse.")
        if hay_groq:
            consola.aviso("Tienes llave de Groq: pon 'motor: auto' en la sección oido de config\\jarvis.yaml "
                          "para que te entienda más rápido.")
    oido = await asyncio.to_thread(crear_oido, config)
    if hasattr(consola, "guardar_audio"):
        from .voz.fabrica import grabar_segmentos

        grabar_segmentos(oido, consola.guardar_audio)
    despertador = None
    if a.por_transcripcion:
        try:
            from .voz.despertador import crear_despertador

            despertador = await asyncio.to_thread(crear_despertador, a.modelo_transcripcion, config.nombre)
        except Exception as e:  # noqa: BLE001
            consola.aviso(f"El segundo detector de 'Jarvis' no cargó ({e}); sigo solo con 'Hey Jarvis'.")
    consola.info("Preparando la voz…")
    voz = await crear_voz(config)
    if hasattr(consola, "bus"):
        from .voz.voz_edge import EdgeTTSService as _Edge

        nombre_voz = config.voz.edge_voz if isinstance(voz, _Edge) else f"Kokoro · {config.voz.kokoro_voz}"
        consola.bus.publicar("voz", texto=nombre_voz)

    transporte = LocalAudioTransport(
        LocalAudioTransportParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            input_device_index=config.audio.microfono,
            output_device_index=config.audio.parlante,
        )
    )
    compuerta = CompuertaActivacion(
        detector,
        segundos_conversacion=a.segundos_conversacion,
        interrupcion=a.interrupcion,
        reproductor=sonidos.Reproductor(a.sonidos, config.audio.parlante),
        al_cambiar=consola.estado,
        despierto_al_iniciar=True,
        despertador=despertador,
        al_casi=consola.casi,
        al_pedido=consola.tu,
        mejorar_pedido=getattr(oido, "transcribir_pcm", None),
    )
    from .voz.turnos import estrategias_de_turno

    usuario, asistente = LLMContextAggregatorPair(
        contexto,
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(params=PARAMETROS_VAD), user_turn_strategies=estrategias_de_turno()
        ),
    )
    pipeline = Pipeline(
        [
            transporte.input(),
            compuerta,
            oido,
            FiltroOido(),
            EspiaUsuario(anotando(consola.tu, atajos.memoria, "tu")),
            usuario,
            atajos,
            *([llm, NuncaCallado(registro)] if llm else []),
            EspiaRespuesta(anotando(consola.jarvis, atajos.memoria, "jarvis"), getattr(consola, "jarvis_parcial", None)),
            voz,
            transporte.output(),
            asistente,
        ]
    )
    if llm is not None:
        avisar_espera(llm, voz)
    from .diagnostico import ObservadorDiagnostico
    from .diagnostico import abrir as abrir_diagnostico

    diagnostico = abrir_diagnostico()
    if llm is not None and hasattr(llm, "al_cupo"):
        llm.al_cupo = diagnostico.nuevo_cupo
    mostrar_tiempos = consola.tiempos

    def tiempos(etapas):
        diagnostico.tiempos(etapas)
        mostrar_tiempos(etapas)

    al_resolver = atajos._al_resolver

    def atajo(texto, resultado, ms):
        diagnostico.atajo(getattr(resultado, "habilidad", "") or "directo", bool(resultado.ok))
        if al_resolver:
            al_resolver(texto, resultado, ms)

    atajos._al_resolver = atajo
    worker = PipelineWorker(
        pipeline,
        idle_timeout_secs=None,  # Jarvis queda prendido hasta que lo cierres
        params=PipelineParams(audio_in_sample_rate=16000, enable_metrics=True),
        observers=[
            ObservadorTiempos(tiempos),
            ObservadorDiagnostico(diagnostico, oido),
            *([ObservadorNiveles(consola.niveles)] if hasattr(consola, "niveles") else []),
        ],
    )
    runner = WorkerRunner(handle_sigint=sys.platform != "win32" and controles is None)
    await runner.add_workers(worker)
    await precarga
    from .voz.voz_edge import EdgeTTSService

    if isinstance(voz, EdgeTTSService):
        asyncio.create_task(voz.precalentar([saludo(config), *FRASES_COMUNES]))
    consola.titulo(f"{config.nombre} listo · di \"Hey Jarvis\" · Ctrl+C para salir")
    await worker.queue_frames([TTSSpeakFrame(saludo(config))])
    if controles is not None:
        controles.memoria = atajos.memoria
    avisos = arrancar_avisador(config, plataforma, registro, worker, consola, controles)
    atender = asyncio.create_task(controles.atender(worker, consola)) if controles is not None else None
    try:
        await runner.run()
    finally:
        for tarea in (atender, avisos):
            if tarea is not None:
                tarea.cancel()
        try:
            plataforma.sonar_alarma(False)
        except Exception:  # noqa: BLE001
            pass


def arrancar_avisador(config: Config, plataforma, registro, worker, consola, controles=None):
    """Alarmas, temporizadores y recordatorios: suenan aunque la ventana esté cerrada."""
    if getattr(registro, "agenda", None) is None:
        return None
    from .avisador import Avisador
    from .voz.compuerta import OrdenJarvisFrame

    async def decir(texto: str) -> None:
        if hasattr(consola, "jarvis"):
            consola.jarvis(texto)
        await worker.queue_frames([TTSSpeakFrame(texto)])

    async def orden(accion: str) -> None:
        await worker.queue_frame(OrdenJarvisFrame(accion=accion))

    async def resumen() -> str | None:
        r = await registro.resumen_del_dia()
        return r.texto if r.ok else None

    publicar = consola.bus.publicar if hasattr(consola, "bus") else None
    avisador = Avisador(registro.agenda, plataforma, config.usuario.zona_horaria, decir, orden, publicar, resumen,
                        nombre=config.usuario.tratamiento or config.usuario.nombre)
    registro.avisador = avisador
    if controles is not None:
        controles.avisador = avisador
    asyncio.get_running_loop().run_in_executor(None, avisador.sincronizar)
    return asyncio.create_task(avisador.correr())


# Detector de voz: algo más sensible que el de fábrica (los micrófonos de laptop son bajitos)
# y tolera las dudas normales sin partir la frase en pedazos (ver voz/turnos.py).
from .voz.turnos import PARAMETROS_VAD_NUEVOS as PARAMETROS_VAD  # noqa: E402

LENTAS = {"buscar_en_internet", "clima", "ver_pantalla", "buscar_youtube"}
FRASES_COMUNES = [
    "Un momento.", "Déjame ver.", "Dame un segundo.", "Ya te digo.", "Listo.", "Hecho.", "Siguiente.",
    "Anterior.", "Silenciado.", "Sonido activado.", "Aquí estaré.", "Entendido, no lo hago.",
    "Abriendo Spotify.", "Abriendo YouTube.", "Abriendo Visual Studio Code.", "Abriendo Google Chrome.",
]


def avisar_espera(llm, voz, cada: float = 12.0) -> None:
    """Si la IA usa una herramienta que tarda, Jarvis dice una frase corta para que no
    haya silencio (mejora mucho la sensación de rapidez)."""
    import random
    import time

    frases = ["Un momento.", "Déjame ver.", "Dame un segundo.", "Ya te digo."]
    ultimo = [0.0]

    @llm.event_handler("on_function_calls_started")
    async def _al_usar_herramientas(servicio, llamadas):
        if not any(c.function_name in LENTAS for c in llamadas):
            return
        if time.monotonic() - ultimo[0] < cada:
            return
        ultimo[0] = time.monotonic()
        await voz.queue_frame(TTSSpeakFrame(random.choice(frases), append_to_context=False))


class EntradaTeclado(FrameProcessor):
    """Lee lo que escribes y lo manda como si lo hubieras dicho."""

    def __init__(self, consola: Consola, lineas: list[str] | None = None, **kwargs):
        super().__init__(**kwargs)
        self._consola = consola
        self._lineas = lineas  # para pruebas: lista fija en lugar del teclado
        self._tarea = None
        # Se marca cuando Jarvis terminó de responder, para leer la siguiente línea.
        self.respondio = asyncio.Event()
        self.memoria = None

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        await self.push_frame(frame, direction)
        if isinstance(frame, StartFrame) and self._tarea is None:
            self._tarea = self.create_task(self._leer())

    async def _leer(self) -> None:
        bucle = asyncio.get_running_loop()
        fuente = iter(self._lineas) if self._lineas is not None else None
        while True:
            if fuente is not None:
                linea = next(fuente, None)
                if linea is None:
                    await asyncio.sleep(0.5)
                    await self.push_frame(EndWorkerFrame())
                    return
            else:
                try:
                    linea = await bucle.run_in_executor(None, input, "\nTú: ")
                except (EOFError, KeyboardInterrupt):
                    await self.push_frame(EndWorkerFrame())
                    return
            linea = linea.strip()
            if linea.lower() in ("salir", "exit", "quit"):
                await self.push_frame(EndWorkerFrame())
                return
            if not linea:
                continue
            self.respondio.clear()
            if self.memoria is not None:
                self.memoria.anotar("tu", linea)
            await self.push_frame(
                LLMMessagesAppendFrame(messages=[{"role": "user", "content": linea}], run_llm=True)
            )
            try:
                await asyncio.wait_for(self.respondio.wait(), timeout=90)
            except TimeoutError:
                self._consola.aviso("Jarvis no respondió a tiempo.")


async def correr_texto(
    config: Config,
    consola: Consola,
    con_voz: bool = False,
    lineas: list[str] | None = None,
    plataforma: Plataforma | None = None,
    llm=None,
) -> None:
    plataforma = plataforma or obtener_plataforma()
    _, buscador, llm, contexto, atajos = armar_cerebro(
        config, plataforma, consola, llm=llm, anotar=not con_voz
    )
    await buscador.precargar()
    usuario, asistente = LLMContextAggregatorPair(contexto)
    entrada = EntradaTeclado(consola, lineas)
    entrada.memoria = atajos.memoria

    def mostrar(texto: str) -> None:
        anotando(consola.jarvis, atajos.memoria, "jarvis")(texto)
        entrada.respondio.set()

    def atajo(texto, resultado, ms) -> None:
        consola.atajo(texto, resultado, ms)
        if not resultado.texto:
            entrada.respondio.set()

    atajos._al_resolver = atajo
    procesadores = [entrada, usuario, atajos, *([llm, NuncaCallado(atajos._registro)] if llm else []), EspiaRespuesta(mostrar)]
    if con_voz:
        from pipecat.transports.local.audio import LocalAudioTransport, LocalAudioTransportParams

        from .voz.fabrica import crear_voz

        transporte = LocalAudioTransport(LocalAudioTransportParams(audio_out_enabled=True))
        procesadores += [await crear_voz(config), transporte.output()]
    procesadores.append(asistente)

    worker = PipelineWorker(Pipeline(procesadores), idle_timeout_secs=None, params=PipelineParams())
    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    consola.titulo(f"{config.nombre} · modo texto · escribe 'salir' para terminar")
    try:
        await runner.run()
    except asyncio.CancelledError:  # pragma: no cover
        logger.debug("Modo texto cancelado")
