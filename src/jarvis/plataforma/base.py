"""Interfaz de las acciones del sistema. Cada método devuelve si de verdad funcionó."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class Elemento:
    """Algo que se puede tocar en la ventana activa."""

    numero: int
    tipo: str  # botón, campo, enlace, menú...
    nombre: str
    valor: str = ""

    def linea(self) -> str:
        texto = f"[{self.numero}] {self.tipo}: {self.nombre or '(sin nombre)'}"
        return texto + (f" = {self.valor!r}" if self.valor else "")


@dataclass(frozen=True)
class Palabra:
    """Una palabra que se lee en pantalla (OCR), con su caja en píxeles."""

    texto: str
    x: int
    y: int
    ancho: int
    alto: int


@dataclass(frozen=True)
class Navegador:
    nombre: str  # Chrome, Edge, Firefox, Brave, Opera…
    exe: str
    predeterminado: bool = False


@dataclass(frozen=True)
class AppInstalada:
    nombre: str  # como aparece en el menú Inicio
    id: str  # AppID de Windows (ruta o AUMID) o comando


class Plataforma(ABC):
    @abstractmethod
    def listar_apps(self) -> list[AppInstalada]:
        """Apps del menú Inicio."""

    @abstractmethod
    def abrir(self, objetivo: str) -> bool:
        """Abre un .exe, comando, protocolo (spotify:), archivo o AppID."""

    @abstractmethod
    def abrir_app_instalada(self, app: AppInstalada) -> bool: ...

    @abstractmethod
    def cerrar(self, nombre: str) -> int:
        """Cierra con cuidado (como el botón X) las ventanas que coinciden. Devuelve cuántas."""

    @abstractmethod
    def abrir_url(self, url: str) -> bool: ...

    @abstractmethod
    def volumen(self) -> int | None:
        """Volumen actual 0-100, o None si no se puede leer."""

    @abstractmethod
    def poner_volumen(self, nivel: int) -> bool: ...

    @abstractmethod
    def cambiar_volumen(self, delta: int) -> bool: ...

    @abstractmethod
    def silenciar(self, silencio: bool) -> bool: ...

    @abstractmethod
    def tecla_multimedia(self, accion: str) -> bool:
        """accion: play_pausa | siguiente | anterior | detener"""

    @abstractmethod
    def bloquear(self) -> bool: ...

    @abstractmethod
    def apagar(self, reiniciar: bool = False, segundos: int = 30) -> bool: ...

    @abstractmethod
    def cancelar_apagado(self) -> bool: ...

    # ---------------------------------------------------------------- manos
    # Manejar cualquier app. Por defecto no hay manos (por ejemplo en Linux).
    def manos_disponibles(self) -> bool:
        return False

    def ventanas(self) -> list[str]:
        return []

    def enfocar_ventana(self, nombre: str) -> str | None:
        return None

    def ver_pantalla(self) -> tuple[str, list[Elemento]]:
        return "", []

    def clic(self, objetivo: str) -> str | None:
        return None

    def escribir(self, texto: str, enter: bool = False) -> bool:
        return False

    def teclas(self, combo: str) -> bool:
        return False

    def desplazar(self, direccion: str, veces: int = 3) -> bool:
        return False

    def copiar(self, texto: str) -> bool:
        return False

    def powershell(self, comando: str) -> tuple[bool, str]:
        return False, "No disponible en este sistema."

    def abrir_terminal(self, carpeta: str, comando: list[str]) -> bool:
        """Abre una terminal nueva en la carpeta corriendo el comando (lista de argumentos)."""
        return False

    def abrir_con(self, programa: str, ruta: str) -> bool:
        """Abre una ruta con un programa de la línea de comandos (por ejemplo VS Code)."""
        return False

    # ------------------------------------------------------------ navegador
    def navegadores(self) -> list[Navegador]:
        """Navegadores instalados (el predeterminado marcado)."""
        return []

    def abrir_url_en(self, url: str, navegador: Navegador | None) -> bool:
        """Abre una dirección en un navegador concreto (o el predeterminado si es None)."""
        return self.abrir_url(url)

    def url_activa(self) -> str | None:
        """La dirección de la pestaña abierta en el navegador de adelante."""
        return None

    def copiar_pagina(self) -> str:
        """Selecciona y copia todo el texto de la página abierta (para páginas con sesión)."""
        return ""

    # ------------------------------------------------------ alarmas
    def sonar_alarma(self, sonar: bool) -> bool:
        """Empieza (True) o para (False) el timbre de la alarma, en bucle."""
        return False

    def sonido_aviso(self) -> None:
        """Un timbre corto para un recordatorio."""

    def programar_despertar(self, clave: str, cuando, repetir: str = "") -> bool:
        """Pide al sistema que despierte la laptop un minuto antes (si está suspendida)."""
        return False

    def quitar_despertar(self, clave: str) -> bool:
        return False

    def apagar_pantalla(self) -> bool:
        return False

    # ------------------------------------------------------ ojos y ajustes
    def captura(self):
        """Captura de la pantalla (imagen PIL) sin la ventana de Jarvis, o None."""
        return None

    def leer_texto(self, imagen) -> list | None:
        """Palabras en pantalla con su posición (OCR local), o None si no hay OCR."""
        return None

    def clic_en(self, x: int, y: int, boton: str = "izquierdo", doble: bool = False) -> bool:
        return False

    def titulo_activo(self) -> str:
        return ""

    def ventana_accion(self, accion: str, nombre: str = "") -> str | None:
        """minimizar, maximizar, restaurar, cerrar, izquierda, derecha o escritorio."""
        return None

    def brillo(self) -> int | None:
        return None

    def poner_brillo(self, nivel: int) -> bool:
        return False

    def modo_oscuro(self, activar: bool) -> bool:
        return False

    def leer_portapapeles(self) -> str:
        return ""

    def a_la_papelera(self, ruta: str) -> bool:
        return False

    # ------------------------------------------------------------ archivos
    CARPETAS = {
        "descargas": ["Downloads", "Descargas"],
        "documentos": ["Documents", "Documentos"],
        "escritorio": ["Desktop", "Escritorio"],
        "imagenes": ["Pictures", "Imágenes", "Imagenes"],
        "musica": ["Music", "Música", "Musica"],
        "videos": ["Videos", "Vídeos"],
    }

    def carpeta_conocida(self, nombre: str) -> "Path | None":  # noqa: F821
        """Descargas, Documentos, Escritorio… (también si OneDrive las movió)."""
        from pathlib import Path

        inicio = Path.home()
        for sub in self.CARPETAS.get(nombre, []):
            for base in (inicio, inicio / "OneDrive"):
                ruta = base / sub
                if ruta.is_dir():
                    return ruta
        return None

    def abrir_ruta(self, ruta: str) -> bool:
        """Abre una carpeta en el Explorador o un archivo con su programa."""
        return self.abrir(str(ruta))

    def mostrar_en_explorador(self, ruta: str) -> bool:
        """Abre la carpeta con el archivo ya seleccionado."""
        return False

    def existe_comando(self, comando: str) -> bool:
        import shutil

        return shutil.which(comando) is not None
