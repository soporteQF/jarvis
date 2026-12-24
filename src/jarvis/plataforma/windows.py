"""Acciones reales en Windows 10/11.

Usa solo herramientas que ya trae Windows (ShellExecute, PowerShell, teclas
multimedia) y pycaw para el volumen exacto.
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
from pathlib import Path

from loguru import logger

from .base import AppInstalada, Plataforma


def normalizar_simple(texto: str) -> str:
    return "".join(c for c in texto.lower() if c.isalnum())

SIN_VENTANA = 0x08000000  # CREATE_NO_WINDOW

# Teclas virtuales de Windows
VK = {
    "volumen_arriba": 0xAF,
    "volumen_abajo": 0xAE,
    "silencio": 0xAD,
    "play_pausa": 0xB3,
    "siguiente": 0xB0,
    "anterior": 0xB1,
    "detener": 0xB2,
}


def _powershell(script: str, entorno: dict | None = None, timeout: float = 20) -> str:
    env = dict(os.environ)
    if entorno:
        env.update(entorno)
    comando = [
        "powershell",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-Command",
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + script,
    ]
    salida = subprocess.run(
        comando,
        capture_output=True,
        timeout=timeout,
        env=env,
        creationflags=SIN_VENTANA,
    )
    return salida.stdout.decode("utf-8", errors="replace").strip()


def _tecla(vk: int, veces: int = 1) -> None:
    user32 = ctypes.windll.user32
    for _ in range(veces):
        user32.keybd_event(vk, 0, 0, 0)
        user32.keybd_event(vk, 0, 2, 0)  # KEYEVENTF_KEYUP


class PlataformaWindows(Plataforma):
    def __init__(self):
        self._cache_apps = Path(os.environ.get("LOCALAPPDATA", ".")) / "jarvis" / "apps.json"

    # ----------------------------------------------------------------- apps
    def listar_apps(self) -> list[AppInstalada]:
        """Todas las apps del menú Inicio (de escritorio y de la Tienda)."""
        try:
            texto = _powershell("Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress")
            datos = json.loads(texto) if texto else []
            if isinstance(datos, dict):
                datos = [datos]
            apps = [AppInstalada(d["Name"], d["AppID"]) for d in datos if d.get("Name")]
            apps += self._apps_registradas({normalizar_simple(a.nombre) for a in apps})
            self._cache_apps.parent.mkdir(parents=True, exist_ok=True)
            self._cache_apps.write_text(json.dumps([a.__dict__ for a in apps]), encoding="utf-8")
            return apps
        except Exception as e:  # noqa: BLE001
            logger.warning(f"No pude leer las apps del menú Inicio: {e}")
            if self._cache_apps.exists():
                return [AppInstalada(**d) for d in json.loads(self._cache_apps.read_text("utf-8"))]
            return []

    @staticmethod
    def _apps_registradas(ya: set[str]) -> list[AppInstalada]:
        """Programas que no están en el menú Inicio pero Windows sabe abrir (App Paths del registro)."""
        import winreg

        hallado: dict[str, AppInstalada] = {}
        for raiz in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                k = winreg.OpenKey(raiz, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths")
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
                    try:
                        with winreg.OpenKey(k, sub) as s:
                            ruta = str(winreg.QueryValueEx(s, "")[0]).strip('"')
                    except OSError:
                        continue
                    nombre = sub.rsplit(".", 1)[0]
                    if ruta.lower().endswith(".exe") and Path(ruta).exists() and normalizar_simple(nombre) not in ya:
                        hallado.setdefault(nombre.lower(), AppInstalada(nombre, ruta))
        return list(hallado.values())

    def abrir(self, objetivo: str) -> bool:
        try:
            os.startfile(objetivo)  # type: ignore[attr-defined]
            return True
        except OSError as e:
            logger.info(f"No se pudo abrir {objetivo!r}: {e}")
            return False

    _FOLDERID = {  # Known Folders de Windows: siguen la carpeta aunque OneDrive la haya movido
        "descargas": "{374DE290-123F-4565-9164-39C4925E467B}",
        "documentos": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
        "escritorio": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}",
        "imagenes": "{33E28130-4E1E-4676-835A-98395C3BC3BB}",
        "musica": "{4BD8D571-6D19-48D3-BE97-422220080E43}",
        "videos": "{18989B1D-99B5-455B-841C-AB7C74E4DDFC}",
    }

    def carpeta_conocida(self, nombre: str):
        guid = self._FOLDERID.get(nombre)
        if guid:
            try:
                import ctypes
                import uuid
                from ctypes import wintypes

                class GUID(ctypes.Structure):
                    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                                ("Data4", wintypes.BYTE * 8)]

                u = uuid.UUID(guid)
                g = GUID(u.time_low, u.time_mid, u.time_hi_version, (wintypes.BYTE * 8).from_buffer_copy(u.bytes[8:]))
                ruta = ctypes.c_wchar_p()
                if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(ruta)) == 0:
                    valor = ruta.value
                    ctypes.windll.ole32.CoTaskMemFree(ruta)
                    if valor and Path(valor).is_dir():
                        return Path(valor)
            except Exception as e:  # noqa: BLE001
                logger.debug(f"Carpeta conocida {nombre}: {e}")
        return super().carpeta_conocida(nombre)

    def mostrar_en_explorador(self, ruta: str) -> bool:
        try:
            subprocess.Popen(["explorer.exe", "/select,", str(ruta)], creationflags=SIN_VENTANA)
            return True
        except OSError:
            return False

    def abrir_app_instalada(self, app: AppInstalada) -> bool:
        if Path(app.id).exists():
            return self.abrir(app.id)
        try:
            subprocess.Popen(
                ["explorer.exe", f"shell:AppsFolder\\{app.id}"], creationflags=SIN_VENTANA
            )
            return True
        except OSError as e:
            logger.info(f"No se pudo abrir {app.nombre}: {e}")
            return False

    def cerrar(self, nombre: str) -> int:
        # El nombre viaja por una variable de entorno, nunca pegado en el comando.
        script = (
            "$n=[regex]::Escape($env:JARVIS_NOMBRE);"
            "$p=Get-Process | Where-Object { $_.MainWindowHandle -ne 0 -and "
            "($_.MainWindowTitle -match $n -or $_.ProcessName -match $n) };"
            "$c=0; foreach($x in $p){ if($x.CloseMainWindow()){ $c++ } }; $c"
        )
        try:
            return int(_powershell(script, {"JARVIS_NOMBRE": nombre}) or 0)
        except (ValueError, subprocess.SubprocessError) as e:
            logger.info(f"No se pudo cerrar {nombre!r}: {e}")
            return 0

    def abrir_url(self, url: str) -> bool:
        if not url.startswith(("http://", "https://")):
            return False
        return self.abrir(url)

    # --------------------------------------------------------------- volumen
    def _endpoint(self):
        try:
            import comtypes
            from pycaw.pycaw import AudioUtilities

            comtypes.CoInitialize()
            parlantes = AudioUtilities.GetSpeakers()
            endpoint = getattr(parlantes, "EndpointVolume", None)
            if endpoint is None:  # versiones antiguas de pycaw
                from ctypes import POINTER, cast

                from comtypes import CLSCTX_ALL
                from pycaw.pycaw import IAudioEndpointVolume

                interfaz = parlantes.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                endpoint = cast(interfaz, POINTER(IAudioEndpointVolume))
            return endpoint
        except Exception as e:  # noqa: BLE001
            logger.debug(f"pycaw no disponible: {e}")
            return None

    def volumen(self) -> int | None:
        ep = self._endpoint()
        if ep is None:
            return None
        try:
            return round(ep.GetMasterVolumeLevelScalar() * 100)
        except Exception:  # noqa: BLE001
            return None

    def poner_volumen(self, nivel: int) -> bool:
        nivel = max(0, min(100, int(nivel)))
        ep = self._endpoint()
        if ep is not None:
            try:
                ep.SetMute(0, None)
                ep.SetMasterVolumeLevelScalar(nivel / 100, None)
                return True
            except Exception as e:  # noqa: BLE001
                logger.debug(f"pycaw falló: {e}")
        # Respaldo: bajar todo y subir con teclas (cada tecla = 2%).
        _tecla(VK["volumen_abajo"], 50)
        _tecla(VK["volumen_arriba"], nivel // 2)
        return True

    def cambiar_volumen(self, delta: int) -> bool:
        actual = self.volumen()
        if actual is not None:
            return self.poner_volumen(actual + delta)
        _tecla(VK["volumen_arriba" if delta > 0 else "volumen_abajo"], max(1, abs(delta) // 2))
        return True

    def silenciar(self, silencio: bool) -> bool:
        ep = self._endpoint()
        if ep is not None:
            try:
                ep.SetMute(1 if silencio else 0, None)
                return True
            except Exception:  # noqa: BLE001
                pass
        _tecla(VK["silencio"])
        return True

    def tecla_multimedia(self, accion: str) -> bool:
        if accion not in VK:
            return False
        _tecla(VK[accion])
        return True

    # --------------------------------------------------------------- sistema
    def bloquear(self) -> bool:
        return bool(ctypes.windll.user32.LockWorkStation())

    def apagar(self, reiniciar: bool = False, segundos: int = 30) -> bool:
        modo = "/r" if reiniciar else "/s"
        r = subprocess.run(["shutdown", modo, "/t", str(segundos)], creationflags=SIN_VENTANA)
        return r.returncode == 0

    def cancelar_apagado(self) -> bool:
        r = subprocess.run(["shutdown", "/a"], creationflags=SIN_VENTANA)
        return r.returncode == 0

    # ----------------------------------------------------------------- manos
    def _manos(self):
        if not hasattr(self, "_manos_obj"):
            try:
                from .manos_windows import ManosWindows

                self._manos_obj = ManosWindows()
            except Exception as e:  # noqa: BLE001
                logger.warning(f"Las manos de Jarvis no están disponibles: {e}")
                self._manos_obj = None
        return self._manos_obj

    def manos_disponibles(self) -> bool:
        return self._manos() is not None

    def ventanas(self) -> list[str]:
        m = self._manos()
        return m.ventanas() if m else []

    def enfocar_ventana(self, nombre: str) -> str | None:
        m = self._manos()
        return m.enfocar(nombre) if m else None

    def ver_pantalla(self):
        m = self._manos()
        return m.ver() if m else ("", [])

    def clic(self, objetivo: str) -> str | None:
        m = self._manos()
        return m.clic(objetivo) if m else None

    def escribir(self, texto: str, enter: bool = False) -> bool:
        m = self._manos()
        return m.escribir(texto, enter) if m else False

    def teclas(self, combo: str) -> bool:
        m = self._manos()
        return m.teclas(combo) if m else False

    def desplazar(self, direccion: str, veces: int = 3) -> bool:
        m = self._manos()
        return m.desplazar(direccion, veces) if m else False

    def copiar(self, texto: str) -> bool:
        m = self._manos()
        return m.copiar(texto) if m else False

    # ------------------------------------------------------------ navegador
    def navegadores(self):
        from .base import Navegador
        from . import navegadores_windows as nw

        try:
            lista = nw.instalados()
            defecto = (nw.predeterminado() or "").lower()
        except OSError:
            return []
        return [Navegador(n.nombre, n.exe, n.exe.lower() == defecto) for n in lista]

    def abrir_url_en(self, url, navegador):
        if navegador is None:
            return self.abrir_url(url)
        try:
            subprocess.Popen([navegador.exe, url], creationflags=SIN_VENTANA)
            return True
        except OSError as e:
            logger.info(f"No pude abrir {navegador.nombre}: {e}")
            return self.abrir_url(url)

    def url_activa(self):
        m = self._manos()
        return m.copiar_con("ctrl+l", "ctrl+c", salir="esc") if m else None

    def copiar_pagina(self):
        m = self._manos()
        return (m.copiar_con("esc", "ctrl+a", "ctrl+c") or "") if m else ""

    # ------------------------------------------------------ alarmas
    def _wav_alarma(self) -> str:
        from ..avisador import sonido_alarma

        ruta = self._cache_apps.parent / "alarma.wav"
        if not ruta.exists():
            ruta.parent.mkdir(parents=True, exist_ok=True)
            ruta.write_bytes(sonido_alarma())
        return str(ruta)

    def sonar_alarma(self, sonar):
        import winsound

        if not sonar:
            winsound.PlaySound(None, 0)
            return True
        winsound.PlaySound(self._wav_alarma(), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP)
        return True

    def sonido_aviso(self):
        import winsound

        winsound.PlaySound(self._wav_alarma(), winsound.SND_FILENAME | winsound.SND_ASYNC)

    def programar_despertar(self, clave, cuando, repetir=""):
        """Tarea programada de Windows con "Activar el equipo para ejecutar esta tarea": despierta la
        laptop suspendida un minuto antes. Solo hace eso (corre 'cmd /c exit')."""
        import re as _re
        from datetime import timedelta

        if not _re.fullmatch(r"[\w-]+", clave):
            return False
        antes = cuando - timedelta(minutes=1)
        hora = antes.strftime("%Y-%m-%dT%H:%M:%S")
        if repetir == "diario":
            disparo = f"New-ScheduledTaskTrigger -Daily -At '{hora}'"
        elif repetir in ("laborables", "fines"):
            dias = "Monday,Tuesday,Wednesday,Thursday,Friday" if repetir == "laborables" else "Saturday,Sunday"
            disparo = f"New-ScheduledTaskTrigger -Weekly -DaysOfWeek {dias} -At '{hora}'"
        else:
            disparo = f"New-ScheduledTaskTrigger -Once -At '{hora}'"
        comando = (
            "$ErrorActionPreference='Stop'; try { "
            "$a = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument '/c exit'; "
            f"$t = {disparo}; "
            "$s = New-ScheduledTaskSettingsSet -WakeToRun -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
            "-StartWhenAvailable; "
            f"Register-ScheduledTask -TaskPath '\\Jarvis\\' -TaskName '{clave}' -Action $a -Trigger $t -Settings $s "
            "-Force | Out-Null; 'ok' } catch { 'fallo: ' + $_.Exception.Message }"
        )
        try:
            texto = _powershell(comando)
        except Exception as e:  # noqa: BLE001
            logger.info(f"No pude programar que la laptop despierte: {e}")
            return False
        if (texto or "").strip() != "ok":
            logger.info(f"No pude programar que la laptop despierte: {texto}")
            return False
        return True

    def quitar_despertar(self, clave):
        import re as _re

        if not _re.fullmatch(r"[\w-]+", clave):
            return False
        try:
            _powershell(f"Unregister-ScheduledTask -TaskPath '\\Jarvis\\' -TaskName '{clave}' -Confirm:$false "
                        "-ErrorAction SilentlyContinue")
        except Exception:  # noqa: BLE001
            return False
        return True

    def apagar_pantalla(self):
        import ctypes

        # SC_MONITORPOWER: apaga la pantalla; vuelve con el mouse o el teclado. No cierra nada.
        ctypes.windll.user32.PostMessageW(0xFFFF, 0x0112, 0xF170, 2)
        return True

    # ------------------------------------------------------ ojos y ajustes
    def captura(self):
        from . import vista_windows as v

        try:
            return v.captura()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"No pude capturar la pantalla: {e}")
            return None

    def leer_texto(self, imagen):
        from . import vista_windows as v

        try:
            return v.leer_texto(imagen)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"El OCR de Windows falló: {e}")
            return None

    def clic_en(self, x, y, boton="izquierdo", doble=False):
        from . import vista_windows as v

        return v.clic_en(x, y, boton, doble)

    def titulo_activo(self):
        from . import vista_windows as v

        return v.titulo_activo()

    def ventana_accion(self, accion, nombre=""):
        from rapidfuzz import fuzz, process

        from . import vista_windows as v

        if accion == "escritorio":
            return "escritorio" if v.mostrar_escritorio() else None
        hwnd = None
        if nombre:
            candidatas = [h for h in v.ventanas_visibles() if not v.es_propia(h)]
            mejor = process.extractOne(nombre, [v._titulo(h) for h in candidatas], scorer=fuzz.partial_ratio,
                                       score_cutoff=70)
            if not mejor:
                return None
            hwnd = candidatas[mejor[2]]
        return v.accion_ventana(accion, hwnd)

    def brillo(self):
        from . import vista_windows as v

        return v.brillo()

    def poner_brillo(self, nivel):
        from . import vista_windows as v

        return v.poner_brillo(nivel)

    def modo_oscuro(self, activar):
        from . import vista_windows as v

        try:
            return v.modo_oscuro(activar)
        except OSError:
            return False

    def leer_portapapeles(self):
        from . import vista_windows as v

        return v.leer_portapapeles()

    def a_la_papelera(self, ruta):
        from . import vista_windows as v

        return v.a_la_papelera(ruta)

    def powershell(self, comando: str) -> tuple[bool, str]:
        from .manos_windows import powershell

        return powershell(comando)

    def abrir_terminal(self, carpeta: str, comando: list[str]) -> bool:
        import base64
        import shutil

        # El comando viaja codificado: ningún carácter del texto puede romperlo.
        script = "& " + " ".join("'" + a.replace("'", "''") + "'" for a in comando)
        codificado = base64.b64encode(script.encode("utf-16-le")).decode()
        ps = ["powershell", "-NoExit", "-NoProfile", "-EncodedCommand", codificado]
        try:
            if shutil.which("wt.exe"):
                subprocess.Popen(["wt.exe", "-d", carpeta, *ps])
            else:
                subprocess.Popen(ps, cwd=carpeta, creationflags=0x00000010)  # CREATE_NEW_CONSOLE
            return True
        except OSError as e:
            logger.info(f"No pude abrir la terminal: {e}")
            return False

    def abrir_con(self, programa: str, ruta: str) -> bool:
        import shutil

        ejecutable = shutil.which(programa)
        if not ejecutable:
            return False
        try:
            subprocess.Popen(["cmd", "/c", ejecutable, ruta], creationflags=SIN_VENTANA)
            return True
        except OSError:
            return False
