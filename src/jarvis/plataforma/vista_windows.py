"""Lo que Jarvis hace en Windows sin UI Automation: capturar la pantalla, leer su texto
con el OCR que trae Windows, hacer clic en un punto, manejar ventanas y ajustes
(brillo, modo oscuro), el portapapeles y la papelera de reciclaje.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import time
from ctypes import wintypes

from loguru import logger

from .base import Palabra

SIN_VENTANA = 0x08000000
user32 = ctypes.windll.user32  # type: ignore[attr-defined]


def _dpi_fisico() -> None:
    """Que capturas y clics usen los mismos píxeles reales aunque Windows esté al 125 % o 150 %."""
    try:
        user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ ventanas
def _pid_de(hwnd) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _titulo(hwnd) -> str:
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _rect(hwnd) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    _dpi_fisico()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def ventanas_visibles() -> list[int]:
    """Ventanas de primer nivel visibles y con título, de arriba hacia abajo."""
    hallado = []
    hwnd = user32.GetTopWindow(None)
    while hwnd:
        if user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd) and _titulo(hwnd).strip():
            hallado.append(hwnd)
        hwnd = user32.GetWindow(hwnd, 2)  # GW_HWNDNEXT
    return hallado


def es_propia(hwnd) -> bool:
    return bool(hwnd) and _pid_de(hwnd) == os.getpid()


def ventana_objetivo(activar: bool = True) -> int | None:
    """La ventana sobre la que hay que actuar: la de adelante, salvo que sea la de Jarvis;
    entonces la siguiente (la que estabas usando antes de escribirle a Jarvis)."""
    frente = user32.GetForegroundWindow()
    if frente and not es_propia(frente):
        return frente
    for hwnd in ventanas_visibles():
        if not es_propia(hwnd) and _titulo(hwnd) not in ("Program Manager",):
            if activar:
                enfocar_hwnd(hwnd)
            return hwnd
    return frente or None


def enfocar_hwnd(hwnd) -> None:
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
    # Truco conocido: Windows solo deja traer ventanas al frente tras una tecla.
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    user32.SetForegroundWindow(hwnd)
    time.sleep(0.15)


def rects_propios() -> list[tuple[int, int, int, int]]:
    return [_rect(h) for h in ventanas_visibles() if es_propia(h)]


def accion_ventana(accion: str, hwnd=None) -> str | None:
    hwnd = hwnd or ventana_objetivo()
    if not hwnd:
        return None
    titulo = _titulo(hwnd)
    if accion == "minimizar":
        user32.ShowWindow(hwnd, 6)
    elif accion == "maximizar":
        user32.ShowWindow(hwnd, 3)
    elif accion == "restaurar":
        user32.ShowWindow(hwnd, 9)
    elif accion == "cerrar":
        user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE: la app pregunta si quieres guardar
    elif accion in ("izquierda", "derecha"):
        enfocar_hwnd(hwnd)
        tecla = 0x25 if accion == "izquierda" else 0x27
        user32.keybd_event(0x5B, 0, 0, 0)
        user32.keybd_event(tecla, 0, 0, 0)
        user32.keybd_event(tecla, 0, 2, 0)
        user32.keybd_event(0x5B, 0, 2, 0)
    else:
        return None
    return titulo


def mostrar_escritorio() -> bool:
    user32.keybd_event(0x5B, 0, 0, 0)
    user32.keybd_event(0x44, 0, 0, 0)
    user32.keybd_event(0x44, 0, 2, 0)
    user32.keybd_event(0x5B, 0, 2, 0)
    return True


def titulo_activo() -> str:
    h = user32.GetForegroundWindow()
    return _titulo(h) if h else ""


# ------------------------------------------------------------- pantalla
def captura(tapar_propias: bool = True):
    """Captura la pantalla principal en píxeles reales. Tapa la ventana de Jarvis para no
    confundirse con su propia conversación."""
    from PIL import ImageDraw, ImageGrab

    _dpi_fisico()
    img = ImageGrab.grab()
    if tapar_propias:
        d = ImageDraw.Draw(img)
        for r in rects_propios():
            d.rectangle(r, fill=(40, 40, 40))
    return img


def leer_texto(imagen) -> list[Palabra] | None:
    """Lee el texto de una imagen con el OCR de Windows (local, gratis). None si no hay OCR."""
    try:
        import asyncio

        from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.media.ocr import OcrEngine
    except Exception as e:  # noqa: BLE001
        logger.debug(f"Sin OCR de Windows: {e}")
        return None
    motor = OcrEngine.try_create_from_user_profile_languages()
    if motor is None:
        langs = list(OcrEngine.available_recognizer_languages)
        motor = OcrEngine.try_create_from_language(langs[0]) if langs else None
    if motor is None:
        return None
    img = imagen.convert("RGBA")
    limite = int(OcrEngine.max_image_dimension or 10000)
    escala = 1.0
    if max(img.size) > limite:
        escala = limite / max(img.size)
        img = img.resize((int(img.width * escala), int(img.height * escala)))
    r, g, b, a = img.split()
    from PIL import Image

    datos = Image.merge("RGBA", (b, g, r, a)).tobytes()
    bmp = SoftwareBitmap.create_copy_from_buffer(datos, BitmapPixelFormat.BGRA8, img.width, img.height,
                                                 BitmapAlphaMode.PREMULTIPLIED)

    async def reconocer():
        return await motor.recognize_async(bmp)

    resultado = asyncio.run(reconocer())
    palabras = []
    for linea in resultado.lines:
        for w in linea.words:
            rc = w.bounding_rect
            palabras.append(Palabra(w.text, int(rc.x / escala), int(rc.y / escala),
                                    int(rc.width / escala), int(rc.height / escala)))
    return palabras


def clic_en(x: int, y: int, boton: str = "izquierdo", doble: bool = False) -> bool:
    _dpi_fisico()
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.05)
    abajo, arriba = (0x0008, 0x0010) if boton == "derecho" else (0x0002, 0x0004)
    for _ in range(2 if doble else 1):
        user32.mouse_event(abajo, 0, 0, 0, 0)
        user32.mouse_event(arriba, 0, 0, 0, 0)
        time.sleep(0.08)
    return True


def cursor() -> tuple[int, int]:
    _dpi_fisico()
    p = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


# --------------------------------------------------------------- ajustes
def _ps(comando: str) -> tuple[bool, str]:
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", comando],
                       capture_output=True, timeout=15, creationflags=SIN_VENTANA)
    return r.returncode == 0, (r.stdout or b"").decode("utf-8", "replace").strip()


def brillo() -> int | None:
    ok, salida = _ps("(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness "
                     "-ErrorAction Stop | Select-Object -First 1).CurrentBrightness")
    return int(salida) if ok and salida.strip().isdigit() else None


def poner_brillo(nivel: int) -> bool:
    nivel = max(0, min(100, int(nivel)))
    ok, _ = _ps("Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods -ErrorAction Stop | "
                f"Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{{Timeout=1; Brightness={nivel}}}")
    return ok


def modo_oscuro(activar: bool) -> bool:
    import winreg

    valor = 0 if activar else 1
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                        r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", 0,
                        winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "AppsUseLightTheme", 0, winreg.REG_DWORD, valor)
        winreg.SetValueEx(k, "SystemUsesLightTheme", 0, winreg.REG_DWORD, valor)
    # Avisa a las ventanas para que cambien sin reiniciar.
    user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "ImmersiveColorSet", 0x0002, 300, None)
    return True


def leer_portapapeles() -> str:
    import uiautomation as auto

    with auto.UIAutomationInitializerInThread():
        try:
            return auto.GetClipboardText() or ""
        except Exception:  # noqa: BLE001
            return ""


def a_la_papelera(ruta: str) -> bool:
    """Manda un archivo o carpeta a la papelera de reciclaje (se puede recuperar)."""

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]

    op = SHFILEOPSTRUCTW()
    op.wFunc = 3  # FO_DELETE
    op.pFrom = os.path.abspath(ruta) + "\0"
    op.fFlags = 0x0040 | 0x0010 | 0x0400 | 0x0004  # ALLOWUNDO | NOCONFIRMATION | NOERRORUI | SILENT
    return ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) == 0 and not op.fAnyOperationsAborted
