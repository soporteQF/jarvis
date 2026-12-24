"""Descarga los modelos que Jarvis usa sin internet."""

from __future__ import annotations

from pathlib import Path

import httpx

from .config import Config

PALABRA = "https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/{}.onnx"
KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/{}"


def _bajar(url: str, destino: Path, mostrar=print) -> None:
    if destino.exists() and destino.stat().st_size > 0:
        mostrar(f"  ✓ {destino.name} (ya estaba)")
        return
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_suffix(destino.suffix + ".parte")
    mostrar(f"  ↓ {destino.name}…")
    with httpx.stream("GET", url, follow_redirects=True, timeout=120) as r:
        r.raise_for_status()
        with open(temporal, "wb") as f:
            for bloque in r.iter_bytes(1 << 16):
                f.write(bloque)
    temporal.replace(destino)
    mostrar(f"  ✓ {destino.name}")


def descargar_palabra(config: Config, mostrar=print) -> None:
    carpeta = config.carpeta_modelos / "palabra"
    for nombre in ("melspectrogram", "embedding_model", config.activacion.modelo):
        _bajar(PALABRA.format(nombre), carpeta / f"{nombre}.onnx", mostrar)


def descargar_kokoro(config: Config, mostrar=print) -> None:
    carpeta = config.carpeta_modelos / "kokoro"
    for nombre in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):
        _bajar(KOKORO.format(nombre), carpeta / nombre, mostrar)


def descargar_whisper(config: Config, mostrar=print) -> None:
    if config.oido.motor == "groq":
        return
    from faster_whisper import WhisperModel

    modelo = config.oido.modelo
    if modelo == "large-v3-turbo":
        modelo = "deepdml/faster-whisper-large-v3-turbo-ct2"
    mostrar(f"  ↓ Whisper {modelo} (la primera vez puede tardar)…")
    WhisperModel(modelo, device="cpu", compute_type="int8")
    mostrar(f"  ✓ Whisper {modelo}")


def descargar_despertador(config: Config, mostrar=print) -> None:
    if not config.activacion.por_transcripcion:
        return
    from faster_whisper import WhisperModel

    modelo = config.activacion.modelo_transcripcion
    mostrar(f"  ↓ Whisper {modelo} para entender 'Jarvis' en español…")
    WhisperModel(modelo, device="cpu", compute_type="int8")
    mostrar(f"  ✓ Whisper {modelo}")


def descargar_todo(config: Config, mostrar=print) -> None:
    mostrar("Detector de 'Hey Jarvis':")
    descargar_palabra(config, mostrar)
    if config.voz.motor == "kokoro" or config.voz.respaldo == "kokoro":
        mostrar("Voz local Kokoro (respaldo sin internet, ~350 MB):")
        descargar_kokoro(config, mostrar)
    descargar_despertador(config, mostrar)
    mostrar("Oído:")
    if config.oido.motor == "auto":
        from .config import llave

        if llave("GROQ_API_KEY"):
            mostrar("  ✓ Usas el oído de Groq (en la nube), no hace falta descargarlo")
            return
    descargar_whisper(config, mostrar)
