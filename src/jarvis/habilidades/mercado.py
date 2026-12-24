"""Precios de futuros y mercados (MNQ, MES, NQ, ES, oro, bitcoin…) con su gráfico del día."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from ..config import Config
from ..texto import normalizar
from .registro import Habilidad, Registro, Resultado

SIMBOLOS = {
    "mnq": ("MNQ=F", "MNQ", "Micro Nasdaq"), "micro nasdaq": ("MNQ=F", "MNQ", "Micro Nasdaq"),
    "mes": ("MES=F", "MES", "Micro S&P 500"), "micro s&p": ("MES=F", "MES", "Micro S&P 500"),
    "nq": ("NQ=F", "NQ", "Nasdaq 100"), "nasdaq": ("NQ=F", "NQ", "Nasdaq 100"),
    "es": ("ES=F", "ES", "S&P 500"), "s&p": ("ES=F", "ES", "S&P 500"), "sp500": ("ES=F", "ES", "S&P 500"),
    "s&p 500": ("ES=F", "ES", "S&P 500"), "s p 500": ("ES=F", "ES", "S&P 500"),
    "ym": ("YM=F", "YM", "Dow Jones"), "dow": ("YM=F", "YM", "Dow Jones"), "dow jones": ("YM=F", "YM", "Dow Jones"),
    "oro": ("GC=F", "Oro", "Oro"), "gold": ("GC=F", "Oro", "Oro"), "petroleo": ("CL=F", "Petróleo", "Petróleo WTI"),
    "bitcoin": ("BTC-USD", "BTC", "Bitcoin"), "btc": ("BTC-USD", "BTC", "Bitcoin"),
    "ethereum": ("ETH-USD", "ETH", "Ethereum"), "eth": ("ETH-USD", "ETH", "Ethereum"),
    "euro": ("EURUSD=X", "EUR/USD", "Euro"), "eurusd": ("EURUSD=X", "EUR/USD", "Euro"),
    "dolar": ("PEN=X", "USD/PEN", "Dólar en soles"), "vix": ("^VIX", "VIX", "Volatilidad"),
}
AGENTE = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def elegir(nombre: str) -> tuple[str, str, str] | None:
    n = normalizar(nombre).replace(" futuros", "").replace("el ", "").strip()
    return SIMBOLOS.get(n) or SIMBOLOS.get(n.replace(" ", ""))


async def serie(ticker: str, cliente: httpx.AsyncClient | None = None) -> dict:
    """Precio actual y serie del día (velas de 5 min) desde el gráfico público de Yahoo Finanzas."""
    propio = cliente is None
    cliente = cliente or httpx.AsyncClient(timeout=10, headers={"User-Agent": AGENTE})
    try:
        for rango, intervalo in (("1d", "5m"), ("5d", "15m")):
            r = await cliente.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}",
                                  params={"range": rango, "interval": intervalo, "includePrePost": "true"})
            r.raise_for_status()
            res = r.json()["chart"]["result"][0]
            cierres = res["indicators"]["quote"][0].get("close") or []
            tiempos = res.get("timestamp") or []
            puntos = [(t, c) for t, c in zip(tiempos, cierres) if c is not None]
            if len(puntos) >= 12:
                break
        meta = res["meta"]
        precio = meta.get("regularMarketPrice") or (puntos[-1][1] if puntos else None)
        previo = meta.get("chartPreviousClose") or meta.get("previousClose") or (puntos[0][1] if puntos else None)
        return {"precio": precio, "previo": previo, "puntos": puntos[-120:], "hora": meta.get("regularMarketTime")}
    finally:
        if propio:
            await cliente.aclose()


def registrar(registro: Registro, config: Config) -> None:
    zona = config.usuario.zona_horaria

    async def precio(simbolo: str = "MNQ") -> Resultado:
        elegido = elegir(simbolo)
        if elegido is None:
            return Resultado(f"No conozco {simbolo}. Puedo ver MNQ, MES, Nasdaq, S&P, Dow, oro, petróleo, bitcoin, "
                             "euro y dólar.", ok=False)
        ticker, corto, nombre = elegido
        try:
            d = await serie(ticker)
        except Exception as e:  # noqa: BLE001
            return Resultado(f"No pude leer el precio de {corto}: {e}", ok=False)
        if d["precio"] is None:
            return Resultado(f"No hay precio de {corto} ahora.", ok=False)
        p, previo = float(d["precio"]), float(d["previo"] or d["precio"])
        cambio = (p - previo) / previo * 100 if previo else 0.0
        valores = [c for _, c in d["puntos"]] or [p]
        decimales = 4 if p < 10 else 2
        cuando = datetime.fromtimestamp(d["hora"], ZoneInfo(zona)).strftime("%H:%M") if d.get("hora") else ""
        direccion = "sube" if cambio > 0.05 else "baja" if cambio < -0.05 else "está plano"
        texto = (f"{corto} está en {p:,.{decimales}f}".replace(",", " ") +
                 f", {direccion} {abs(cambio):.2f} por ciento" + ("." if direccion != "está plano" else " hoy."))
        tarjeta = {
            "tipo": "precio", "simbolo": corto, "nombre": nombre, "precio": round(p, decimales),
            "cambio_pct": round(cambio, 2), "previo": round(previo, decimales), "max": round(max(valores), decimales),
            "min": round(min(valores), decimales), "serie": [round(v, decimales) for v in valores], "hora": cuando,
        }
        return Resultado(texto, datos={"precio": tarjeta["precio"], "cambio_pct": tarjeta["cambio_pct"],
                                       "maximo": tarjeta["max"], "minimo": tarjeta["min"], "tarjeta": tarjeta})

    registro.agregar(Habilidad(
        "precio", "Precio actual y cambio del día de un mercado: MNQ, MES, NQ, ES, Dow, oro, petróleo, bitcoin, euro, "
        "dólar, VIX. Muestra el gráfico del día en la ventana.", precio, {"simbolo": {"type": "string"}}, ["simbolo"]))
