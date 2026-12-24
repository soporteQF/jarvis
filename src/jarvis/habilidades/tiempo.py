"""Hora, fecha y la cuenta regresiva para la apertura del mercado de Nueva York."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from ..config import Config
from ..texto import normalizar
from .registro import Habilidad, Registro, Resultado

CIUDADES = {
    "nueva york": "America/New_York", "new york": "America/New_York", "ny": "America/New_York",
    "lima": "America/Lima", "arequipa": "America/Lima", "cusco": "America/Lima", "trujillo": "America/Lima",
    "peru": "America/Lima",
    "chicago": "America/Chicago", "los angeles": "America/Los_Angeles",
    "mexico": "America/Mexico_City", "bogota": "America/Bogota", "santiago": "America/Santiago",
    "buenos aires": "America/Argentina/Buenos_Aires", "sao paulo": "America/Sao_Paulo",
    "madrid": "Europe/Madrid", "espana": "Europe/Madrid", "londres": "Europe/London",
    "paris": "Europe/Paris", "berlin": "Europe/Berlin", "frankfurt": "Europe/Berlin",
    "tokio": "Asia/Tokyo", "japon": "Asia/Tokyo", "hong kong": "Asia/Hong_Kong",
    "shanghai": "Asia/Shanghai", "china": "Asia/Shanghai", "sidney": "Australia/Sydney",
    "dubai": "Asia/Dubai", "utc": "UTC",
}
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]


def hora_hablada(dt: datetime) -> str:
    """'Son las 3 y 25 de la tarde.'"""
    h, m = dt.hour, dt.minute
    parte = "de la mañana" if h < 12 else ("de la tarde" if h < 19 else "de la noche")
    if h == 0:
        parte = "de la noche"
    h12 = h % 12 or 12
    articulo = "Es la" if h12 == 1 else "Son las"
    if m == 0:
        return f"{articulo} {h12} en punto {parte}"
    if m == 30:
        return f"{articulo} {h12} y media {parte}"
    return f"{articulo} {h12} y {m} {parte}"


def duracion_hablada(delta: timedelta) -> str:
    minutos = int(delta.total_seconds() // 60)
    dias, resto = divmod(minutos, 1440)
    horas, mins = divmod(resto, 60)
    partes = []
    if dias:
        partes.append(f"{dias} día" + ("s" if dias > 1 else ""))
    if horas:
        partes.append(f"{horas} hora" + ("s" if horas > 1 else ""))
    if mins or not partes:
        partes.append(f"{mins} minuto" + ("s" if mins != 1 else ""))
    return " y ".join(partes) if len(partes) <= 2 else ", ".join(partes[:-1]) + " y " + partes[-1]


def registrar(registro: Registro, config: Config, reloj=None) -> None:
    zona_local = ZoneInfo(config.usuario.zona_horaria)
    h = config.habilidades
    zona_mercado = ZoneInfo(h.mercado_zona)
    ahora_fn = reloj or (lambda: datetime.now(tz=zona_local))

    async def hora(lugar: str | None = None) -> Resultado:
        """Dice la hora, en tu ciudad o en otra."""
        ahora = ahora_fn()
        if lugar:
            clave = normalizar(lugar)
            zona = CIUDADES.get(clave)
            if zona is None:
                return Resultado(f"No sé la zona horaria de {lugar}.", ok=False)
            otra = ahora.astimezone(ZoneInfo(zona))
            return Resultado(f"{hora_hablada(otra)} en {lugar.title()}.", datos={"hora": otra.strftime('%H:%M')})
        return Resultado(f"{hora_hablada(ahora)}.", datos={"hora": ahora.strftime('%H:%M')})

    async def fecha() -> Resultado:
        """Dice la fecha de hoy."""
        d = ahora_fn()
        return Resultado(f"Hoy es {DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]} de {d.year}.")

    def _en_mercado(dt: datetime, hhmm: str) -> datetime:
        hh, mm = map(int, hhmm.split(":"))
        return dt.astimezone(zona_mercado).replace(hour=hh, minute=mm, second=0, microsecond=0)

    async def mercado() -> Resultado:
        """Cuánto falta para que abra o cierre la bolsa de Nueva York (sesión regular)."""
        ahora = ahora_fn().astimezone(zona_mercado)
        apertura = _en_mercado(ahora, h.mercado_apertura)
        cierre = _en_mercado(ahora, h.mercado_cierre)
        habil = ahora.weekday() < 5
        if habil and apertura <= ahora < cierre:
            falta = cierre - ahora
            return Resultado(
                f"El mercado está abierto. Cierra en {duracion_hablada(falta)}.",
                datos={"abierto": True, "tarjeta": {"tipo": "apertura", "abierto": True, "objetivo": cierre.isoformat(),
                                                    "etiqueta": "Cierre de Nueva York"}},
            )
        siguiente = apertura if (habil and ahora < apertura) else apertura + timedelta(days=1)
        while siguiente.weekday() >= 5:
            siguiente += timedelta(days=1)
        local = siguiente.astimezone(zona_local)
        cuando = "hoy" if local.date() == ahora_fn().date() else DIAS[local.weekday()]
        return Resultado(
            f"Faltan {duracion_hablada(siguiente - ahora)} para la apertura de Nueva York, "
            f"{cuando} a las {local.strftime('%H:%M')} hora de {config.usuario.ciudad}. "
            "No tengo en cuenta feriados de la bolsa.",
            datos={"abierto": False, "apertura_local": local.isoformat(),
                   "tarjeta": {"tipo": "apertura", "abierto": False, "objetivo": siguiente.isoformat(),
                               "etiqueta": "Apertura de Nueva York", "hora_local": local.strftime("%H:%M")}},
        )

    registro.agregar(Habilidad(
        "hora", "Dice la hora actual, en la ciudad del usuario o en otra ciudad.", hora,
        {"lugar": {"type": "string", "description": "Ciudad, por ejemplo Nueva York. Vacío = ciudad del usuario"}},
    ))
    registro.agregar(Habilidad("fecha", "Dice la fecha de hoy.", fecha))
    registro.agregar(Habilidad(
        "mercado", "Dice cuánto falta para la apertura o el cierre de la bolsa de Nueva York.", mercado,
    ))
