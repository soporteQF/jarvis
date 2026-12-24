"""Que Jarvis arranque solo al prender la laptop (acceso directo en la carpeta Inicio)."""

from __future__ import annotations

import base64
import os
import subprocess
import sys
from pathlib import Path

from ..config import RAIZ


def carpeta_inicio() -> Path:
    return Path(os.environ.get("APPDATA", Path.home())) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def acceso() -> Path:
    return carpeta_inicio() / "Jarvis.lnk"


def pythonw() -> Path:
    """El Python sin ventana negra del entorno de Jarvis."""
    candidato = Path(sys.executable).with_name("pythonw.exe")
    if candidato.exists():
        return candidato
    venv = RAIZ / ".venv" / "Scripts" / "pythonw.exe"
    return venv if venv.exists() else Path(sys.executable)


def crear_acceso(destino: Path, argumentos: str, icono: Path | None = None, carpeta: Path = RAIZ) -> None:
    """Crea un acceso directo .lnk con PowerShell (sin dependencias extra)."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    guion = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:J_LNK);"
        "$s.TargetPath=$env:J_EXE;$s.Arguments=$env:J_ARGS;$s.WorkingDirectory=$env:J_DIR;"
        "if($env:J_ICO){$s.IconLocation=$env:J_ICO};$s.Description='Jarvis';$s.Save()"
    )
    entorno = {
        **os.environ,
        "J_LNK": str(destino), "J_EXE": str(pythonw()), "J_ARGS": argumentos,
        "J_DIR": str(carpeta), "J_ICO": str(icono) if icono else "",
    }
    codificado = base64.b64encode(guion.encode("utf-16-le")).decode()
    subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", codificado],
        env=entorno, check=True, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def activado() -> bool:
    return acceso().exists()


def activar(icono: Path | None = None) -> None:
    if sys.platform != "win32":
        raise RuntimeError("Solo en Windows")
    crear_acceso(acceso(), "-m jarvis app --oculto", icono)


def desactivar() -> None:
    try:
        acceso().unlink()
    except FileNotFoundError:
        pass
