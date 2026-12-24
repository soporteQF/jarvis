"""Configuración de Jarvis.

Todo se ajusta en ``config/jarvis.yaml`` (copia de ``config/jarvis.example.yaml``).
Las llaves de servicios en la nube van en ``.env`` y nunca en el YAML.
Si falta el archivo, se usan los valores por defecto: todo gratis y local.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

RAIZ = Path(__file__).resolve().parents[2]
CARPETA_CONFIG = RAIZ / "config"
CARPETA_MODELOS = RAIZ / "modelos"


class Usuario(BaseModel):
    nombre: str = ""  # tu nombre (lo pones en Ajustes o en config/jarvis.yaml)
    tratamiento: str = ""  # cómo te llama Jarvis: tu nombre, "señor", "jefe"... vacío = sin nombre
    ciudad: str = "Lima"
    pais: str = "Perú"
    zona_horaria: str = "America/Lima"


class Activacion(BaseModel):
    modelo: str = "hey_jarvis_v0.1"
    umbral: float = Field(0.45, ge=0.05, le=0.99)
    # Segundo detector: transcribe frases cortas en tu PC y busca "Jarvis" (entiende la j española).
    por_transcripcion: bool = True
    modelo_transcripcion: str = "base"  # base (preciso) o tiny (más liviano)
    # Después de "Hey Jarvis" y de cada respuesta, sigue escuchando estos segundos
    # sin que tengas que repetir "Hey Jarvis".
    segundos_conversacion: float = Field(8.0, ge=2, le=120)
    sonidos: bool = True
    # palabra: lo interrumpes diciendo "Hey Jarvis" (recomendado con parlantes).
    # voz: lo interrumpes solo con hablar (recomendado con audífonos).
    interrupcion: Literal["palabra", "voz"] = "palabra"


class Audio(BaseModel):
    microfono: int | None = None  # índice; None = el predeterminado de Windows
    parlante: int | None = None


class Oido(BaseModel):
    """Voz a texto."""

    # auto: Groq (rápido y preciso) si tienes GROQ_API_KEY en .env; si no, Whisper en tu PC.
    motor: Literal["auto", "whisper", "groq"] = "auto"
    modelo: str = "small"  # tiny | base | small | medium | large-v3-turbo
    idioma: str = "es"
    # Modelo en Groq: whisper-large-v3 (el más exacto en español) o whisper-large-v3-turbo (más rápido).
    modelo_nube: str = "whisper-large-v3"
    # Palabras que Whisper debe reconocer bien (tus apps, proyectos, jerga).
    pistas: str = "Jarvis, Spotify, Visual Studio Code, Chrome, WhatsApp, YouTube, Netflix, GitHub"


class Voz(BaseModel):
    """Texto a voz."""

    motor: Literal["edge", "kokoro"] = "edge"
    # Voces neuronales de Microsoft, gratis vía edge-tts (necesita internet).
    # Peruanas: es-PE-AlexNeural (hombre), es-PE-CamilaNeural (mujer).
    edge_voz: str = "es-PE-AlexNeural"
    edge_velocidad: str = "+8%"
    # Voz 100% local y sin internet: em_alex, em_santa (hombre), ef_dora (mujer).
    kokoro_voz: str = "em_alex"
    kokoro_velocidad: float = 1.05
    # Si la voz elegida no funciona al arrancar (por ejemplo sin internet), usa esta.
    respaldo: Literal["kokoro", "ninguno"] = "kokoro"


class Cerebro(BaseModel):
    # ollama: gratis y local. groq / gemini: nube con capa gratis.
    # openai / anthropic / openrouter: nube de pago.
    motor: Literal["ollama", "groq", "gemini", "openai", "anthropic", "openrouter"] = "ollama"
    modelo: str = "gemma4:e2b"
    url: str | None = None  # para Ollama en otra PC o un servidor compatible con OpenAI
    temperatura: float = 0.6
    max_tokens: int = 400
    herramientas: bool = True  # deja que la IA use las habilidades (abrir apps, buscar...)
    historial: int = 16  # mensajes que recuerda dentro de la conversación (menos = menos tokens por pedido)


class Codigo(BaseModel):
    """Para pasarle tareas a Claude Code y abrir tus proyectos."""

    # Carpetas donde buscar tus repositorios (se busca hasta 2 niveles adentro).
    carpetas: list[str] = Field(
        default_factory=lambda: [
            "~/Documents/GitHub", "~/source/repos", "~/Documents", "~/Desktop",
            "~/Downloads", "~/proyectos", "~/Projects", "~",
        ]
    )
    comando_claude: str = "claude"


class Habilidades(BaseModel):
    # Nombres que dices -> app. El valor puede ser un .exe, un comando, un
    # protocolo (spotify:, ms-settings:) o el nombre de la app en el menú Inicio.
    apps: dict[str, str] = Field(
        default_factory=lambda: {
            "calculadora": "calc.exe",
            "bloc de notas": "notepad.exe",
            "notas": "notepad.exe",
            "explorador": "explorer.exe",
            "archivos": "explorer.exe",
            "mis archivos": "explorer.exe",
            "configuracion": "ms-settings:",
            "ajustes": "ms-settings:",
            "administrador de tareas": "taskmgr.exe",
            "terminal": "wt.exe",
            "consola": "cmd.exe",
            "paint": "mspaint.exe",
            "vs code": "Visual Studio Code",
            "visual": "Visual Studio Code",
            "codigo": "Visual Studio Code",
            "navegador": "chrome",
            "google chrome": "chrome",
            "whatsapp": "WhatsApp",
            "spotify": "Spotify",
            "trading view": "TradingView",
        }
    )
    # Sitios que se abren con "abre ..." o "entra a ...".
    sitios: dict[str, str] = Field(
        default_factory=lambda: {
            "youtube": "https://www.youtube.com",
            "gmail": "https://mail.google.com",
            "correo": "https://mail.google.com",
            "github": "https://github.com",
            "vercel": "https://vercel.com/dashboard",
            "supabase": "https://supabase.com/dashboard",
            "tradingview": "https://www.tradingview.com/chart/",
            "chatgpt": "https://chatgpt.com",
            "claude": "https://claude.ai",
            "instagram": "https://www.instagram.com",
            "netflix": "https://www.netflix.com",
            "google": "https://www.google.com",
            "calendario": "https://calendar.google.com",
            "drive": "https://drive.google.com",
        }
    )
    # Pide un "sí" antes de apagar, reiniciar o hacer algo difícil de deshacer.
    confirmar_riesgosas: bool = True
    # Zona horaria del mercado que sigues (para "¿cuánto falta para la apertura?").
    mercado_zona: str = "America/New_York"
    mercado_apertura: str = "09:30"
    mercado_cierre: str = "16:00"


class Ventana(BaseModel):
    # noche (oscuro turquesa), dia (claro), trading (negro con verde y rojo) o auto (día de 7 a 18)
    tema: Literal["noche", "dia", "trading", "auto"] = "noche"
    # alto: orbe 3D con muchas partículas · medio: menos partículas · bajo: orbe simple, sin desenfoques
    efectos: Literal["alto", "medio", "bajo"] = "alto"
    # Sin la barra blanca de Windows: barra propia, esquinas redondeadas y modo mini.
    sin_marco: bool = True
    # Vidrio esmerilado: se ve tu escritorio difuminado detrás de la ventana (Windows 11).
    vidrio: bool = True


class Config(BaseModel):
    nombre: str = "Jarvis"
    usuario: Usuario = Field(default_factory=Usuario)
    activacion: Activacion = Field(default_factory=Activacion)
    audio: Audio = Field(default_factory=Audio)
    oido: Oido = Field(default_factory=Oido)
    voz: Voz = Field(default_factory=Voz)
    ventana: Ventana = Field(default_factory=Ventana)
    cerebro: Cerebro = Field(default_factory=Cerebro)
    habilidades: Habilidades = Field(default_factory=Habilidades)
    codigo: Codigo = Field(default_factory=Codigo)
    # Deja que Jarvis maneje cualquier app: ver la pantalla, clic, escribir, atajos.
    manos: bool = True
    # Ojos de respaldo: una IA con visión mira la pantalla cuando una app no deja leer sus botones.
    ojos: bool = True
    # Navegador que uso para abrir páginas: Chrome, Edge, Firefox, Brave, Opera… (vacío = el de Windows)
    navegador: str = ""
    # Tu minero de estrategias (solo lectura): repo privado de GitHub (dueño/nombre) y la ruta del panel
    # JSON que exporta cada corrida. Vacío = Jarvis no lo lee.
    minero_repo: str = ""
    minero_archivo: str = ""
    modelo_ojos: str = "auto"
    # Memoria a largo plazo (solo en tu laptop, en datos/memoria.db).
    memoria: bool = True
    # Tu casa: focos WiZ y la tele, en tu wifi.
    casa: bool = True
    carpeta_modelos: Path = CARPETA_MODELOS

    @property
    def perfil(self) -> str:
        """Texto libre con lo que Jarvis sabe de ti (config/perfil.md)."""
        ruta = CARPETA_CONFIG / "perfil.md"
        return ruta.read_text(encoding="utf-8").strip() if ruta.exists() else ""


def cargar(ruta: str | Path | None = None) -> Config:
    """Carga la configuración desde YAML y las llaves desde ``.env``."""
    try:
        from dotenv import load_dotenv

        load_dotenv(RAIZ / ".env")
    except ImportError:  # pragma: no cover
        pass

    if ruta is None:
        ruta = os.environ.get("JARVIS_CONFIG") or CARPETA_CONFIG / "jarvis.yaml"
    ruta = Path(ruta)
    datos = {}
    if ruta.exists():
        datos = yaml.safe_load(ruta.read_text(encoding="utf-8")) or {}
    return Config.model_validate(datos)


def llave(nombre: str) -> str | None:
    """Lee una llave de API del entorno (.env)."""
    valor = os.environ.get(nombre, "").strip()
    return valor or None
