"""Actualizar Jarvis con un botón, sin bajar ZIPs.

Funciona cuando la carpeta de Jarvis es una copia de git del repositorio (el
instalador te ofrece dejarla así una vez). Tu configuración, tus llaves y los
modelos no están en git, así que nunca se tocan.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from ..config import RAIZ

SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class Novedades:
    disponible: bool
    cantidad: int = 0
    cambios: list[str] = field(default_factory=list)
    motivo: str = ""


def _git(carpeta: Path, *args: str, timeout: float = 120) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(carpeta), *args], capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=timeout, creationflags=SIN_VENTANA,
    )


def puede_actualizar(carpeta: Path = RAIZ) -> tuple[bool, str]:
    if shutil.which("git") is None:
        return False, "Falta Git. Corre instalar.bat una vez más y acepta dejar Jarvis listo para actualizarse solo."
    if not (carpeta / ".git").exists():
        return False, "Esta carpeta vino de un ZIP. Corre instalar.bat una vez más y acepta dejar Jarvis listo para actualizarse solo."
    return True, ""


def buscar(carpeta: Path = RAIZ, rama: str = "main") -> Novedades:
    ok, motivo = puede_actualizar(carpeta)
    if not ok:
        return Novedades(False, motivo=motivo)
    r = _git(carpeta, "fetch", "--quiet", "origin", rama)
    if r.returncode != 0:
        return Novedades(False, motivo="No pude revisar GitHub: " + (r.stderr.strip().splitlines() or ["sin conexión"])[-1])
    n = _git(carpeta, "rev-list", "--count", f"HEAD..origin/{rama}")
    cantidad = int(n.stdout.strip() or 0) if n.returncode == 0 else 0
    cambios = []
    if cantidad:
        log = _git(carpeta, "log", "--format=%s", f"HEAD..origin/{rama}", "-n", "8")
        cambios = [line for line in log.stdout.splitlines() if line.strip()]
    return Novedades(cantidad > 0, cantidad, cambios)


def bajar(carpeta: Path = RAIZ, rama: str = "main", avisar: Callable[[str], None] = print) -> bool:
    """Trae el código nuevo de GitHub (tu config, llaves y modelos no se tocan)."""
    ok, motivo = puede_actualizar(carpeta)
    if not ok:
        avisar(motivo)
        return False
    avisar("Bajando la versión nueva…")
    r = _git(carpeta, "fetch", "--quiet", "origin", rama)
    if r.returncode != 0:
        avisar("No pude conectar con GitHub.")
        return False
    r = _git(carpeta, "merge", "--ff-only", f"origin/{rama}")
    if r.returncode != 0:
        # Archivos del programa cambiados a mano: se dejan como en GitHub.
        r = _git(carpeta, "checkout", "-f", "-B", rama, f"origin/{rama}")
        if r.returncode != 0:
            avisar("No pude aplicar la actualización: " + r.stderr.strip()[-200:])
            return False
    return True


def python_consola() -> Path:
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe":
        python = python.with_name("python.exe")
    return python


def lanzar_instalador(esperar_pid: int, carpeta: Path = RAIZ) -> None:
    """Abre una ventanita que termina la actualización cuando Jarvis se cierra y lo vuelve a abrir.

    Hace falta cerrar Jarvis primero: Windows no deja reemplazar librerías que están en uso.
    """
    subprocess.Popen(
        [str(python_consola()), "-m", "jarvis", "actualizar", "--esperar", str(esperar_pid)],
        cwd=carpeta, creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
    )


def terminar_instalacion(esperar_pid: int | None, carpeta: Path = RAIZ, reabrir: bool = True) -> int:
    """Lo que hace la ventanita: espera, instala lo nuevo, baja modelos y reabre Jarvis."""
    import time

    print("Actualizando Jarvis… no cierres esta ventana.")
    if esperar_pid:
        for _ in range(120):
            if not _vive(esperar_pid):
                break
            time.sleep(0.5)
    python = python_consola()
    r = subprocess.run([str(python), "-m", "pip", "install", "--disable-pip-version-check", "-e", str(carpeta)],
                       cwd=carpeta)
    if r.returncode != 0:
        print("No se pudo instalar. Corre instalar.bat.")
        input("Enter para cerrar…")
        return 1
    subprocess.run([str(python), "-m", "jarvis", "descargar"], cwd=carpeta)
    if reabrir:
        from .autoarranque import pythonw

        subprocess.Popen([str(pythonw()), "-m", "jarvis", "app"], cwd=carpeta,
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
    print("Listo.")
    return 0


def _vive(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes

        manejador = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not manejador:
            return False
        codigo = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(manejador, ctypes.byref(codigo))
        ctypes.windll.kernel32.CloseHandle(manejador)
        return codigo.value == 259  # STILL_ACTIVE
    import os

    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True
