"""Jarvis como programa: motor de voz + servidor local + ventana + icono junto al reloj.

  hilo "motor":   bucle asyncio con el servidor de la ventana y la tubería de voz
  hilo principal: la ventana (pywebview, con el Edge que ya trae Windows)
  hilo "icono":   el icono junto al reloj (pystray)

Si la ventana integrada no puede abrirse, se abre Edge en modo aplicación, y si
tampoco, el navegador. Cerrar la ventana no apaga a Jarvis: queda junto al reloj.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

from loguru import logger

from ..config import RAIZ, Config, cargar
from . import actualizar, autoarranque
from .bus import Bus
from .consola_app import ConsolaApp
from .servidor import CLAVE, Acciones, crear_app, iniciar

CARPETA_DATOS = RAIZ / "registros"
ARCHIVO_SESION = CARPETA_DATOS / "app.json"
ICONO_ICO = RAIZ / "modelos" / "jarvis.ico"


class Motor:
    """Corre el servidor de la ventana y la tubería de voz en su propio hilo."""

    def __init__(self, bus: Bus, ruta_config: str | None = None, correr=None):
        self.bus = bus
        self.ruta_config = ruta_config
        self.config: Config = cargar(ruta_config)
        self.url: str | None = None
        self.token: str | None = None
        self.listo = threading.Event()
        self.al_salir = None  # lo pone el programa para cerrar la ventana
        self._correr = correr  # para pruebas: reemplaza la tubería de voz
        self._bucle: asyncio.AbstractEventLoop | None = None
        self._reiniciar = None
        self._tarea_voz: asyncio.Task | None = None
        self._saliendo = False
        self.controles = None
        self.hilo = threading.Thread(target=self._hilo, name="motor", daemon=True)

    # ------------------------------------------------------------ hilo
    def arrancar(self) -> None:
        self.hilo.start()
        if not self.listo.wait(30):
            raise RuntimeError("El motor de Jarvis no arrancó")

    def _hilo(self) -> None:
        bucle = asyncio.new_event_loop()
        asyncio.set_event_loop(bucle)
        self._bucle = bucle
        try:
            bucle.run_until_complete(self._principal())
        except Exception:  # noqa: BLE001
            logger.exception("El motor se detuvo")
        finally:
            bucle.close()

    async def _principal(self) -> None:
        from ..asistente import Controles

        self.controles = Controles()
        self._reiniciar = asyncio.Event()
        self.casa = None
        if self.config.casa:
            try:
                from ..casa.hogar import abrir as abrir_casa

                self.casa = abrir_casa()
                self.casa.oyentes.append(lambda: self.bus.publicar("casa"))
            except Exception as e:  # noqa: BLE001
                logger.warning(f"Sin casa: {e}")
        self.memoria = None
        if self.config.memoria:
            try:
                from ..memoria import abrir

                self.memoria = abrir()
                self.memoria.al_cambiar(
                    lambda accion, r: self.bus.publicar("memoria", accion=accion, texto=r.texto if r else None)
                )
            except Exception as e:  # noqa: BLE001
                logger.warning(f"Sin memoria: {e}")
        acciones = Acciones(
            orden=lambda o, v: self.controles.enviar(o, v),
            reiniciar=self.reiniciar,
            actualizar=self.actualizar,
            buscar_actualizacion=lambda: actualizar.buscar(RAIZ),
            autoarranque=self.autoarranque if sys.platform == "win32" else None,
            abrir_registros=self.abrir_registros,
            mostrar=lambda: self.mostrar() if self.mostrar else None,
            memoria=lambda: self.memoria,
            casa=lambda: self.casa,
        )
        app = crear_app(self.bus, lambda: self.config, acciones)
        runner, self.url = await iniciar(app)
        self.token = app[CLAVE]
        _guardar_sesion(self.url, self.token)
        self.listo.set()
        try:
            while not self._saliendo:
                self._reiniciar.clear()
                await self._una_vuelta()
                if self._saliendo:
                    break
                if not self._reiniciar.is_set():
                    await self._reiniciar.wait()  # se cayó: espera a que pidas reiniciar
        finally:
            await runner.cleanup()

    async def _una_vuelta(self) -> None:
        from ..asistente import correr_voz

        consola = ConsolaApp(self.bus, self.config.nombre)
        self.config = cargar(self.ruta_config)
        self.bus.publicar("motor", estado="arrancando")
        correr = self._correr or correr_voz
        self._tarea_voz = asyncio.create_task(correr(self.config, consola, self.controles))
        espera_reinicio = asyncio.create_task(self._reiniciar.wait())
        hechas, _ = await asyncio.wait({self._tarea_voz, espera_reinicio}, return_when=asyncio.FIRST_COMPLETED)
        if espera_reinicio in hechas:
            self.controles.enviar("detener")
            try:
                await asyncio.wait_for(self._tarea_voz, 6)
            except (TimeoutError, asyncio.CancelledError, Exception):  # noqa: BLE001
                self._tarea_voz.cancel()
                await asyncio.gather(self._tarea_voz, return_exceptions=True)
            return
        espera_reinicio.cancel()
        error = self._tarea_voz.exception() if not self._tarea_voz.cancelled() else None
        if error is not None:
            logger.opt(exception=error).error("La tubería de voz se detuvo")
            consola.error(f"Jarvis se detuvo: {error}. Revisa los ajustes y pulsa Guardar y reiniciar.")
            self.bus.publicar("motor", estado="caido", error=str(error))

    # ------------------------------------------------------------ acciones
    mostrar = None  # la ventana lo reemplaza

    def reiniciar(self) -> None:
        if self._bucle and self._reiniciar:
            self._bucle.call_soon_threadsafe(self._reiniciar.set)

    def salir(self) -> None:
        self._saliendo = True
        self.reiniciar()

    def ordenar(self, orden: str, valor=None) -> None:
        if self._bucle and self.controles:
            self._bucle.call_soon_threadsafe(self.controles.enviar, orden, valor)

    def actualizar(self) -> None:
        avisar = lambda texto: self.bus.publicar("actualizacion", texto=texto)  # noqa: E731
        if actualizar.bajar(RAIZ, avisar=avisar):
            avisar("Reiniciando para terminar la actualización…")
            actualizar.lanzar_instalador(os.getpid())
            self.salir()
            if self.al_salir:
                self.al_salir()
        else:
            self.bus.publicar("actualizacion", texto="No se pudo actualizar.", ok=False)

    def autoarranque(self, activo: bool | None) -> bool:
        if activo is True:
            autoarranque.activar(_icono_ico())
        elif activo is False:
            autoarranque.desactivar()
        return autoarranque.activado()

    def abrir_registros(self) -> None:
        CARPETA_DATOS.mkdir(exist_ok=True)
        if sys.platform == "win32":
            os.startfile(CARPETA_DATOS)  # noqa: S606


def _icono_ico() -> Path | None:
    try:
        if not ICONO_ICO.exists():
            from .icono import guardar_ico

            guardar_ico(ICONO_ICO)
        return ICONO_ICO
    except Exception:  # noqa: BLE001
        return None


def _guardar_sesion(url: str, token: str) -> None:
    CARPETA_DATOS.mkdir(exist_ok=True)
    ARCHIVO_SESION.write_text(json.dumps({"url": url, "token": token, "pid": os.getpid()}), encoding="utf-8")


# ---------------------------------------------------------------- una sola copia
def ya_abierto() -> bool:
    """Si Jarvis ya está abierto, le pide que muestre su ventana y devuelve True."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\JarvisAsistenteDeVoz")
        if ctypes.windll.kernel32.GetLastError() != 183:  # ERROR_ALREADY_EXISTS
            return False
    elif not ARCHIVO_SESION.exists():
        return False
    try:
        import httpx

        sesion = json.loads(ARCHIVO_SESION.read_text(encoding="utf-8"))
        base = sesion["url"].split("/?")[0]
        httpx.post(f"{base}/api/mostrar", headers={"X-Jarvis": sesion["token"]}, timeout=3).raise_for_status()
        return True
    except Exception:  # noqa: BLE001
        return sys.platform == "win32"  # en Windows el candado dice que hay otro: no abrir dos


# ---------------------------------------------------------------- icono junto al reloj
class Bandeja:
    def __init__(self, motor: Motor, mostrar, salir):
        self.motor = motor
        self._mostrar = mostrar
        self._salir = salir
        self.icono = None
        self._estado = "escuchando"
        self._mudo = False
        self.avisado = False

    def arrancar(self) -> bool:
        try:
            import pystray

            from .icono import COLORES, dibujar
        except Exception as e:  # noqa: BLE001
            logger.warning(f"Sin icono junto al reloj: {e}")
            return False
        self._dibujar = lambda: dibujar(COLORES["mudo" if self._mudo else self._estado])
        menu = pystray.Menu(
            pystray.MenuItem("Abrir Jarvis", lambda: self._mostrar(), default=True),
            pystray.MenuItem("Hablar ahora", lambda: self.motor.ordenar("despertar")),
            pystray.MenuItem("Micrófono apagado", self._alternar_mic, checked=lambda _: self._mudo),
            pystray.MenuItem(
                "Arrancar con Windows", self._alternar_inicio, checked=lambda _: autoarranque.activado(),
                visible=sys.platform == "win32",
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Salir", lambda: self._salir()),
        )
        self.icono = pystray.Icon("jarvis", self._dibujar(), "Jarvis", menu)
        self.motor.bus.al_publicar(self._evento)
        threading.Thread(target=self.icono.run, name="icono", daemon=True).start()
        return True

    def _evento(self, e: dict) -> None:
        if e["tipo"] == "estado":
            self._estado = e["estado"]
        elif e["tipo"] == "microfono":
            self._mudo = bool(e["silenciado"])
        else:
            return
        if self.icono is not None:
            try:
                self.icono.icon = self._dibujar()
                self.icono.title = f"Jarvis · {'micrófono apagado' if self._mudo else self._estado}"
            except Exception:  # noqa: BLE001
                pass

    def _alternar_mic(self, *_):
        self.motor.ordenar("silenciar", not self._mudo)

    def _alternar_inicio(self, *_):
        try:
            self.motor.autoarranque(not autoarranque.activado())
        except Exception as e:  # noqa: BLE001
            logger.warning(f"Arranque con Windows: {e}")

    def avisar(self, texto: str) -> None:
        if self.icono is not None:
            try:
                self.icono.notify(texto, "Jarvis")
            except Exception:  # noqa: BLE001
                pass

    def parar(self) -> None:
        if self.icono is not None:
            try:
                self.icono.stop()
            except Exception:  # noqa: BLE001
                pass


# ---------------------------------------------------------------- ventana
def vidrio_windows(hwnd: int, oscuro: bool = True) -> bool:
    """Esquinas redondeadas, modo oscuro del marco y fondo acrílico (vidrio esmerilado) de Windows 11.
    Si el sistema no lo soporta, no pasa nada: la ventana queda opaca."""
    if sys.platform != "win32" or not hwnd:
        return False
    import ctypes
    from ctypes import wintypes

    dwm = ctypes.windll.dwmapi

    def atributo(clave: int, valor: int) -> bool:
        v = ctypes.c_int(valor)
        return dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), clave, ctypes.byref(v), ctypes.sizeof(v)) == 0

    atributo(20, 1 if oscuro else 0)  # DWMWA_USE_IMMERSIVE_DARK_MODE
    atributo(33, 2)  # DWMWA_WINDOW_CORNER_PREFERENCE: redondeadas

    class MARGENES(ctypes.Structure):
        _fields_ = [("izq", ctypes.c_int), ("der", ctypes.c_int), ("arr", ctypes.c_int), ("aba", ctypes.c_int)]

    dwm.DwmExtendFrameIntoClientArea(wintypes.HWND(hwnd), ctypes.byref(MARGENES(-1, -1, -1, -1)))
    return atributo(38, 3)  # DWMWA_SYSTEMBACKDROP_TYPE: acrílico


def esquinas_redondas(hwnd: int, radio: int | None) -> None:
    """Recorta la ventana con esquinas redondas (modo mini). radio None quita el recorte."""
    if sys.platform != "win32" or not hwnd:
        return
    import ctypes
    from ctypes import wintypes

    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
    if radio is None:
        user32.SetWindowRgn(wintypes.HWND(hwnd), None, True)
        return
    r = wintypes.RECT()
    user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
    escala = user32.GetDpiForWindow(wintypes.HWND(hwnd)) / 96 if hasattr(user32, "GetDpiForWindow") else 1
    d = int(radio * 2 * (escala or 1))
    region = gdi32.CreateRoundRectRgn(0, 0, r.right - r.left + 1, r.bottom - r.top + 1, d, d)
    user32.SetWindowRgn(wintypes.HWND(hwnd), region, True)  # Windows se queda con la región


def traer_a_la_vista(hwnd: int) -> bool:
    """Si la ventana quedó fuera de toda pantalla, la pone en el centro. Devuelve True si la movió."""
    if sys.platform != "win32" or not hwnd:
        return False
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    h = wintypes.HWND(hwnd)
    r = wintypes.RECT()
    user32.GetWindowRect(h, ctypes.byref(r))
    centro = wintypes.POINT((r.left + r.right) // 2, (r.top + r.bottom) // 2)
    if user32.MonitorFromPoint(centro, 0):  # el centro está en alguna pantalla
        return False
    x, y, ancho, alto = area_trabajo()
    w, a = min(r.right - r.left, ancho), min(r.bottom - r.top, alto)
    user32.SetWindowPos(h, None, x + (ancho - w) // 2, y + (alto - a) // 2, w, a, 0x0004 | 0x0040)
    return True


def area_trabajo(hwnd: int = 0) -> tuple[int, int, int, int]:
    """(x, y, ancho, alto) del escritorio sin la barra de tareas, en la pantalla donde está la ventana."""
    if sys.platform != "win32":
        return 0, 0, 1920, 1080
    import ctypes
    from ctypes import wintypes

    if hwnd:
        class INFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                        ("dwFlags", wintypes.DWORD)]

        info = INFO()
        info.cbSize = ctypes.sizeof(INFO)
        monitor = ctypes.windll.user32.MonitorFromWindow(wintypes.HWND(hwnd), 2)  # la más cercana
        if monitor and ctypes.windll.user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            w = info.rcWork
            return w.left, w.top, w.right - w.left, w.bottom - w.top
    r = wintypes.RECT()
    ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)
    return r.left, r.top, r.right - r.left, r.bottom - r.top


class Puente:
    """Lo que la ventana sin marco puede pedir: minimizar, maximizar, ocultar y el modo mini.

    La página llama a estas funciones desde otro hilo; los cambios a la ventana se mandan al hilo
    de la ventana (WinForms se traba si se le cambia el "siempre encima" desde afuera)."""

    MINI = (250, 290)

    def __init__(self):
        self._ventana = None  # con guion: pywebview no recorre lo privado del puente
        self._normal: tuple[int, int, int, int] | None = None
        self._max = False

    def _en_ventana(self, accion) -> None:
        w = self._ventana
        nativa = getattr(w, "native", None) if w else None
        if nativa is not None and hasattr(nativa, "BeginInvoke"):
            try:
                from System import Action  # noqa: PLC0415 (pythonnet, ya cargado por pywebview)

                def segura():
                    try:
                        accion()
                    except Exception as e:  # noqa: BLE001
                        logger.debug(f"Ventana: {e}")

                nativa.BeginInvoke(Action(segura))
                return
            except Exception as e:  # noqa: BLE001
                logger.debug(f"Sin hilo de ventana: {e}")
        accion()

    def _mini_windows(self, hwnd: int, activar: bool) -> None:
        """Todo en píxeles reales de la pantalla (con la escala de Windows al 125 % o 150 % las
        funciones de pywebview mezclaban medidas y el mini quedaba fuera de la pantalla)."""
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        h = wintypes.HWND(hwnd)
        SUPERIOR, NORMAL = wintypes.HWND(-1), wintypes.HWND(-2)
        MOSTRAR = 0x0040
        if user32.IsIconic(h):
            user32.ShowWindow(h, 9)  # SW_RESTORE
        if activar:
            if self._normal is None:
                r = wintypes.RECT()
                user32.GetWindowRect(h, ctypes.byref(r))
                self._normal = (r.left, r.top, r.right - r.left, r.bottom - r.top)
            escala = (user32.GetDpiForWindow(h) / 96) if hasattr(user32, "GetDpiForWindow") else 1
            escala = escala or 1
            x, y, ancho, alto = area_trabajo(hwnd)
            mw, mh = int(self.MINI[0] * escala), int(self.MINI[1] * escala)
            margen = int(24 * escala)
            user32.SetWindowPos(h, SUPERIOR, x + ancho - mw - margen, y + alto - mh - margen, mw, mh, MOSTRAR)
            self._poner_encima(True)
            esquinas_redondas(hwnd, 26)
        else:
            esquinas_redondas(hwnd, None)
            self._poner_encima(False)
            if self._normal:
                nx, ny, nw, nh = self._normal
                user32.SetWindowPos(h, NORMAL, nx, ny, nw, nh, MOSTRAR)
            self._normal = None
        traer_a_la_vista(hwnd)
        user32.SetForegroundWindow(h)

    def _poner_encima(self, encima: bool) -> None:
        try:
            self._ventana.native.TopMost = encima  # ya estamos en el hilo de la ventana
        except Exception:  # noqa: BLE001
            pass

    def _hwnd(self) -> int:
        try:
            return int(self._ventana.native.Handle.ToInt64())
        except Exception:  # noqa: BLE001
            return 0

    def minimizar(self) -> None:
        if self._ventana:
            self._ventana.minimize()

    def maximizar(self) -> bool:
        if not self._ventana:
            return False
        if self._max:
            self._ventana.restore()
        else:
            self._ventana.maximize()
        self._max = not self._max
        return self._max

    def cerrar(self) -> None:
        if self._ventana:
            self._ventana.hide()  # sigue en la bandeja, junto al reloj

    def mini(self, activar: bool = True) -> bool:
        w = self._ventana
        if not w:
            return False
        if activar and self._max:
            w.restore()
            self._max = False

        def cambiar():
            hwnd = self._hwnd()
            if sys.platform == "win32" and hwnd:
                self._mini_windows(hwnd, activar)
                return
            if activar:  # otros sistemas (pruebas): con las funciones de pywebview
                if self._normal is None:
                    self._normal = (w.x, w.y, w.width, w.height)
                x, y, ancho, alto = area_trabajo()
                w.resize(*self.MINI)
                w.move(x + ancho - self.MINI[0] - 24, y + alto - self.MINI[1] - 24)
                w.on_top = True
            else:
                w.on_top = False
                if self._normal:
                    nx, ny, nw, nh = self._normal
                    w.resize(nw, nh)
                    w.move(nx, ny)
                self._normal = None

        self._en_ventana(cambiar)
        return activar


def _edge() -> str | None:
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            ruta = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if ruta.exists():
                return str(ruta)
    return shutil.which("msedge")


def abrir_en_edge(url: str) -> bool:
    edge = _edge()
    if not edge:
        return False
    perfil = CARPETA_DATOS / "edge"
    subprocess.Popen([edge, f"--app={url}", "--window-size=1120,740", f"--user-data-dir={perfil}",
                      "--no-first-run", "--no-default-browser-check"])
    return True


def correr_programa(ruta_config: str | None = None, oculto: bool = False, correr=None, prueba=None,
                    tam: tuple[int, int] = (1120, 740)) -> int:
    """``correr`` y ``prueba`` son para las pruebas automáticas: reemplazan la tubería de voz
    y reciben (ventana, motor, salir) cuando la ventana ya cargó."""
    if prueba is None and ya_abierto():
        logger.info("Jarvis ya estaba abierto: muestro su ventana")
        return 0
    bus = Bus()
    motor = Motor(bus, ruta_config, correr=correr)
    motor.arrancar()
    logger.info(f"Ventana de Jarvis en {motor.url.split('?')[0]}")

    ventana = {"w": None, "saliendo": False}
    cerrado = threading.Event()

    def mostrar():
        w = ventana["w"]
        if w is not None:
            w.show()
            w.restore()
            puente._en_ventana(lambda: traer_a_la_vista(puente._hwnd()))
        elif not abrir_en_edge(motor.url):
            webbrowser.open(motor.url)

    def salir():
        ventana["saliendo"] = True
        motor.salir()
        bandeja.parar()
        if ventana["w"] is not None:
            try:
                ventana["w"].destroy()
            except Exception:  # noqa: BLE001
                pass
        cerrado.set()

    motor.mostrar = mostrar
    motor.al_salir = salir
    bandeja = Bandeja(motor, mostrar, salir)
    hay_bandeja = bandeja.arrancar()

    try:
        import webview
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Sin ventana integrada ({e}); uso Edge en modo aplicación")
        webview = None

    if webview is not None:
        try:
            v = motor.config.ventana
            puente = Puente()
            url = motor.url + ("&" if "?" in motor.url else "?") + "marco=" + ("propio" if v.sin_marco else "windows")
            w = webview.create_window(
                motor.config.nombre, url, width=tam[0], height=tam[1], min_size=Puente.MINI,
                background_color="#05070B", hidden=oculto, text_select=True, frameless=v.sin_marco,
                easy_drag=False, js_api=puente, transparent=v.sin_marco and v.vidrio,
            )
            puente._ventana = w
            ventana["w"] = w

            def al_mostrar():
                """Tamaño completo sin marco y vidrio esmerilado. Todo se manda al hilo de la ventana sin
                esperarlo (BeginInvoke): esperar desde aquí podía trabar el arranque."""
                if not v.sin_marco or sys.platform != "win32":
                    return
                try:
                    import ctypes

                    from System import Action  # noqa: PLC0415 (pythonnet, ya cargado por pywebview)
                    from System.Drawing import Color  # noqa: PLC0415

                    hecho = {"vidrio": None}

                    def en_la_ventana():
                        try:
                            hwnd = int(w.native.Handle.ToInt64())
                            user32 = ctypes.windll.user32
                            escala = (user32.GetDpiForWindow(hwnd) / 96) if hasattr(user32, "GetDpiForWindow") else 1
                            # sin marco, Windows deja la ventana del tamaño de lo que era el interior
                            user32.SetWindowPos(hwnd, None, 0, 0, int(tam[0] * (escala or 1)), int(tam[1] * (escala or 1)),
                                                0x0002 | 0x0004 | 0x0010)  # sin mover, sin cambiar orden, sin activar
                            if v.vidrio:
                                w.native.BackColor = Color.Black  # negro = donde Windows pinta el vidrio
                                hecho["vidrio"] = vidrio_windows(hwnd, oscuro=v.tema != "dia")
                            else:
                                hecho["vidrio"] = False
                        except Exception as e:  # noqa: BLE001
                            logger.info(f"Sin vidrio esmerilado: {e}")
                            hecho["vidrio"] = False

                    w.native.BeginInvoke(Action(en_la_ventana))
                    for _ in range(30):
                        if hecho["vidrio"] is not None:
                            break
                        time.sleep(0.1)
                    if hecho["vidrio"]:
                        w.evaluate_js("document.body.classList.add('vidrio')")
                except Exception as e:  # noqa: BLE001
                    logger.info(f"Sin vidrio esmerilado: {e}")

            w.events.shown += al_mostrar

            def al_cerrar():
                if ventana["saliendo"] or not hay_bandeja:
                    motor.salir()
                    bandeja.parar()
                    return True
                w.hide()
                if not bandeja.avisado:
                    bandeja.avisado = True
                    bandeja.avisar("Sigo aquí junto al reloj. Di “Jarvis” cuando me necesites.")
                return False

            w.events.closing += al_cerrar
            CARPETA_DATOS.mkdir(exist_ok=True)
            inicio = (lambda: prueba(w, motor, salir)) if prueba else None
            webview.start(inicio, private_mode=False, storage_path=str(CARPETA_DATOS / "ventana"))
            motor.salir()
            bandeja.parar()
            return 0
        except Exception as e:  # noqa: BLE001
            logger.warning(f"La ventana integrada no abrió ({e}); uso Edge en modo aplicación")
            ventana["w"] = None

    if not oculto:
        mostrar()
    if hay_bandeja:
        cerrado.wait()
    else:
        try:
            motor.hilo.join()
        except KeyboardInterrupt:
            pass
    return 0
