"""Las "manos" de Jarvis en Windows: ver la ventana activa, hacer clic, escribir,
usar atajos y cambiar de ventana.

Lee la interfaz de Windows (UI Automation) igual que un lector de pantalla: no
necesita capturas ni un modelo con visión. Misma idea que Windows-MCP (MIT), pero
dentro de Jarvis, sin servidor aparte ni telemetría.
"""

from __future__ import annotations

import re
import subprocess
import time

from loguru import logger
from rapidfuzz import fuzz, process

from .base import Elemento

INTERACTIVOS = {
    "ButtonControl": "botón", "EditControl": "campo", "HyperlinkControl": "enlace",
    "MenuItemControl": "menú", "ListItemControl": "elemento", "TabItemControl": "pestaña",
    "CheckBoxControl": "casilla", "RadioButtonControl": "opción", "ComboBoxControl": "lista",
    "TreeItemControl": "carpeta", "DocumentControl": "documento", "SplitButtonControl": "botón",
    "DataItemControl": "fila", "MenuBarControl": "menú", "SliderControl": "control",
}

TECLAS = {
    "ctrl": "{Ctrl}", "control": "{Ctrl}", "alt": "{Alt}", "shift": "{Shift}", "mayus": "{Shift}",
    "win": "{Win}", "windows": "{Win}", "enter": "{Enter}", "intro": "{Enter}", "esc": "{Esc}",
    "escape": "{Esc}", "tab": "{Tab}", "espacio": "{Space}", "space": "{Space}",
    "borrar": "{Back}", "retroceso": "{Back}", "suprimir": "{Delete}", "delete": "{Delete}",
    "arriba": "{Up}", "abajo": "{Down}", "izquierda": "{Left}", "derecha": "{Right}",
    "inicio": "{Home}", "fin": "{End}", "mas": "{Add}", "menos": "{Subtract}", "repag": "{PageUp}", "avpag": "{PageDown}",
    **{f"f{i}": f"{{F{i}}}" for i in range(1, 13)},
}


def combo_a_sendkeys(combo: str) -> str:
    """'ctrl+shift+t' -> '{Ctrl}{Shift}t'. En uiautomation las modificadoras se sostienen
    hasta la siguiente tecla, así que basta con ponerlas en orden."""
    partes = [p.strip().lower() for p in re.split(r"[+ ]+", combo) if p.strip()]
    salida = ""
    for p in partes:
        if p in TECLAS:
            salida += TECLAS[p]
        elif len(p) == 1 and p.isalnum():
            salida += p
        else:
            raise ValueError(f"No conozco la tecla '{p}'")
    return salida


class ManosWindows:
    def __init__(self):
        import uiautomation as auto

        self.auto = auto
        auto.SetGlobalSearchTimeout(2)
        self._ultimos: list = []

    def _en_hilo(self):
        return self.auto.UIAutomationInitializerInThread()

    def ventanas(self) -> list[str]:
        with self._en_hilo():
            nombres = []
            for v in self.auto.GetRootControl().GetChildren():
                try:
                    if v.Name and not v.IsOffscreen and v.ControlTypeName in ("WindowControl", "PaneControl"):
                        nombres.append(v.Name)
                except Exception:  # noqa: BLE001
                    continue
            return nombres

    def enfocar(self, nombre: str) -> str | None:
        with self._en_hilo():
            import os

            ventanas = [v for v in self.auto.GetRootControl().GetChildren()
                        if v.Name and getattr(v, "ProcessId", 0) != os.getpid()]
            mejor = process.extractOne(nombre, [v.Name for v in ventanas], scorer=fuzz.partial_ratio, score_cutoff=70)
            if not mejor:
                return None
            v = ventanas[mejor[2]]
            try:
                v.SetActive()
            except Exception:  # noqa: BLE001
                v.SwitchToThisWindow()
            return v.Name

    def _ventana(self):
        """La ventana donde actuar; si adelante está la de Jarvis, la que usabas antes."""
        from .vista_windows import ventana_objetivo

        hwnd = ventana_objetivo()
        return self.auto.ControlFromHandle(hwnd) if hwnd else self.auto.GetForegroundControl()

    def ver(self, maximo: int = 50) -> tuple[str, list[Elemento]]:
        with self._en_hilo():
            ventana = self._ventana()
            titulo = ventana.Name or ""
            encontrados, elementos = [], []
            inicio = time.monotonic()
            for control, _ in self.auto.WalkControl(ventana, maxDepth=14):
                if time.monotonic() - inicio > 4 or len(elementos) >= maximo:
                    break
                tipo = INTERACTIVOS.get(control.ControlTypeName)
                try:
                    if not tipo or control.IsOffscreen or not control.IsEnabled:
                        continue
                    nombre = (control.Name or "").strip()
                    if not nombre and tipo != "campo":
                        continue
                    valor = ""
                    if tipo == "campo":
                        try:
                            valor = control.GetValuePattern().Value[:80]
                        except Exception:  # noqa: BLE001
                            pass
                except Exception:  # noqa: BLE001
                    continue
                encontrados.append(control)
                elementos.append(Elemento(len(elementos) + 1, tipo, nombre[:80], valor))
            self._ultimos = encontrados
            return titulo, elementos

    def clic(self, objetivo: str) -> str | None:
        with self._en_hilo():
            control = None
            if str(objetivo).strip().isdigit():
                i = int(objetivo) - 1
                if 0 <= i < len(self._ultimos):
                    control = self._ultimos[i]
            if control is None:
                if not self._ultimos:
                    self.ver()
                nombres = [c.Name or "" for c in self._ultimos]
                mejor = process.extractOne(objetivo, nombres, scorer=fuzz.WRatio, score_cutoff=70)
                if mejor:
                    control = self._ultimos[mejor[2]]
            if control is None:
                return None
            nombre = control.Name or "elemento"
            try:
                control.GetInvokePattern().Invoke()
            except Exception:  # noqa: BLE001
                control.Click(simulateMove=False)
            return nombre

    def escribir(self, texto: str, enter: bool = False) -> bool:
        with self._en_hilo():
            self._ventana()
            # Pegar es más rápido y respeta tildes y signos; luego se deja el portapapeles como estaba.
            anterior = None
            try:
                anterior = self.auto.GetClipboardText()
            except Exception:  # noqa: BLE001
                pass
            self.auto.SetClipboardText(texto)
            self.auto.SendKeys("{Ctrl}v", waitTime=0.2)
            if enter:
                self.auto.SendKeys("{Enter}", waitTime=0.1)
            if anterior is not None:
                time.sleep(0.3)
                try:
                    self.auto.SetClipboardText(anterior)
                except Exception:  # noqa: BLE001
                    pass
            return True

    def teclas(self, combo: str) -> bool:
        with self._en_hilo():
            if not combo.lower().startswith("win"):
                self._ventana()
            self.auto.SendKeys(combo_a_sendkeys(combo), waitTime=0.2)
            return True

    def desplazar(self, direccion: str, veces: int = 3) -> bool:
        with self._en_hilo():
            ventana = self._ventana()
            if direccion.startswith("arr"):
                ventana.WheelUp(wheelTimes=veces, waitTime=0.1)
            else:
                ventana.WheelDown(wheelTimes=veces, waitTime=0.1)
            return True

    def copiar_con(self, *combos: str, salir: str | None = None) -> str | None:
        """Presiona atajos que copian algo (ctrl+l, ctrl+c…) y devuelve lo copiado, dejando
        el portapapeles como estaba."""
        with self._en_hilo():
            self._ventana()
            try:
                anterior = self.auto.GetClipboardText()
            except Exception:  # noqa: BLE001
                anterior = None
            marca = "\u2063jarvis\u2063"
            self.auto.SetClipboardText(marca)
            for combo in combos:
                self.auto.SendKeys(combo_a_sendkeys(combo), waitTime=0.15)
            time.sleep(0.25)
            try:
                copiado = self.auto.GetClipboardText()
            except Exception:  # noqa: BLE001
                copiado = None
            if salir:
                self.auto.SendKeys(combo_a_sendkeys(salir), waitTime=0.1)
            try:
                self.auto.SetClipboardText(anterior if anterior is not None else "")
            except Exception:  # noqa: BLE001
                pass
            return None if not copiado or copiado == marca else copiado

    def copiar(self, texto: str) -> bool:
        with self._en_hilo():
            self.auto.SetClipboardText(texto)
            return True


def powershell(comando: str, timeout: float = 30) -> tuple[bool, str]:
    """Ejecuta un comando de PowerShell y devuelve (ok, salida recortada)."""
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + comando],
            capture_output=True, timeout=timeout, creationflags=0x08000000,
        )
    except subprocess.TimeoutExpired:
        return False, "El comando tardó demasiado y lo detuve."
    salida = (r.stdout or b"").decode("utf-8", "replace") + (r.stderr or b"").decode("utf-8", "replace")
    logger.info(f"PowerShell ({r.returncode}): {comando}")
    return r.returncode == 0, salida.strip()[:1500]
