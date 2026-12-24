"""Punto de entrada: ``jarvis`` o ``python -m jarvis``.

  jarvis app          abre Jarvis con su ventana e icono junto al reloj
  jarvis              conversa por voz en la consola (di "Hey Jarvis")
  jarvis texto        escribe en vez de hablar (útil para probar el cerebro)
  jarvis texto --voz  escribe y Jarvis responde hablando
  jarvis descargar    baja los modelos locales
  jarvis doctor       revisa que todo esté bien
  jarvis microfonos   lista tus micrófonos y parlantes
  jarvis decir "hola" prueba la voz
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from loguru import logger

from .config import RAIZ, cargar
from .consola import Consola


def _sin_consola() -> None:
    """Con pythonw (sin ventana negra) no hay consola: la salida va a un archivo."""
    if sys.stdout is None or sys.stderr is None:
        carpeta = RAIZ / "registros"
        carpeta.mkdir(exist_ok=True)
        salida = open(carpeta / "salida.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stdout or salida
        sys.stderr = sys.stderr or salida


def _registros(detalle: bool) -> None:
    _sin_consola()
    logger.remove()
    logger.add(sys.stderr, level="DEBUG" if detalle else "WARNING")
    carpeta = RAIZ / "registros"
    carpeta.mkdir(exist_ok=True)
    logger.add(carpeta / "jarvis.log", level="DEBUG", rotation="5 MB", retention=3, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")  # tildes en la consola de Windows
        except Exception:  # noqa: BLE001
            pass
    p = argparse.ArgumentParser(prog="jarvis", description="Jarvis, tu asistente de voz")
    p.add_argument("--config", help="ruta a otro archivo de configuración")
    p.add_argument("--detalle", action="store_true", help="muestra todo lo que pasa por dentro")
    sub = p.add_subparsers(dest="comando")
    sub.add_parser("voz", help="conversa por voz en la consola (por defecto)")
    a = sub.add_parser("app", help="abre Jarvis con su ventana e icono junto al reloj")
    a.add_argument("--oculto", action="store_true", help="arranca solo junto al reloj, sin abrir la ventana")
    u = sub.add_parser("actualizar", help="termina una actualización (lo usa el botón Actualizar)")
    u.add_argument("--esperar", type=int, default=None)
    t = sub.add_parser("texto", help="escribe en vez de hablar")
    t.add_argument("--voz", action="store_true", help="Jarvis responde hablando")
    sub.add_parser("descargar", help="baja los modelos locales")
    sub.add_parser("doctor", help="revisa que todo esté bien")
    sub.add_parser("diagnostico", help="muestra qué pasó en tus últimos pedidos (para copiarlo)")
    sub.add_parser("microfonos", help="lista micrófonos y parlantes")
    d = sub.add_parser("decir", help="prueba la voz")
    d.add_argument("texto", nargs="+")
    args = p.parse_args(argv)

    _registros(args.detalle)
    try:  # una sola vez: trae tu perfil y tu minero de la versión anterior (privada) a tu laptop
        from .migracion import migrar

        migrar()
    except Exception:  # noqa: BLE001
        pass
    config = cargar(args.config)
    consola = Consola(config.nombre)
    comando = args.comando or "voz"

    try:
        if comando == "app":
            from .app.programa import correr_programa

            return correr_programa(args.config, oculto=args.oculto)
        if comando == "actualizar":
            from .app.actualizar import RAIZ as carpeta
            from .app.actualizar import bajar, terminar_instalacion

            if args.esperar is None and not bajar(carpeta):
                return 1
            return terminar_instalacion(args.esperar, carpeta)
        if comando == "descargar":
            from .descargas import descargar_todo

            descargar_todo(config, consola.info)
            consola.c.print("[bold green]Modelos listos.[/]")
        elif comando == "diagnostico":
            from .diagnostico import abrir as abrir_diagnostico

            print(abrir_diagnostico().texto())
        elif comando == "doctor":
            from .doctor import revisar

            return 0 if revisar(config, consola) else 1
        elif comando == "microfonos":
            from .doctor import microfonos

            for i, nombre, entradas, salidas in microfonos():
                tipo = " y ".join(t for t, n in (("micrófono", entradas), ("parlante", salidas)) if n)
                consola.c.print(f"[cyan]{i:>3}[/]  {nombre}  [dim]({tipo})[/]")
            consola.info("Pon el número en config/jarvis.yaml → audio.microfono / audio.parlante")
        elif comando == "decir":
            asyncio.run(_decir(config, " ".join(args.texto)))
        elif comando == "texto":
            from .asistente import correr_texto

            asyncio.run(correr_texto(config, consola, con_voz=args.voz))
        else:
            from .asistente import correr_voz

            asyncio.run(correr_voz(config, consola))
    except KeyboardInterrupt:
        consola.info("Hasta luego.")
    except Exception as e:  # noqa: BLE001
        from .cerebro.fabrica import FaltaLlave

        if isinstance(e, (FaltaLlave, FileNotFoundError)):
            consola.error(str(e))
            return 1
        logger.exception("Error")
        consola.error(f"{e}\nRevisa registros/jarvis.log o ejecuta: jarvis doctor")
        return 1
    return 0


async def _decir(config, texto: str) -> None:
    """Dice un texto con la voz configurada, directo por los parlantes."""
    import pyaudio

    if config.voz.motor == "edge":
        from .voz.voz_edge import sintetizar

        audio, tasa = await sintetizar(texto, config.voz.edge_voz, config.voz.edge_velocidad), 24000
    else:
        import numpy as np
        from kokoro_onnx import Kokoro

        carpeta = config.carpeta_modelos / "kokoro"
        k = Kokoro(str(carpeta / "kokoro-v1.0.onnx"), str(carpeta / "voices-v1.0.bin"))
        muestras, tasa = k.create(texto, voice=config.voz.kokoro_voz, lang="es", speed=config.voz.kokoro_velocidad)
        audio = (np.clip(muestras, -1, 1) * 32767).astype("int16").tobytes()
    pa = pyaudio.PyAudio()
    flujo = pa.open(format=pyaudio.paInt16, channels=1, rate=tasa, output=True,
                    output_device_index=config.audio.parlante)
    flujo.write(audio)
    flujo.close()
    pa.terminate()


if __name__ == "__main__":
    sys.exit(main())
