"""Revisa que todo esté en orden y explica cómo arreglar lo que falte."""

from __future__ import annotations

import asyncio
import platform
import sys

from .config import Config
from .consola import Consola


def microfonos() -> list[tuple[int, str, int, int]]:
    import pyaudio

    pa = pyaudio.PyAudio()
    try:
        lista = []
        for i in range(pa.get_device_count()):
            d = pa.get_device_info_by_index(i)
            lista.append((i, d["name"], int(d["maxInputChannels"]), int(d["maxOutputChannels"])))
        return lista
    finally:
        pa.terminate()


def revisar(config: Config, consola: Consola) -> bool:
    ok = True

    def bien(t):
        consola.c.print(f"[green]✓[/] {t}")

    def mal(t, arreglo):
        nonlocal ok
        ok = False
        consola.c.print(f"[red]✗[/] {t}\n    [dim]→ {arreglo}[/]")

    consola.titulo("Revisión de Jarvis")
    v = sys.version_info
    if (3, 11) <= v[:2] < (3, 14):
        bien(f"Python {v.major}.{v.minor} en {platform.system()} {platform.release()}")
    else:
        mal(f"Python {v.major}.{v.minor}", "Instala Python 3.12 desde python.org")

    carpeta = config.carpeta_modelos / "palabra"
    faltan = [n for n in ("melspectrogram", "embedding_model", config.activacion.modelo)
              if not (carpeta / f"{n}.onnx").exists()]
    if faltan:
        mal("Faltan modelos de 'Hey Jarvis'", "Ejecuta: jarvis descargar")
    else:
        bien("Detector de 'Hey Jarvis' listo")

    try:
        dispositivos = microfonos()
        entradas = [d for d in dispositivos if d[2] > 0]
        if entradas:
            elegido = config.audio.microfono
            nombre = next((d[1] for d in entradas if d[0] == elegido), "el predeterminado de Windows")
            bien(f"{len(entradas)} micrófono(s); uso {nombre}")
        else:
            mal("No veo micrófonos", "Conecta uno o revisa los permisos de micrófono de Windows")
    except Exception as e:  # noqa: BLE001
        mal(f"No pude leer el audio ({e})", "Reinstala con instalar.ps1")

    from .cerebro.fabrica import elegir_cerebro

    motor, modelo, aviso = elegir_cerebro(config)
    if motor and not aviso:
        bien(f"Cerebro: {motor} con {modelo}")
    elif motor:
        bien(f"Cerebro: {motor} con {modelo} (respaldo: {aviso.split(';')[0]})")
    else:
        mal("Sin cerebro para conversar (los atajos sí funcionan)",
            "Pon GROQ_API_KEY en el archivo .env (gratis, mira el README) o instala Ollama")

    from .config import llave
    from .plataforma import obtener

    if config.oido.motor in ("auto", "groq") and llave("GROQ_API_KEY"):
        bien("Oído rápido: Whisper grande en Groq")
    else:
        bien(f"Oído: Whisper {config.oido.modelo} en tu PC (con GROQ_API_KEY sería más rápido)")

    plataforma = obtener()
    if config.manos:
        if plataforma.manos_disponibles():
            bien("Manos listas: puede manejar tus apps")
        else:
            mal("Las manos no cargaron", "Vuelve a ejecutar instalar.bat")
    if plataforma.existe_comando(config.codigo.comando_claude):
        bien("Claude Code encontrado (solo se usa cuando lo pides)")
    else:
        consola.c.print("[dim]·[/] Claude Code no está instalado (opcional, para 'trabaja en mi código')")

    if config.voz.motor == "edge":
        from .voz.fabrica import edge_disponible

        if asyncio.run(edge_disponible(config.voz.edge_voz)):
            bien(f"Voz natural: {config.voz.edge_voz}")
        else:
            mal("La voz de Edge no responde", "Revisa tu internet; mientras tanto se usa Kokoro")
    kokoro = config.carpeta_modelos / "kokoro" / "kokoro-v1.0.onnx"
    if config.voz.motor == "kokoro" or config.voz.respaldo == "kokoro":
        if kokoro.exists():
            bien("Voz local Kokoro lista")
        else:
            mal("Falta la voz local Kokoro", "Ejecuta: jarvis descargar")
    consola.c.print()
    consola.c.print("[bold green]Todo listo.[/]" if ok else "[bold yellow]Arregla lo marcado con ✗ y vuelve a revisar.[/]")
    return ok
