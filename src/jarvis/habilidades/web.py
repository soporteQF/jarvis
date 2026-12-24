"""Habilidades de internet: abrir sitios, buscar en Google y YouTube, consultar, clima."""

from __future__ import annotations

import asyncio
from urllib.parse import quote_plus

import httpx
from loguru import logger
from rapidfuzz import fuzz, process

from ..config import Config
from ..plataforma import Plataforma
from ..texto import normalizar
from .registro import Habilidad, Registro, Resultado

CLIMA = {
    0: "despejado", 1: "mayormente despejado", 2: "parcialmente nublado", 3: "nublado",
    45: "con neblina", 48: "con neblina", 51: "con llovizna ligera", 53: "con llovizna",
    55: "con llovizna fuerte", 61: "con lluvia ligera", 63: "con lluvia", 65: "con lluvia fuerte",
    71: "con nieve ligera", 73: "con nieve", 75: "con nieve fuerte", 80: "con chubascos",
    81: "con chubascos", 82: "con chubascos fuertes", 95: "con tormenta", 96: "con tormenta y granizo",
    99: "con tormenta y granizo",
}


def buscar_web(consulta: str, maximo: int = 4) -> list[dict]:
    from ddgs import DDGS

    return list(DDGS().text(consulta, region="xl-es", max_results=maximo) or [])


def buscar_video(consulta: str) -> str | None:
    from ddgs import DDGS

    for v in DDGS().videos(f"{consulta} youtube", max_results=5) or []:
        url = v.get("content") or ""
        if "youtube.com/watch" in url or "youtu.be/" in url:
            return url
    return None


def registrar(registro: Registro, config: Config, plataforma: Plataforma) -> None:
    async def _abrir(url: str, navegador: str = "") -> tuple[bool, str]:
        """Abre en el navegador elegido (si están las habilidades del navegador) o el de Windows."""
        abrir_web = getattr(registro, "abrir_web", None)
        if abrir_web is not None:
            return await abrir_web(url, navegador)
        return await asyncio.to_thread(plataforma.abrir_url, url), ""

    sitios = {normalizar(k): v for k, v in config.habilidades.sitios.items()}

    def _sitio(nombre: str) -> str | None:
        n = normalizar(nombre)
        if n in sitios:
            return sitios[n]
        mejor = process.extractOne(n, list(sitios), scorer=fuzz.ratio, score_cutoff=85)
        if mejor:
            return sitios[mejor[0]]
        sin_espacios = n.replace(" punto ", ".").replace(" ", "")
        if "." in sin_espacios and " " not in sin_espacios:
            return "https://" + sin_espacios.removeprefix("https://").removeprefix("http://")
        return None

    async def abrir_sitio(sitio: str, navegador: str = "") -> Resultado:
        """Abre una página web conocida (YouTube, Gmail...) o una dirección."""
        url = _sitio(sitio)
        if url is None:
            return Resultado(f"No conozco el sitio {sitio}.", ok=False)
        ok, en = await _abrir(url, navegador)
        return Resultado(f"Abriendo {sitio}{en}." if ok else (en or f"No pude abrir {sitio}."), ok=ok)

    async def buscar_google(consulta: str, navegador: str = "") -> Resultado:
        """Abre una búsqueda de Google en el navegador."""
        url = "https://www.google.com/search?q=" + quote_plus(consulta)
        ok, en = await _abrir(url, navegador)
        return Resultado(f"Buscando {consulta} en Google{en}." if ok else (en or "No pude abrir el navegador."), ok=ok)

    async def buscar_youtube(consulta: str, reproducir: bool = True, navegador: str = "") -> Resultado:
        """Pone un video de YouTube, o abre la búsqueda si no encuentra uno."""
        url = None
        if reproducir:
            try:
                url = await asyncio.to_thread(buscar_video, consulta)
            except Exception as e:  # noqa: BLE001
                logger.debug(f"Búsqueda de video falló: {e}")
        destino = url or "https://www.youtube.com/results?search_query=" + quote_plus(consulta)
        ok, _ = await _abrir(destino, navegador)
        if not ok:
            return Resultado("No pude abrir YouTube.", ok=False)
        return Resultado(f"Poniendo {consulta} en YouTube." if url else f"Buscando {consulta} en YouTube.")

    async def buscar_en_internet(consulta: str) -> Resultado:
        """Busca información actual en internet y devuelve los resultados para responder."""
        try:
            resultados = await asyncio.to_thread(buscar_web, consulta)
        except Exception as e:  # noqa: BLE001
            return Resultado(f"No pude buscar en internet: {e}", ok=False)
        if not resultados:
            return Resultado("No encontré resultados.", ok=False)
        resumen = [
            {"numero": i + 1, "titulo": r.get("title", ""), "texto": r.get("body", ""), "fuente": r.get("href", "")}
            for i, r in enumerate(resultados)
        ]
        registro.ultimos_resultados = resumen  # para "abre el segundo resultado" o "léeme el primero"
        return Resultado("Resultados de la búsqueda.", datos={"resultados": resumen})

    async def clima(ciudad: str | None = None) -> Resultado:
        """Dice el clima de hoy (Open-Meteo, gratis y sin llave)."""
        lugar = ciudad or config.usuario.ciudad
        try:
            async with httpx.AsyncClient(timeout=8) as cliente:
                geo = await cliente.get(
                    "https://geocoding-api.open-meteo.com/v1/search",
                    params={"name": lugar, "count": 1, "language": "es"},
                )
                encontrados = geo.json().get("results") or []
                if not encontrados:
                    return Resultado(f"No encontré la ciudad {lugar}.", ok=False)
                g = encontrados[0]
                r = await cliente.get(
                    "https://api.open-meteo.com/v1/forecast",
                    params={
                        "latitude": g["latitude"],
                        "longitude": g["longitude"],
                        "current": "temperature_2m,apparent_temperature,weather_code",
                        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                        "timezone": "auto",
                        "forecast_days": 1,
                    },
                )
                d = r.json()
        except Exception as e:  # noqa: BLE001
            return Resultado(f"No pude consultar el clima: {e}", ok=False)
        ahora, dia = d["current"], d["daily"]
        estado = CLIMA.get(int(ahora["weather_code"]), "")
        lluvia = dia.get("precipitation_probability_max", [None])[0]
        texto = (
            f"En {g['name']} hay {round(ahora['temperature_2m'])} grados, {estado}. "
            f"Hoy entre {round(dia['temperature_2m_min'][0])} y {round(dia['temperature_2m_max'][0])} grados"
        )
        if lluvia is not None:
            texto += f", con {lluvia} por ciento de probabilidad de lluvia"
        tarjeta = {"tipo": "clima", "ciudad": g["name"], "temp": round(ahora["temperature_2m"]),
                   "sensacion": round(ahora["apparent_temperature"]), "estado": estado,
                   "codigo": int(ahora["weather_code"]), "min": round(dia["temperature_2m_min"][0]),
                   "max": round(dia["temperature_2m_max"][0]), "lluvia": lluvia}
        return Resultado(texto + ".", datos={"ciudad": g["name"], "tarjeta": tarjeta})

    registro.agregar(Habilidad(
        "abrir_sitio", "Abre una página web conocida o una dirección en el navegador.", abrir_sitio,
        {"sitio": {"type": "string", "description": "Nombre del sitio (YouTube, Gmail) o dirección"},
         "navegador": {"type": "string", "description": "Opcional: Chrome, Edge, Firefox, Brave, Opera…"}}, ["sitio"],
    ))
    registro.agregar(Habilidad(
        "buscar_google", "Abre en el navegador una búsqueda de Google.", buscar_google,
        {"consulta": {"type": "string"}, "navegador": {"type": "string", "description": "Opcional: Chrome, Edge, Firefox, Brave, Opera…"}}, ["consulta"],
    ))
    registro.agregar(Habilidad(
        "buscar_youtube", "Pone un video o música en YouTube.", buscar_youtube,
        {"consulta": {"type": "string"}, "navegador": {"type": "string", "description": "Opcional: Chrome, Edge, Firefox, Brave, Opera…"}}, ["consulta"],
    ))
    registro.agregar(Habilidad(
        "buscar_en_internet",
        "Busca información actual en internet (noticias, precios, resultados, datos que cambian) "
        "para responder al usuario. Úsala cuando no sepas algo o pueda haber cambiado.",
        buscar_en_internet, {"consulta": {"type": "string"}}, ["consulta"],
    ))
    registro.agregar(Habilidad(
        "clima", "Dice el clima de hoy en la ciudad del usuario o en otra.", clima,
        {"ciudad": {"type": "string", "description": "Vacío = ciudad del usuario"}},
    ))
