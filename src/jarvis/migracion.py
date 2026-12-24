"""Al pasar Jarvis a un repositorio público, lo personal dejó de estar en GitHub: tu perfil
(config/perfil.md) y la dirección de tu minero ahora viven solo en tu laptop.

Esta migración corre una vez al arrancar después de esa actualización: busca tu perfil y la dirección
del minero en la versión anterior que quedó guardada en la copia de git de tu laptop y los deja en
config/perfil.md y config/jarvis.yaml. No sube nada a ningún lado.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from loguru import logger

from .config import RAIZ

MARCA = "migracion_publico.ok"


def _git(raiz: Path, *args: str) -> subprocess.CompletedProcess:
    import sys

    return subprocess.run(["git", "-C", str(raiz), *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=30,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0)


def _versiones_anteriores(raiz: Path) -> list[str]:
    """Los commits por los que pasó tu copia (el historial de movimientos de git), del más nuevo al más viejo."""
    try:
        r = _git(raiz, "reflog", "--format=%H", "-n", "300")
    except (OSError, subprocess.SubprocessError):
        return []
    vistos: list[str] = []
    for sha in r.stdout.split():
        if sha not in vistos:
            vistos.append(sha)
    return vistos


def _archivo_en(raiz: Path, sha: str, ruta: str) -> str | None:
    try:
        r = _git(raiz, "show", f"{sha}:{ruta}")
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def migrar(raiz: Path = RAIZ) -> list[str]:
    """Devuelve lo que recuperó (para el registro). No hace nada si ya corrió o si no hay git."""
    marca = raiz / "datos" / MARCA
    if marca.exists() or not (raiz / ".git").exists():
        return []
    hechos: list[str] = []
    try:
        shas = _versiones_anteriores(raiz)
        perfil = raiz / "config" / "perfil.md"
        if not perfil.exists():
            for sha in shas:
                texto = _archivo_en(raiz, sha, "config/perfil.md")
                if texto and texto.strip():
                    perfil.write_text(texto, encoding="utf-8")
                    hechos.append("perfil")
                    break
        ruta_yaml = raiz / "config" / "jarvis.yaml"
        if ruta_yaml.exists():
            import yaml

            from .app.ajustes import poner

            texto = ruta_yaml.read_text(encoding="utf-8")
            datos = yaml.safe_load(texto) or {}
            nuevo = texto
            if not datos.get("minero_repo"):
                for sha in shas:
                    fuente = _archivo_en(raiz, sha, "src/jarvis/config.py") or ""
                    repo = re.search(r'minero_repo: str = "([^"]+)"', fuente)
                    if repo:
                        nuevo = poner(nuevo, "minero_repo", repo.group(1))
                        archivo = re.search(r'minero_archivo: str = "([^"]+)"', fuente)
                        if archivo and not datos.get("minero_archivo"):
                            nuevo = poner(nuevo, "minero_archivo", archivo.group(1))
                        hechos.append("minero")
                        break
            if (datos.get("cerebro") or {}).get("historial") == 30:
                nuevo = poner(nuevo, "cerebro.historial", 16)  # menos tokens por pedido al cerebro gratis
                hechos.append("historial")
            if nuevo != texto:
                ruta_yaml.write_text(nuevo, encoding="utf-8")
        marca.parent.mkdir(parents=True, exist_ok=True)
        marca.write_text(", ".join(hechos) or "nada", encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        logger.warning(f"No pude recuperar tu perfil de la versión anterior: {e}")
    if hechos:
        logger.info(f"Recuperé de la versión anterior: {', '.join(hechos)}")
    return hechos
