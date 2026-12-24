"""Focos WiZ por su API local: mensajes JSON por UDP al puerto 38899 en tu wifi.

No usa la nube de WiZ ni Google Home: habla directo con cada foco, así responde al instante.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import socket
from dataclasses import dataclass, field
from typing import Any

PUERTO = 38899

# Escenas que traen los focos WiZ (sceneId), con nombres en español.
ESCENAS: dict[str, int] = {
    "oceano": 1, "romantico": 2, "atardecer": 3, "fiesta": 4, "chimenea": 5, "acogedor": 6,
    "bosque": 7, "pastel": 8, "despertar": 9, "dormir": 10, "blanco calido": 11, "luz de dia": 12,
    "blanco frio": 13, "noche": 14, "concentracion": 15, "relajar": 16, "colores reales": 17,
    "cine": 18, "plantas": 19, "primavera": 20, "verano": 21, "otono": 22, "mar profundo": 23,
    "selva": 24, "mojito": 25, "discoteca": 26, "navidad": 27, "halloween": 28, "velas": 29,
    "blanco dorado": 30, "pulso": 31, "steampunk": 32,
}
SINONIMOS_ESCENA = {
    "pelicula": "cine", "tv": "cine", "tele": "cine", "television": "cine", "enfoque": "concentracion",
    "trabajo": "concentracion", "estudio": "concentracion", "lectura": "luz de dia", "leer": "luz de dia",
    "relax": "relajar", "relajado": "relajar", "romance": "romantico", "cita": "romantico",
    "party": "fiesta", "club": "discoteca", "noche tranquila": "noche", "nocturno": "noche",
    "descanso": "dormir", "calido": "blanco calido", "frio": "blanco frio", "vela": "velas",
}
COLORES: dict[str, tuple[int, int, int]] = {
    "rojo": (255, 0, 0), "verde": (0, 255, 0), "azul": (0, 60, 255), "amarillo": (255, 200, 0),
    "naranja": (255, 110, 0), "morado": (140, 0, 255), "violeta": (140, 0, 255), "lila": (190, 120, 255),
    "rosado": (255, 60, 150), "rosa": (255, 60, 150), "fucsia": (255, 0, 160), "celeste": (80, 180, 255),
    "turquesa": (0, 220, 200), "cian": (0, 230, 255), "dorado": (255, 170, 40),
}
TEMPERATURAS = {"blanco": 4000, "blanco calido": 2700, "calido": 2700, "blanco frio": 6000, "frio": 6000, "neutro": 4000}


@dataclass
class Foco:
    ip: str
    mac: str
    modulo: str = ""
    cuarto_id: int | None = None
    encendido: bool | None = None
    brillo: int | None = None
    color: tuple[int, int, int] | None = None
    temperatura: int | None = None
    escena: int | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def tiene_color(self) -> bool:
        m = self.modulo.upper()
        return not m or "RGB" in m or "SHRGB" in m

    def actualizar(self, pilot: dict) -> None:
        if "state" in pilot:
            self.encendido = bool(pilot["state"])
        if "dimming" in pilot:
            self.brillo = int(pilot["dimming"])
        if {"r", "g", "b"} <= set(pilot):
            self.color = (int(pilot["r"]), int(pilot["g"]), int(pilot["b"]))
        self.temperatura = pilot.get("temp", self.temperatura if "r" not in pilot else None)
        self.escena = pilot.get("sceneId") or None


class _Protocolo(asyncio.DatagramProtocol):
    def __init__(self):
        self.respuestas: asyncio.Queue = asyncio.Queue()

    def datagram_received(self, data: bytes, addr) -> None:
        try:
            self.respuestas.put_nowait((json.loads(data.decode("utf-8", "replace")), addr))
        except (ValueError, asyncio.QueueFull):
            pass

    def error_received(self, exc) -> None:  # un "no hay nadie ahí" de otra IP no debe cortar la búsqueda
        pass


class Wiz:
    """Habla con los focos. ``destinos`` y ``puerto`` se cambian solo en las pruebas."""

    def __init__(self, puerto: int = PUERTO, destinos: list[tuple[str, int]] | None = None, espera: float = 1.0):
        self.puerto = puerto
        self.destinos = destinos
        self.espera = espera

    async def _abrir(self):
        bucle = asyncio.get_running_loop()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        if hasattr(socket, "SIO_UDP_CONNRESET"):
            # Windows: sin esto, un aviso de "puerto cerrado" de cualquier equipo hace que el socket deje
            # de recibir, y solo llegan las primeras respuestas (por ejemplo, un foco de dos).
            try:
                sock.ioctl(socket.SIO_UDP_CONNRESET, False)
            except OSError:
                pass
        sock.bind(("0.0.0.0", 0))
        transporte, protocolo = await bucle.create_datagram_endpoint(_Protocolo, sock=sock)
        return transporte, protocolo

    def _difusion(self) -> list[tuple[str, int]]:
        if self.destinos is not None:
            return self.destinos
        destinos = [("255.255.255.255", self.puerto)]
        for red in _redes_locales():  # algunas redes no reenvían 255.255.255.255
            destinos.append((red, self.puerto))
        return destinos

    def _barrido(self) -> list[tuple[str, int]]:
        """Cada dirección de tu red, una por una: llega aunque el router bloquee la difusión y aunque
        el firewall de Windows no deje pasar respuestas a mensajes de difusión."""
        if self.destinos is not None:
            return []
        propias = set(_ips_locales())
        return [(ip, self.puerto) for ip in _hosts_locales() if ip not in propias]

    async def descubrir(self, segundos: float = 4.0) -> list[Foco]:
        transporte, protocolo = await self._abrir()
        hallados: dict[str, Foco] = {}
        bucle = asyncio.get_running_loop()
        try:
            pedido = json.dumps({"method": "getSystemConfig", "params": {}}).encode()
            barrido = self._barrido()
            rondas = 4  # UDP puede perderse y algunos focos tardan en responder
            for ronda in range(rondas):
                destinos = self._difusion() + (barrido if ronda in (0, 2) else [])
                for destino in destinos:
                    try:
                        transporte.sendto(pedido, destino)
                    except OSError:
                        pass
                    if len(destinos) > 20:
                        await asyncio.sleep(0)  # no saturar el wifi
                fin = bucle.time() + segundos / rondas
                while (restante := fin - bucle.time()) > 0:
                    try:
                        respuesta, (ip, puerto) = await asyncio.wait_for(protocolo.respuestas.get(), restante)
                    except TimeoutError:
                        break
                    r = respuesta.get("result") or {}
                    mac = r.get("mac")
                    if not mac:
                        continue
                    ip_real = ip if self.destinos is None else f"{ip}:{puerto}"
                    hallados[mac] = Foco(ip=ip_real, mac=mac, modulo=r.get("moduleName", ""),
                                         cuarto_id=r.get("roomId"))
        finally:
            transporte.close()
        focos = list(hallados.values())
        await asyncio.gather(*(self.estado(f) for f in focos), return_exceptions=True)
        return focos

    async def por_ip(self, ip: str) -> Foco:
        """Un foco que no apareció al buscar, con la IP que muestra la app WiZ."""
        r = await self.enviar(ip, "getSystemConfig")
        if not r.get("mac"):
            raise RuntimeError("Eso no parece un foco WiZ")
        foco = Foco(ip=ip, mac=r["mac"], modulo=r.get("moduleName", ""), cuarto_id=r.get("roomId"))
        try:
            await self.estado(foco)
        except Exception:  # noqa: BLE001
            pass
        return foco

    async def enviar(self, ip: str, metodo: str, params: dict | None = None, intentos: int = 3) -> dict:
        host, _, puerto = ip.partition(":")
        destino = (host, int(puerto) if puerto else self.puerto)
        transporte, protocolo = await self._abrir()
        try:
            pedido = json.dumps({"id": 1, "method": metodo, "params": params or {}}).encode()
            for _ in range(intentos):
                transporte.sendto(pedido, destino)
                try:
                    respuesta, _ = await asyncio.wait_for(protocolo.respuestas.get(), self.espera)
                except TimeoutError:
                    continue
                if "error" in respuesta:
                    raise RuntimeError(respuesta["error"].get("message", "el foco no aceptó la orden"))
                return respuesta.get("result") or {}
        finally:
            transporte.close()
        raise TimeoutError(f"El foco {ip} no respondió")

    async def estado(self, foco: Foco) -> Foco:
        foco.actualizar(await self.enviar(foco.ip, "getPilot"))
        return foco

    async def poner(self, foco: Foco, **params) -> Foco:
        await self.enviar(foco.ip, "setPilot", params)
        foco.actualizar(params)
        return foco


def _redes() -> list[ipaddress.IPv4Interface]:
    """Tus redes privadas (wifi o cable) con su máscara."""
    redes: dict[str, ipaddress.IPv4Interface] = {}
    try:
        import psutil

        activas = {n for n, e in psutil.net_if_stats().items() if e.isup}
        for nombre, direcciones in psutil.net_if_addrs().items():
            if nombre not in activas:
                continue
            for d in direcciones:
                if d.family == socket.AF_INET and d.netmask:
                    try:
                        red = ipaddress.IPv4Interface(f"{d.address}/{d.netmask}")
                    except ValueError:
                        continue
                    if red.ip.is_private and not red.ip.is_loopback and not red.ip.is_link_local:
                        redes[str(red)] = red
    except Exception:  # noqa: BLE001
        pass
    try:  # la interfaz por donde sale a internet, por si psutil no está
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))  # no envía nada: solo elige la interfaz de salida
        ip = s.getsockname()[0]
        s.close()
        red = ipaddress.IPv4Interface(f"{ip}/24")
        if red.ip.is_private and not red.ip.is_loopback and not any(r.ip == red.ip for r in redes.values()):
            redes[str(red)] = red
    except (OSError, ValueError):
        pass
    return list(redes.values())


def _redes_locales() -> list[str]:
    """Las direcciones de difusión de tus redes (por ejemplo 192.168.1.255)."""
    return sorted({str(r.network.broadcast_address) for r in _redes()})


def _ips_locales() -> list[str]:
    return [str(r.ip) for r in _redes()]


def _hosts_locales(maximo: int = 1024) -> list[str]:
    """Las direcciones de tus redes pequeñas (las de casa son de 254). Las redes enormes se recortan a la
    parte cercana a tu IP."""
    hosts: list[str] = []
    for r in _redes():
        red = r.network if r.network.num_addresses <= maximo else ipaddress.IPv4Interface(f"{r.ip}/24").network
        if red.num_addresses <= 2:
            continue
        hosts.extend(str(h) for h in red.hosts())
    return list(dict.fromkeys(hosts))


def parametros(accion: str, brillo: int | None = None, color: str | None = None, escena: str | None = None) -> dict:
    """Traduce el pedido a lo que entiende el foco."""
    from ..texto import normalizar

    if accion == "apagar":
        return {"state": False}
    p: dict[str, Any] = {"state": True}
    if brillo is not None:
        p["dimming"] = max(10, min(100, int(brillo)))
    if escena:
        e = normalizar(escena).replace("modo ", "").strip()
        e = SINONIMOS_ESCENA.get(e, e)
        if e not in ESCENAS:
            raise ValueError(f"No conozco la escena {escena}")
        p["sceneId"] = ESCENAS[e]
    elif color:
        c = normalizar(color).strip()
        if c in TEMPERATURAS:
            p["temp"] = TEMPERATURAS[c]
        elif c in COLORES:
            p["r"], p["g"], p["b"] = COLORES[c]
        elif c.startswith("#") and len(c) == 7:
            p["r"], p["g"], p["b"] = (int(c[i:i + 2], 16) for i in (1, 3, 5))
        else:
            raise ValueError(f"No conozco el color {color}")
    return p
