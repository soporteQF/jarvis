"""El Fire TV (Stick o Cube): control por ADB en tu wifi, como un control remoto.

Se enciende una sola vez en el Fire TV: Configuración > Mi Fire TV > Opciones para
desarrolladores > Depuración ADB. La primera vez que Jarvis se conecta, el Fire TV pregunta
"¿Permitir la depuración?": marcas "Permitir siempre desde esta computadora" y Aceptar.
La llave que usa Jarvis queda en ``datos/firetv`` y solo sirve desde tu laptop.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

from loguru import logger
from rapidfuzz import fuzz, process

from .tele import Tele, nombre_app

PUERTO_ADB = 5555
APPS_FIRE = {
    "netflix": "com.netflix.ninja",
    "youtube": "com.amazon.firetv.youtube",
    "prime video": "com.amazon.avod",
    "disney": "com.disney.disneyplus",
    "max": "com.wbd.stream",
    "spotify": "com.spotify.tv.android",
    "twitch": "tv.twitch.android.viewer",
    "crunchyroll": "com.crunchyroll.crunchyroid",
    "plex": "com.plexapp.android",
    "apple tv": "com.apple.atve.amazon.appletv",
    "paramount": "com.cbs.ott",
    "pluto": "tv.pluto.android",
    "youtube kids": "com.amazon.firetv.youtube.kids",
    "kodi": "org.xbmc.kodi",
    "vlc": "org.videolan.vlc",
}
TECLAS = {
    "prender": 224, "apagar": 223, "inicio": 3, "atras": 4, "pausa": 85, "play": 85, "siguiente": 87,
    "anterior": 88, "arriba": 19, "abajo": 20, "izquierda": 21, "derecha": 22, "ok": 23, "menu": 82,
    "subir": 24, "bajar": 25, "silenciar": 164, "adelantar": 90, "retroceder": 89, "buscar": 84,
}


def es_firetv(tele: Tele) -> bool:
    texto = f"{tele.fabricante} {tele.modelo} {tele.nombre}".lower()
    return "amazon" in texto or "fire tv" in texto or "firetv" in texto or tele.modelo.upper().startswith("AFT")


class ControlFireTV:
    def __init__(self, tele: Tele, carpeta: Path, fabrica=None):
        self.tele = tele
        self.carpeta = carpeta
        self._fabrica = fabrica  # para pruebas: devuelve un dispositivo falso
        self._dispositivo = None
        self._lock = asyncio.Lock()

    def _llaves(self):
        from adb_shell.auth.keygen import keygen
        from adb_shell.auth.sign_pythonrsa import PythonRSASigner

        self.carpeta.mkdir(parents=True, exist_ok=True)
        privada = self.carpeta / "adbkey"
        if not privada.exists():
            keygen(str(privada))
        return PythonRSASigner(Path(str(privada) + ".pub").read_text(), privada.read_text())

    async def conectar(self, espera_permiso: float = 10.0) -> None:
        """Se conecta. La primera vez espera a que aceptes el aviso en la tele."""
        async with self._lock:
            if self._dispositivo is not None and getattr(self._dispositivo, "available", True):
                return
            if self._fabrica:
                dispositivo = self._fabrica(self.tele)
                await dispositivo.connect(auth_timeout_s=espera_permiso)
            else:
                from adb_shell.adb_device_async import AdbDeviceTcpAsync

                dispositivo = AdbDeviceTcpAsync(self.tele.ip, PUERTO_ADB, default_transport_timeout_s=6)
                firmante = await asyncio.to_thread(self._llaves)
                await dispositivo.connect(rsa_keys=[firmante], auth_timeout_s=espera_permiso)
            self._dispositivo = dispositivo
            self.tele.emparejada = True

    async def shell(self, comando: str) -> str:
        await self.conectar()
        try:
            return str(await self._dispositivo.shell(comando, read_timeout_s=8) or "")
        except Exception:
            self._dispositivo = None  # se cayó la conexión: la próxima vez se reconecta
            raise

    async def tecla(self, accion: str, veces: int = 1) -> None:
        codigo = TECLAS[accion]
        veces = max(1, min(int(veces or 1), 30))
        await self.shell(" ; ".join([f"input keyevent {codigo}"] * veces))

    async def encendido(self) -> bool | None:
        try:
            salida = await self.shell("dumpsys power | grep -m1 mWakefulness=")
        except Exception:  # noqa: BLE001
            return None
        m = re.search(r"mWakefulness=(\w+)", salida)
        return None if not m else m.group(1).lower() == "awake"

    async def paquete_de(self, app: str) -> str | None:
        nombre = nombre_app(app)
        if nombre in APPS_FIRE:
            return APPS_FIRE[nombre]
        # Otra app instalada: se busca por el nombre del paquete.
        salida = await self.shell("pm list packages -3")
        paquetes = [p.removeprefix("package:").strip() for p in salida.splitlines() if p.startswith("package:")]
        if not paquetes:
            return None
        claves = [p.rsplit(".", 2)[-2] + " " + p.rsplit(".", 1)[-1] if p.count(".") >= 2 else p for p in paquetes]
        mejor = process.extractOne(nombre.replace(" ", ""), [c.replace(" ", "") for c in claves], scorer=fuzz.partial_ratio,
                                   score_cutoff=85)
        return paquetes[mejor[2]] if mejor else None

    async def abrir(self, app: str) -> bool:
        paquete = await self.paquete_de(app)
        if not paquete:
            return False
        salida = await self.shell(f"monkey -p {paquete} -c android.intent.category.LAUNCHER 1")
        if "No activities found" in salida or "Error" in salida:
            logger.info(f"Fire TV no abrió {paquete}: {salida[:200]}")
            return False
        return True

    def cerrar(self) -> None:
        d, self._dispositivo = self._dispositivo, None
        if d is not None:
            try:
                asyncio.get_running_loop().create_task(d.close())
            except RuntimeError:
                pass
