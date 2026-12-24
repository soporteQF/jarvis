"""Los navegadores instalados en Windows y cuál es el predeterminado (desde el registro)."""

from __future__ import annotations

import re
import winreg

from .base import Navegador

_RAICES = [
    (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Clients\StartMenuInternet"),
    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Clients\StartMenuInternet"),
    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Clients\StartMenuInternet"),
]


def _valor(raiz, ruta: str, nombre: str = "") -> str | None:
    try:
        with winreg.OpenKey(raiz, ruta) as k:
            return str(winreg.QueryValueEx(k, nombre)[0])
    except OSError:
        return None


def _exe(comando: str | None) -> str | None:
    if not comando:
        return None
    m = re.match(r'\s*"([^"]+)"', comando) or re.match(r"\s*(\S+\.exe)", comando, re.I)
    return m.group(1) if m else None


def _nombre_corto(nombre: str, exe: str) -> str:
    base = exe.lower().rsplit("\\", 1)[-1]
    conocidos = {"chrome.exe": "Chrome", "msedge.exe": "Edge", "firefox.exe": "Firefox", "brave.exe": "Brave",
                 "opera.exe": "Opera", "launcher.exe": "Opera", "vivaldi.exe": "Vivaldi", "arc.exe": "Arc",
                 "zen.exe": "Zen", "librewolf.exe": "LibreWolf", "iexplore.exe": "Internet Explorer"}
    if "opera gx" in nombre.lower():
        return "Opera GX"
    return conocidos.get(base, nombre)


def instalados() -> list[Navegador]:
    vistos: dict[str, Navegador] = {}
    for raiz, ruta in _RAICES:
        try:
            k = winreg.OpenKey(raiz, ruta)
        except OSError:
            continue
        with k:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(k, i)
                except OSError:
                    break
                i += 1
                nombre = _valor(raiz, f"{ruta}\\{sub}") or sub
                exe = _exe(_valor(raiz, f"{ruta}\\{sub}\\shell\\open\\command"))
                if exe and exe.lower() not in vistos and "iexplore" not in exe.lower():
                    vistos[exe.lower()] = Navegador(_nombre_corto(nombre, exe), exe)
    return list(vistos.values())


def predeterminado() -> str | None:
    """Ruta del .exe del navegador predeterminado de Windows."""
    progid = _valor(winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice", "ProgId")
    if not progid:
        return None
    return _exe(_valor(winreg.HKEY_CLASSES_ROOT, rf"{progid}\shell\open\command"))
