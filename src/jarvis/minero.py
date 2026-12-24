"""Lee el panel de tu minero de estrategias (solo lectura) y cuenta qué cambió.

Baja el panel JSON (minero_archivo) de tu repo privado con tu login de GitHub (el que hiciste al
instalar Jarvis, guardado por Git en Windows) o con una llave de solo lectura en Ajustes. Nunca
escribe en el repo del minero.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from loguru import logger

from .config import RAIZ, llave

ESTADOS = {"incubando": "en papel", "confirmada": "confirmada", "viva": "viva", "retirada": "retirada",
           "alerta": "en alerta", "rota": "rota"}


def ruta_estado() -> Path:
    return Path(os.environ.get("JARVIS_MINERO") or RAIZ / "datos" / "minero.json")


def token_github() -> str | None:
    """La llave de Ajustes, o la que Git ya guardó al iniciar sesión en GitHub (sin ventanas)."""
    propia = llave("GITHUB_TOKEN")
    if propia:
        return propia
    try:
        entorno = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
        r = subprocess.run(["git", "credential", "fill"], input="protocol=https\nhost=github.com\n\n",
                           capture_output=True, text=True, timeout=10, env=entorno,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0)
    except (OSError, subprocess.SubprocessError):
        return None
    for linea in r.stdout.splitlines():
        if linea.startswith("password="):
            return linea.split("=", 1)[1].strip() or None
    return None


async def bajar(repo: str, archivo: str, token: str | None = None, cliente: httpx.AsyncClient | None = None) -> dict:
    token = token or token_github()
    if not token:
        raise PermissionError("sin login de GitHub")
    propio = cliente is None
    cliente = cliente or httpx.AsyncClient(timeout=30)
    try:
        r = await cliente.get(f"https://api.github.com/repos/{repo}/contents/{archivo}",
                              headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github.raw",
                                       "X-GitHub-Api-Version": "2022-11-28"})
        if r.status_code in (401, 403, 404):
            raise PermissionError(f"GitHub respondió {r.status_code}")
        r.raise_for_status()
        return r.json()
    finally:
        if propio:
            await cliente.aclose()


def foto(datos: dict) -> dict:
    """Lo esencial del panel para comparar con la próxima vez."""
    estrategias = {}
    for e in datos.get("estrategias", []):
        papel = e.get("papel") or []
        acumulado = (e.get("diagnostico_num") or {}).get("acumulado")
        if acumulado is None and papel:
            acumulado = sum((p.get("pnl") or 0) for p in papel if isinstance(p, dict)) or None
        estrategias[e.get("nombre", "")] = {
            "titulo": e.get("titulo") or e.get("nombre"), "estado": e.get("estado"),
            "diagnostico": e.get("diagnostico"), "diagnostico_texto": e.get("diagnostico_texto") or "",
            "sesiones": len(papel), "acumulado": acumulado,
        }
    corridas = datos.get("corridas") or []
    biblioteca = (datos.get("biblioteca") or {}).get("items") or []
    stats = (datos.get("cartera") or {}).get("stats") or {}
    return {
        "generado": datos.get("generado"),
        "ultima_corrida": {k: corridas[0].get(k) for k in ("inicio", "fin", "modo")} if corridas else None,
        "eventos": datos.get("eventos") or [],
        "estrategias": estrategias,
        "biblioteca": len(biblioteca),
        "cartera": {k: stats.get(k) for k in ("neto", "dd", "pf", "sharpe")},
        "titulos": datos.get("titulos") or {},
    }


def _titulo(nombre: str, f: dict) -> str:
    return (f.get("estrategias", {}).get(nombre, {}) or {}).get("titulo") or f.get("titulos", {}).get(nombre) or nombre


def _hora_local(texto: str | None, zona: str) -> datetime | None:
    if not texto:
        return None
    try:
        d = datetime.fromisoformat(texto.replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)  # el minero guarda en UTC
    return d.astimezone(ZoneInfo(zona))


def novedades(previa: dict | None, actual: dict, zona: str = "America/Lima") -> dict:
    """Qué cambió entre dos fotos: estrategias nuevas, cambios de estado, alertas."""
    visto = (previa or {}).get("eventos") or []
    vistos = {(e.get("fecha"), e.get("estrategia"), e.get("tipo")) for e in visto}
    if previa is None:
        # Primera vez: lo del último día.
        ultimo = max((e.get("fecha") or "" for e in actual["eventos"]), default="")
        corte = ultimo[:10] if ultimo else ""
        nuevos = [e for e in actual["eventos"] if (e.get("fecha") or "").startswith(corte)]
    else:
        nuevos = [e for e in actual["eventos"] if (e.get("fecha"), e.get("estrategia"), e.get("tipo")) not in vistos]
    altas = [e for e in nuevos if e.get("tipo") == "alta"]
    cambios = [e for e in nuevos if e.get("tipo") in ("confirmada", "viva", "retirada", "rota", "alerta")]
    alertas = []
    previas = (previa or {}).get("estrategias", {})
    for nombre, e in actual["estrategias"].items():
        if e.get("diagnostico") in ("alerta", "rota") and previas.get(nombre, {}).get("diagnostico") != e["diagnostico"]:
            alertas.append((nombre, e))
    corrida = actual.get("ultima_corrida") or {}
    return {
        "altas": altas, "cambios": cambios, "alertas": alertas,
        "biblioteca_nuevas": max(0, actual["biblioteca"] - (previa or {}).get("biblioteca", actual["biblioteca"])),
        "corrida": corrida, "hora_corrida": _hora_local(corrida.get("fin") or corrida.get("inicio"), zona) if corrida else None,
    }


def contar(n: dict, actual: dict, zona: str = "America/Lima") -> str:
    """Las novedades en voz, en pocas frases."""
    partes = []
    hora = n.get("hora_corrida")
    if hora:
        cuando = "anoche" if hora.hour >= 18 or hora.hour < 6 else "hoy"
        modo = {"nocturno": "la corrida de la noche", "mediodia": "la corrida de mediodía",
                "semanal": "la corrida semanal"}.get(n["corrida"].get("modo"), "la última corrida")
        partes.append(f"Lo último del minero es {modo}, {cuando} a las {hora.hour}:{hora.minute:02d}.")
    altas = n["altas"]
    if altas:
        nombres = []
        for e in altas[:4]:
            detalle = (e.get("detalle") or "").lower()
            para = (" para evaluación" if "evaluación" in detalle or "evaluacion" in detalle else
                    " para capital propio" if "capital propio" in detalle else
                    " para cuenta fondeada" if "fondeada" in detalle else "")
            nombres.append(_titulo(e.get("estrategia", ""), actual) + para)
        partes.append(f"Aprobó {len(altas)} estrategia{'s' if len(altas) > 1 else ''} nueva{'s' if len(altas) > 1 else ''}: "
                      + ", ".join(nombres) + (" y más" if len(altas) > 4 else "") + ". Pasan a papel.")
    for e in n["cambios"][:3]:
        estado = ESTADOS.get(e.get("tipo"), e.get("tipo"))
        partes.append(f"{_titulo(e.get('estrategia', ''), actual)} pasó a {estado}.")
    for nombre, e in n["alertas"][:3]:
        texto = e.get("diagnostico_texto") or ""
        acumulado = e.get("acumulado")
        extra = ""
        if isinstance(acumulado, (int, float)):
            cifra = f"{abs(acumulado):,.0f}".replace(",", " ")
            extra = f"; lleva {'menos ' if acumulado < 0 else ''}{cifra} dólares en papel"
        motivo = texto.split(":")[0].lower() if texto else ESTADOS.get(e["diagnostico"], e["diagnostico"])
        partes.append(f"Ojo: {e['titulo']} está en {motivo}{extra}.")
    if n["biblioteca_nuevas"]:
        partes.append(f"Guardó {n['biblioteca_nuevas']} estrategias más en la biblioteca.")
    if not (altas or n["cambios"] or n["alertas"] or n["biblioteca_nuevas"]):
        partes.append("No hay nada nuevo desde la última vez que te conté.")
    return " ".join(partes)


def estado(actual: dict) -> str:
    estrategias = actual["estrategias"].values()
    cuenta: dict[str, int] = {}
    for e in estrategias:
        cuenta[e.get("estado") or "?"] = cuenta.get(e.get("estado") or "?", 0) + 1
    alertas = [e["titulo"] for e in estrategias if e.get("diagnostico") in ("alerta", "rota")]
    texto = (f"El minero tiene {sum(cuenta.values())} estrategias activas: " +
             ", ".join(f"{n} {ESTADOS.get(k, k)}" for k, n in cuenta.items()) +
             f". En la biblioteca hay {actual['biblioteca']}.")
    if alertas:
        texto += " En alerta: " + ", ".join(alertas[:3]) + "."
    return texto


def leer_visto() -> dict | None:
    ruta = ruta_estado()
    if not ruta.exists():
        return None
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def guardar_visto(f: dict) -> None:
    ruta = ruta_estado()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(f, ensure_ascii=False), encoding="utf-8")


logger = logger.bind(modulo="minero")
