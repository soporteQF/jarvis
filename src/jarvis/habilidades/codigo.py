"""Tus proyectos de código y Claude.

- abrir_proyecto: abre un repositorio tuyo en VS Code.
- trabajar_en_codigo: abre Claude Code en el proyecto con la tarea que dictes.
  Usa TU plan de Claude, así que solo se hace cuando lo pides y con tu "sí".
- escribir_a_claude: abre Claude en el navegador y deja escrito tu mensaje.
"""

from __future__ import annotations

import asyncio
import os
import re
import time
from pathlib import Path
from urllib.parse import quote

from rapidfuzz import fuzz, process

from ..config import Config
from ..plataforma import Plataforma
from ..texto import normalizar
from .registro import Habilidad, Registro, Resultado

DESTINOS = {
    "duet": "https://claude.ai/messages",
    "chat": "https://claude.ai/new",
}


def buscar_repos(carpetas: list[str], profundidad: int = 2) -> dict[str, Path]:
    """Encuentra repositorios git (carpetas con .git) en tus carpetas habituales."""
    repos: dict[str, Path] = {}

    def recorrer(carpeta: Path, nivel: int) -> None:
        try:
            if (carpeta / ".git").exists():
                repos.setdefault(carpeta.name, carpeta)
                return
            if nivel >= profundidad:
                return
            for hija in carpeta.iterdir():
                if hija.is_dir() and not hija.name.startswith((".", "$")) and hija.name not in ("node_modules", "AppData"):
                    recorrer(hija, nivel + 1)
        except (PermissionError, OSError):
            return

    for c in carpetas:
        ruta = Path(os.path.expanduser(c))
        if ruta.is_dir():
            recorrer(ruta, 0)
    return repos


def buscar_carpetas(carpetas: list[str], profundidad: int = 2) -> dict[str, Path]:
    """Todas las carpetas (no solo repositorios), para proyectos que aún no usan git."""
    encontradas: dict[str, Path] = {}

    def recorrer(carpeta: Path, nivel: int) -> None:
        if nivel > profundidad:
            return
        try:
            for hija in carpeta.iterdir():
                if hija.is_dir() and not hija.name.startswith((".", "$")) and hija.name not in ("node_modules", "AppData"):
                    encontradas.setdefault(hija.name, hija)
                    recorrer(hija, nivel + 1)
        except (PermissionError, OSError):
            return

    for c in carpetas:
        ruta = Path(os.path.expanduser(c))
        if ruta.is_dir() and ruta != Path.home():
            recorrer(ruta, 1)
    return encontradas


class Proyectos:
    def __init__(self, config: Config):
        self._carpetas = config.codigo.carpetas
        self._repos: dict[str, Path] | None = None
        self._cuando = 0.0

    def todos(self) -> dict[str, Path]:
        if self._repos is None or time.monotonic() - self._cuando > 300:
            self._repos = buscar_repos(self._carpetas)
            self._cuando = time.monotonic()
        return self._repos

    @staticmethod
    def _elegir(nombre: str, opciones: dict[str, Path], corte: int) -> Path | None:
        if not opciones:
            return None
        claves = {normalizar(k).replace("-", " ").replace("_", " "): v for k, v in opciones.items()}
        buscado = normalizar(nombre).replace("-", " ").replace("_", " ")
        buscado = re.sub(r"^(el |la |mi )?(proyecto|repo|repositorio|carpeta) ", "", buscado)
        if buscado in claves:
            return claves[buscado]
        mejor = process.extractOne(buscado, list(claves), scorer=fuzz.WRatio, score_cutoff=corte)
        return claves[mejor[0]] if mejor else None

    def buscar(self, nombre: str) -> Path | None:
        """Primero entre tus repositorios; si no, cualquier carpeta con ese nombre."""
        return self._elegir(nombre, self.todos(), 75) or self._elegir(
            nombre, buscar_carpetas(self._carpetas), 88
        )

    def parecidos(self, nombre: str, n: int = 4) -> list[str]:
        nombres = list(self.todos())
        return [m[0] for m in process.extract(normalizar(nombre), nombres, scorer=fuzz.WRatio, limit=n)]


def registrar(registro: Registro, config: Config, plataforma: Plataforma) -> Proyectos:
    proyectos = Proyectos(config)

    async def abrir_proyecto(proyecto: str) -> Resultado:
        """Abre uno de tus proyectos en VS Code."""
        ruta = await asyncio.to_thread(proyectos.buscar, proyecto)
        if ruta is None:
            parecidos = await asyncio.to_thread(proyectos.parecidos, proyecto)
            return Resultado(
                f"No encontré el proyecto {proyecto} en tu computadora.", ok=False,
                datos={"proyectos_parecidos": parecidos},
            )
        ok = await asyncio.to_thread(plataforma.abrir_con, "code", str(ruta))
        if not ok:
            ok = await asyncio.to_thread(plataforma.abrir, str(ruta))
            return Resultado(f"No encontré VS Code; abrí la carpeta de {ruta.name}." if ok else "No pude abrirlo.", ok=ok)
        return Resultado(f"Abriendo {ruta.name} en VS Code.", datos={"ruta": str(ruta)})

    async def trabajar_en_codigo(proyecto: str, tarea: str) -> Resultado:
        """Abre Claude Code en tu proyecto con la tarea. Usa tu plan de Claude: pide tu "sí"."""
        ruta = await asyncio.to_thread(proyectos.buscar, proyecto)
        if ruta is None:
            return Resultado(f"No encontré el proyecto {proyecto} en tu computadora.", ok=False)
        if not await asyncio.to_thread(plataforma.existe_comando, config.codigo.comando_claude):
            return Resultado("No encontré Claude Code instalado en tu computadora.", ok=False)

        async def hacerlo() -> Resultado:
            ok = await asyncio.to_thread(
                plataforma.abrir_terminal, str(ruta), [config.codigo.comando_claude, tarea]
            )
            if not ok:
                return Resultado("No pude abrir la terminal.", ok=False)
            return Resultado(f"Listo, Claude Code está trabajando en {ruta.name}. Lo ves en la terminal.")

        return Resultado(
            f"¿Abro Claude Code en {ruta.name} para: {tarea}? Usará tu plan de Claude.",
            confirmar=hacerlo,
        )

    async def escribir_a_claude(mensaje: str, destino: str = "duet") -> Resultado:
        """Abre Claude en el navegador y deja escrito el mensaje, sin enviarlo."""
        url = DESTINOS.get(destino, DESTINOS["duet"])
        if destino == "chat":
            url += "?q=" + quote(mensaje)
        ok = await asyncio.to_thread(plataforma.abrir_url, url)
        if not ok:
            return Resultado("No pude abrir el navegador.", ok=False)
        await asyncio.to_thread(plataforma.copiar, mensaje)
        if destino == "chat":
            return Resultado("Abrí Claude con tu mensaje. Si no aparece escrito, pégalo con Control V y envíalo.")
        if plataforma.manos_disponibles():
            await asyncio.sleep(5)  # que cargue la página
            if await asyncio.to_thread(plataforma.escribir, mensaje, False):
                return Resultado("Abrí Claude y dejé tu mensaje escrito. Revísalo; si quieres, dime 'envíalo'.")
        return Resultado("Abrí Claude y dejé tu mensaje copiado: pégalo con Control V y envíalo.")

    p = {"type": "string"}
    registro.agregar(Habilidad(
        "abrir_proyecto", "Abre un proyecto de código del usuario en VS Code.", abrir_proyecto,
        {"proyecto": {"type": "string", "description": "Nombre del proyecto, por ejemplo mi-app"}}, ["proyecto"],
    ))
    registro.agregar(Habilidad(
        "trabajar_en_codigo",
        "Abre Claude Code en un proyecto del usuario con una tarea de programación. Úsala SOLO cuando el usuario "
        "pida explícitamente usar Claude Code; usa su plan de Claude y pide confirmación.",
        trabajar_en_codigo,
        {"proyecto": p, "tarea": {"type": "string", "description": "La tarea, con las palabras del usuario"}},
        ["proyecto", "tarea"], riesgosa=True,
    ))
    registro.agregar(Habilidad(
        "escribir_a_claude",
        "Abre Claude en el navegador y deja escrito un mensaje del usuario sin enviarlo. destino 'duet' es "
        "su asistente Claude Duet (claude.ai/messages); 'chat' es un chat nuevo de Claude.",
        escribir_a_claude,
        {"mensaje": p, "destino": {"type": "string", "enum": ["duet", "chat"]}}, ["mensaje"],
    ))
    return proyectos
