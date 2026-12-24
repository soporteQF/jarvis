"""La tele: la encuentra en tu wifi, averigua qué sistema tiene y la controla.

- Google TV / Android TV (muchas Hisense nuevas): control completo con el protocolo del
  control remoto de Google (el mismo de la app Google TV). La primera vez la tele muestra un
  código que escribes en la ventana de Jarvis.
- VIDAA (el sistema propio de Hisense): prender con Wake-on-LAN y abrir Netflix o YouTube con
  DIAL. Apagar y el volumen en VIDAA usan un protocolo cerrado de Hisense que no está soportado.
"""

from __future__ import annotations

import asyncio
import re
import socket
import subprocess
import sys
from dataclasses import asdict, dataclass
from urllib.parse import urlparse
from xml.etree import ElementTree

import httpx
from loguru import logger

SSDP = ("239.255.255.250", 1900)
BUSQUEDAS = ["urn:dial-multiscreen-org:service:dial:1", "urn:schemas-upnp-org:device:MediaRenderer:1"]

APPS_ANDROID = {
    "netflix": "com.netflix.ninja",
    "youtube": "com.google.android.youtube.tv",
    "prime video": "com.amazon.amazonvideo.livingroom",
    "disney": "com.disney.disneyplus",
    "max": "com.wbd.stream",
    "spotify": "com.spotify.tv.android",
    "crunchyroll": "com.crunchyroll.crunchyroid",
    "twitch": "tv.twitch.android.app",
    "youtube music": "com.google.android.youtube.tvmusic",
    "plex": "com.plexapp.android",
    "apple tv": "com.apple.atve.androidtv.appletv",
    "paramount": "com.cbs.ott",
    "star": "com.disney.disneyplus",
}
APPS_DIAL = {"netflix": "Netflix", "youtube": "YouTube", "prime video": "AmazonInstantVideo", "disney": "DisneyPlus"}
SINONIMOS_APP = {"amazon": "prime video", "prime": "prime video", "disney plus": "disney", "disney+": "disney",
                 "hbo": "max", "hbo max": "max", "you tube": "youtube"}


@dataclass
class Tele:
    ip: str
    nombre: str = "Tele"
    fabricante: str = ""
    modelo: str = ""
    sistema: str = "desconocido"  # googletv | vidaa | desconocido
    mac: str = ""
    dial: str = ""  # dirección DIAL para abrir apps
    emparejada: bool = False

    def para_guardar(self) -> dict:
        return asdict(self)


def nombre_app(texto: str) -> str:
    from ..texto import normalizar

    t = normalizar(texto).strip()
    return SINONIMOS_APP.get(t, t)


# ------------------------------------------------------------------ descubrimiento
class _SSDP(asyncio.DatagramProtocol):
    def __init__(self):
        self.respuestas: list[tuple[str, dict]] = []

    def datagram_received(self, data: bytes, addr) -> None:
        cabeceras = {}
        for linea in data.decode("utf-8", "replace").split("\r\n")[1:]:
            if ":" in linea:
                k, v = linea.split(":", 1)
                cabeceras[k.strip().lower()] = v.strip()
        if "location" in cabeceras:
            self.respuestas.append((addr[0], cabeceras))


async def buscar_teles(segundos: float = 3.0, destino: tuple[str, int] = SSDP) -> list[Tele]:
    """Pregunta por SSDP quién hay en la red y se queda con los televisores."""
    bucle = asyncio.get_running_loop()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    sock.bind(("0.0.0.0", 0))
    transporte, protocolo = await bucle.create_datagram_endpoint(_SSDP, sock=sock)
    try:
        for _ in range(2):
            for st in BUSQUEDAS:
                pedido = (f"M-SEARCH * HTTP/1.1\r\nHOST: {destino[0]}:{destino[1]}\r\nMAN: \"ssdp:discover\"\r\n"
                          f"MX: 2\r\nST: {st}\r\n\r\n")
                transporte.sendto(pedido.encode(), destino)
            await asyncio.sleep(segundos / 2)
    finally:
        transporte.close()
    vistos: dict[str, Tele] = {}
    async with httpx.AsyncClient(timeout=3) as cliente:
        for ip, cab in protocolo.respuestas:
            ubicacion = cab["location"]
            if ip in vistos and vistos[ip].dial:
                continue
            try:
                r = await cliente.get(ubicacion)
            except httpx.HTTPError:
                continue
            tele = _leer_descripcion(ip, r.text, r.headers.get("application-url", ""))
            if tele is not None:
                previo = vistos.get(ip)
                if previo is None or (tele.dial and not previo.dial):
                    vistos[ip] = tele
    teles = list(vistos.values())
    await asyncio.gather(*(detectar_sistema(t) for t in teles))
    return teles


async def barrer_red(hosts: list[str] | None = None, adb: int = 5555, google: tuple[int, ...] = (6466, 6467),
                     segundos: float = 0.8) -> list[Tele]:
    """Busca la tele y el Fire TV probando cada dirección de tu red, para cuando no contestan a la búsqueda
    normal (pasa con routers que no reenvían esos mensajes entre la banda de 2.4 GHz y la de 5 GHz).

    6466/6467 = Google TV; 5555 sin 6466 = Fire TV con la depuración ADB activada."""
    from . import wiz

    hosts = hosts if hosts is not None else wiz._hosts_locales()
    propias = set(wiz._ips_locales())
    limite = asyncio.Semaphore(200)

    async def probar(ip: str, puerto: int) -> tuple[str, int, bool]:
        async with limite:
            return ip, puerto, await _puerto_abierto(ip, puerto, segundos)

    puertos = (adb, *google)
    resultados = await asyncio.gather(*(probar(ip, p) for ip in hosts if ip not in propias for p in puertos))
    abiertos: dict[str, set[int]] = {}
    for ip, puerto, ok in resultados:
        if ok:
            abiertos.setdefault(ip, set()).add(puerto)
    teles = []
    for ip, ps in abiertos.items():
        if ps & set(google):
            teles.append(Tele(ip=ip, nombre="Google TV", sistema="googletv"))
        elif adb in ps:
            teles.append(Tele(ip=ip, nombre="Fire TV", fabricante="Amazon", sistema="firetv"))
    for t in teles:
        try:
            nombre = (await asyncio.wait_for(asyncio.to_thread(socket.gethostbyaddr, t.ip), 1.5))[0]
            if nombre and not nombre.replace(".", "").isdigit():
                t.modelo = nombre.split(".")[0]
        except (OSError, TimeoutError):
            pass
        if t.sistema == "googletv" and not t.mac:
            t.mac = await asyncio.to_thread(mac_de, t.ip)
    return teles


def _leer_descripcion(ip: str, xml: str, dial: str) -> Tele | None:
    try:
        raiz = ElementTree.fromstring(xml)
    except ElementTree.ParseError:
        return None
    def campo(nombre: str) -> str:
        nodo = next((e for e in raiz.iter() if e.tag.split("}")[-1] == nombre), None)
        return (nodo.text or "").strip() if nodo is not None else ""
    tipo = campo("deviceType").lower()
    fabricante = campo("manufacturer")
    texto = f"{tipo} {fabricante} {campo('modelName')} {campo('friendlyName')}".lower()
    es_tele = any(p in texto for p in ("tv", "television", "hisense", "vidaa", "mediarenderer", "dial"))
    if not es_tele or any(p in texto for p in ("router", "gateway", "printer", "impresora")):
        return None
    return Tele(ip=ip, nombre=campo("friendlyName") or "Tele", fabricante=fabricante, modelo=campo("modelName"),
                dial=dial.rstrip("/"))


async def _puerto_abierto(ip: str, puerto: int, segundos: float = 1.5) -> bool:
    try:
        _, escritor = await asyncio.wait_for(asyncio.open_connection(ip, puerto), segundos)
        escritor.close()
        return True
    except (OSError, TimeoutError):
        return False


async def detectar_sistema(tele: Tele, puertos: dict[str, int] | None = None) -> Tele:
    """Google TV escucha en 6466/6467 (control remoto de Google); VIDAA en 36669."""
    p = {"googletv": 6466, "googletv_par": 6467, "vidaa": 36669, **(puertos or {})}
    google, google_par, vidaa = await asyncio.gather(
        _puerto_abierto(tele.ip, p["googletv"]), _puerto_abierto(tele.ip, p["googletv_par"]),
        _puerto_abierto(tele.ip, p["vidaa"]),
    )
    if google or google_par:
        tele.sistema = "googletv"
    elif vidaa or "vidaa" in f"{tele.modelo} {tele.nombre}".lower():
        tele.sistema = "vidaa"
    if not tele.mac:
        tele.mac = await asyncio.to_thread(mac_de, tele.ip)
    return tele


def mac_de(ip: str) -> str:
    """La MAC de un equipo de tu red, desde la tabla ARP de Windows (para prender la tele)."""
    try:
        if sys.platform == "win32":
            salida = subprocess.run(["arp", "-a", ip], capture_output=True, text=True, timeout=5,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        else:
            salida = subprocess.run(["ip", "neigh", "show", ip], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    m = re.search(r"([0-9a-f]{2}[-:]){5}[0-9a-f]{2}", salida, re.IGNORECASE)
    return m.group(0).replace("-", ":").lower() if m else ""


def despertar(mac: str, destino: str = "255.255.255.255", puerto: int = 9) -> bool:
    """Wake-on-LAN: el "paquete mágico" que prende la tele si está en reposo."""
    limpio = re.sub(r"[^0-9a-fA-F]", "", mac)
    if len(limpio) != 12:
        return False
    paquete = b"\xff" * 6 + bytes.fromhex(limpio) * 16
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for _ in range(3):
            s.sendto(paquete, (destino, puerto))
    return True


async def abrir_por_dial(tele: Tele, app: str) -> bool:
    nombre = APPS_DIAL.get(nombre_app(app))
    if not tele.dial or not nombre:
        return False
    if urlparse(tele.dial).hostname != tele.ip:  # solo hablamos con la tele que encontramos
        return False
    async with httpx.AsyncClient(timeout=5) as cliente:
        try:
            r = await cliente.post(f"{tele.dial}/{nombre}", content=b"", headers={"Content-Type": "text/plain"})
        except httpx.HTTPError:
            return False
    return r.status_code in (200, 201)


# ------------------------------------------------------------------ Google TV
class ControlGoogleTV:
    """Conexión con una Google TV / Android TV (androidtvremote2)."""

    def __init__(self, tele: Tele, carpeta, fabrica=None):
        self.tele = tele
        self.carpeta = carpeta
        self._fabrica = fabrica
        self._remoto = None
        self._conectado = False

    def _crear(self):
        if self._remoto is None:
            self.carpeta.mkdir(parents=True, exist_ok=True)
            if self._fabrica:
                self._remoto = self._fabrica(self.tele)
            else:
                from androidtvremote2 import AndroidTVRemote

                self._remoto = AndroidTVRemote(
                    "Jarvis", str(self.carpeta / "cert.pem"), str(self.carpeta / "key.pem"), self.tele.ip,
                    enable_ime=False,
                )
        return self._remoto

    async def empezar_emparejado(self) -> None:
        remoto = self._crear()
        await remoto.async_generate_cert_if_missing()
        await remoto.async_start_pairing()

    async def terminar_emparejado(self, codigo: str) -> None:
        remoto = self._crear()
        await remoto.async_finish_pairing(codigo.strip().upper())
        self.tele.emparejada = True

    async def conectar(self) -> None:
        if self._conectado:
            return
        remoto = self._crear()
        await remoto.async_generate_cert_if_missing()
        await asyncio.wait_for(remoto.async_connect(), 8)
        remoto.keep_reconnecting()
        self._conectado = True

    @property
    def encendida(self) -> bool | None:
        return self._remoto.is_on if self._remoto is not None and self._conectado else None

    @property
    def volumen(self) -> dict | None:
        return self._remoto.volume_info if self._remoto is not None and self._conectado else None

    async def tecla(self, codigo: str, veces: int = 1) -> None:
        await self.conectar()
        for _ in range(max(1, min(veces, 40))):
            self._remoto.send_key_command(codigo)
            if veces > 1:
                await asyncio.sleep(0.08)

    async def abrir(self, app: str) -> bool:
        paquete = APPS_ANDROID.get(nombre_app(app))
        if not paquete:
            return False
        await self.conectar()
        self._remoto.send_launch_app_command(paquete)
        return True

    def cerrar(self) -> None:
        if self._remoto is not None:
            try:
                self._remoto.disconnect()
            except Exception:  # noqa: BLE001
                pass
        self._conectado = False


logger = logger.bind(modulo="tele")
