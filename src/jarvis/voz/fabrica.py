"""Crea el oído (voz a texto) y la voz (texto a voz) según la configuración."""

from __future__ import annotations

import asyncio

from loguru import logger
from pipecat.transcriptions.language import Language
from pipecat.utils.text.transforms import strip_markdown

from ..config import Config, llave


def pista_oido(config: Config) -> str:
    """Contexto para Whisper en español natural. Una lista suelta de nombres (o en
    mayúsculas) le cambia el estilo y lo confunde al inicio de la frase."""
    quien = config.usuario.nombre or "Una persona"
    return (f"{quien} conversa en español con {config.nombre}, su asistente de voz. "
            f"A veces nombra: {config.oido.pistas}.")


def modelo_groq(clave: str, preferido: str) -> str:
    """Comprueba que el modelo de Groq existe; si no, usa el turbo."""
    import httpx

    try:
        r = httpx.get("https://api.groq.com/openai/v1/models", headers={"Authorization": f"Bearer {clave}"}, timeout=5)
        r.raise_for_status()
        ids = {m.get("id") for m in r.json().get("data", [])}
    except Exception:  # noqa: BLE001
        return preferido
    for candidato in (preferido, "whisper-large-v3", "whisper-large-v3-turbo"):
        if candidato in ids:
            return candidato
    return preferido


def crear_oido(config: Config):
    o = config.oido
    if o.motor in ("groq", "auto"):
        clave = llave("GROQ_API_KEY")
        if clave:
            from .oido import OidoResiliente, WhisperLocal

            modelo = modelo_groq(clave, o.modelo_nube)
            otro = "whisper-large-v3-turbo" if modelo == "whisper-large-v3" else "whisper-large-v3"
            logger.info(f"Oído: {modelo} en Groq (respaldo: {otro} y Whisper {o.modelo} en tu PC)")
            return OidoResiliente(
                api_key=clave,
                modelos=[modelo, otro],
                local=WhisperLocal(o.modelo, o.idioma or "es", pista_oido(config)),
                settings=OidoResiliente.Settings(
                    model=modelo, language=Language(o.idioma or "es"), prompt=pista_oido(config), temperature=0.0
                ),
            )
        if o.motor == "groq":
            logger.warning("Falta GROQ_API_KEY; uso Whisper local.")
    from pipecat.services.whisper.stt import WhisperSTTService

    modelo = "deepdml/faster-whisper-large-v3-turbo-ct2" if o.modelo == "large-v3-turbo" else o.modelo
    return WhisperSTTService(
        device="cpu",
        compute_type="int8",
        settings=WhisperSTTService.Settings(
            model=modelo,
            language=Language(o.idioma) if o.idioma else None,
            initial_prompt=pista_oido(config),
            no_speech_prob=0.5,
        ),
    )


async def edge_disponible(voz: str) -> bool:
    """Prueba rápida de que la voz de Edge responde (necesita internet)."""
    from .voz_edge import sintetizar

    try:
        audio = await asyncio.wait_for(sintetizar("Hola.", voz), timeout=8)
        return len(audio) > 1000
    except Exception as e:  # noqa: BLE001
        logger.warning(f"La voz de Edge no responde ({e}).")
        return False


async def crear_voz(config: Config, probar: bool = True):
    v = config.voz
    filtros = [("*", strip_markdown)]  # la IA a veces responde con formato
    motor = v.motor
    if motor == "edge" and probar and not await edge_disponible(v.edge_voz):
        if v.respaldo == "kokoro":
            logger.warning("Uso la voz local Kokoro como respaldo.")
            motor = "kokoro"
    if motor == "edge":
        from .voz_edge import EdgeTTSService, respaldo_kokoro

        carpeta = config.carpeta_modelos / "kokoro"
        respaldo = None
        if v.respaldo == "kokoro" and (carpeta / "kokoro-v1.0.onnx").exists():
            respaldo = respaldo_kokoro(str(carpeta / "kokoro-v1.0.onnx"), str(carpeta / "voices-v1.0.bin"),
                                       v.kokoro_voz, v.kokoro_velocidad)
        return EdgeTTSService(voz=v.edge_voz, velocidad=v.edge_velocidad, text_transforms=filtros, respaldo=respaldo)

    from pipecat.services.kokoro.tts import KokoroTTSService

    carpeta = config.carpeta_modelos / "kokoro"
    return KokoroTTSService(
        model_path=str(carpeta / "kokoro-v1.0.onnx"),
        voices_path=str(carpeta / "voices-v1.0.bin"),
        settings=KokoroTTSService.Settings(voice=v.kokoro_voz, language=Language.ES, speed=v.kokoro_velocidad),
        text_transforms=filtros,
    )


def grabar_segmentos(oido, guardar) -> None:
    """Guarda el audio exacto que el oído transcribió (solo en memoria), para poder
    escucharlo en la ventana y saber si el micrófono se oye bien."""
    from pipecat.frames.frames import TranscriptionFrame

    original = oido.run_stt

    async def run_stt(audio: bytes):
        try:
            info = guardar(audio, oido.segment_sample_rate)
        except Exception as e:  # noqa: BLE001
            logger.debug(f"No guardé el audio: {e}")
            info = None
        async for frame in original(audio):
            if info and isinstance(frame, TranscriptionFrame):
                frame.jarvis_audio = info
            yield frame

    oido.run_stt = run_stt
