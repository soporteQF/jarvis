"""Plataforma de mentira: registra lo que se pidió. Sirve para pruebas y para
probar Jarvis en Linux o Mac sin tocar nada."""

from __future__ import annotations

from .base import AppInstalada, Elemento, Plataforma


class PlataformaSimulada(Plataforma):
    def __init__(self, apps: list[AppInstalada] | None = None, carpetas: dict | None = None):
        self.acciones: list[tuple] = []
        self.carpetas = carpetas or {}
        self.imagen = None  # captura de mentira (PIL)
        self.palabras = None  # texto que "lee" el OCR
        self.portapapeles = ""
        self._brillo = 70
        self.url = None  # pestaña abierta en el navegador de mentira
        self.texto_pagina = ""
        self._volumen = 50
        self._apps = apps if apps is not None else [
            AppInstalada("Spotify", "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"),
            AppInstalada("Visual Studio Code", r"C:\Users\ana\AppData\Local\Programs\Microsoft VS Code\Code.exe"),
            AppInstalada("Google Chrome", r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
            AppInstalada("WhatsApp", "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"),
            AppInstalada("TradingView", "TradingView.Desktop"),
            AppInstalada("Discord", "com.squirrel.Discord.Discord"),
            AppInstalada("Microsoft Excel", "Microsoft.Office.EXCEL.EXE.15"),
        ]

    def navegadores(self):
        from .base import Navegador

        return [Navegador("Chrome", r"C:\Program Files\Google\Chrome\Application\chrome.exe", True),
                Navegador("Edge", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
                Navegador("Firefox", r"C:\Program Files\Mozilla Firefox\firefox.exe"),
                Navegador("Opera GX", r"C:\Users\ana\AppData\Local\Programs\Opera GX\opera.exe")]

    def abrir_url_en(self, url, navegador):
        self.url = url
        if navegador is None:
            return self.abrir_url(url)
        self.acciones.append(("url", url, navegador.nombre))
        return True

    def url_activa(self):
        return self.url

    def copiar_pagina(self):
        return self.texto_pagina

    def sonar_alarma(self, sonar):
        self.acciones.append(("alarma", sonar))
        return True

    def sonido_aviso(self):
        self.acciones.append(("timbre",))

    def programar_despertar(self, clave, cuando, repetir=""):
        self.acciones.append(("despertar_pc", clave, cuando.strftime("%Y-%m-%d %H:%M"), repetir))
        return True

    def quitar_despertar(self, clave):
        self.acciones.append(("quitar_despertar_pc", clave))
        return True

    def apagar_pantalla(self):
        self.acciones.append(("pantalla_apagada",))
        return True

    def captura(self):
        return self.imagen

    def leer_texto(self, imagen):
        return self.palabras

    def clic_en(self, x, y, boton="izquierdo", doble=False):
        self.acciones.append(("clic_en", x, y, boton, doble))
        return True

    def titulo_activo(self):
        return "Sin título: Bloc de notas"

    def ventana_accion(self, accion, nombre=""):
        self.acciones.append(("ventana", accion, nombre))
        return nombre or "Sin título: Bloc de notas"

    def brillo(self):
        return self._brillo

    def poner_brillo(self, nivel):
        self._brillo = nivel
        self.acciones.append(("brillo", nivel))
        return True

    def modo_oscuro(self, activar):
        self.acciones.append(("oscuro", activar))
        return True

    def leer_portapapeles(self):
        return self.portapapeles

    def a_la_papelera(self, ruta):
        import shutil
        from pathlib import Path

        self.acciones.append(("papelera", str(ruta)))
        p = Path(ruta)
        shutil.rmtree(p) if p.is_dir() else p.unlink()
        return True

    def carpeta_conocida(self, nombre):
        return self.carpetas.get(nombre)

    def abrir_ruta(self, ruta):
        self.acciones.append(("abrir_ruta", str(ruta)))
        return True

    def mostrar_en_explorador(self, ruta):
        self.acciones.append(("mostrar", str(ruta)))
        return True

    def listar_apps(self):
        return list(self._apps)

    def abrir(self, objetivo):
        self.acciones.append(("abrir", objetivo))
        return True

    def abrir_app_instalada(self, app):
        self.acciones.append(("abrir_app", app.nombre))
        return True

    def cerrar(self, nombre):
        self.acciones.append(("cerrar", nombre))
        return 1

    def abrir_url(self, url):
        self.acciones.append(("url", url))
        return True

    def volumen(self):
        return self._volumen

    def poner_volumen(self, nivel):
        self._volumen = max(0, min(100, nivel))
        self.acciones.append(("volumen", self._volumen))
        return True

    def cambiar_volumen(self, delta):
        return self.poner_volumen(self._volumen + delta)

    def silenciar(self, silencio):
        self.acciones.append(("silencio", silencio))
        return True

    def tecla_multimedia(self, accion):
        self.acciones.append(("multimedia", accion))
        return True

    def bloquear(self):
        self.acciones.append(("bloquear",))
        return True

    def apagar(self, reiniciar=False, segundos=30):
        self.acciones.append(("reiniciar" if reiniciar else "apagar", segundos))
        return True

    def cancelar_apagado(self):
        self.acciones.append(("cancelar_apagado",))
        return True

    # Manos de mentira: una ventana del Bloc de notas con un campo y dos botones.
    def manos_disponibles(self):
        return True

    def ventanas(self):
        return ["Sin título: Bloc de notas", "Spotify Premium"]

    def enfocar_ventana(self, nombre):
        self.acciones.append(("enfocar", nombre))
        return next((v for v in self.ventanas() if nombre.lower() in v.lower()), None)

    def ver_pantalla(self):
        return "Sin título: Bloc de notas", [
            Elemento(1, "campo", "Editor de texto", ""),
            Elemento(2, "menú", "Archivo"),
            Elemento(3, "botón", "Guardar"),
        ]

    def clic(self, objetivo):
        self.acciones.append(("clic", objetivo))
        nombres = {"1": "Editor de texto", "2": "Archivo", "3": "Guardar"}
        return nombres.get(str(objetivo), objetivo if objetivo.lower() in ("guardar", "archivo") else None)

    def escribir(self, texto, enter=False):
        self.acciones.append(("escribir", texto, enter))
        return True

    def teclas(self, combo):
        self.acciones.append(("teclas", combo))
        return True

    def desplazar(self, direccion, veces=3):
        self.acciones.append(("desplazar", direccion))
        return True

    def copiar(self, texto):
        self.acciones.append(("copiar", texto))
        return True

    def powershell(self, comando):
        self.acciones.append(("powershell", comando))
        return True, "ok"

    def abrir_con(self, programa, ruta):
        self.acciones.append(("abrir_con", programa, ruta))
        return True

    def existe_comando(self, comando):
        return True

    def abrir_terminal(self, carpeta, comando):
        self.acciones.append(("terminal", carpeta, tuple(comando)))
        return True
