"""Leer y cambiar la configuración desde la ventana, sin perder tus comentarios.

``config/jarvis.yaml`` se edita línea por línea (no se reescribe entero), así que
tus notas y el orden quedan como estaban. Las llaves van a ``.env``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

import yaml

from ..cerebro.fabrica import LLAVES
from ..config import CARPETA_CONFIG, RAIZ, Config

VOCES_EDGE = [
    ("es-PE-AlexNeural", "Alex · Perú"),
    ("es-PE-CamilaNeural", "Camila · Perú"),
    ("es-MX-JorgeNeural", "Jorge · México"),
    ("es-MX-DaliaNeural", "Dalia · México"),
    ("es-CO-GonzaloNeural", "Gonzalo · Colombia"),
    ("es-CO-SalomeNeural", "Salomé · Colombia"),
    ("es-AR-TomasNeural", "Tomás · Argentina"),
    ("es-ES-AlvaroNeural", "Álvaro · España"),
    ("es-ES-ElviraNeural", "Elvira · España"),
    ("es-US-AlonsoNeural", "Alonso · EE. UU."),
]

# Lo que la ventana deja cambiar. (sección, clave): descripción para armar el formulario.
CAMPOS: dict[str, dict[str, Any]] = {
    "nombre": {"tipo": "texto", "etiqueta": "Nombre del asistente",
               "ayuda": "Responde a este nombre dicho en español, y también a \"Hey Jarvis\"."},
    "usuario.nombre": {"tipo": "texto", "etiqueta": "Tu nombre"},
    "usuario.tratamiento": {"tipo": "texto", "etiqueta": "Cómo te llama Jarvis"},
    "usuario.ciudad": {"tipo": "texto", "etiqueta": "Tu ciudad (para el clima)"},
    "cerebro.motor": {
        "tipo": "opciones", "etiqueta": "Cerebro",
        "opciones": [["groq", "Groq · gratis y rapidísimo"], ["gemini", "Gemini · gratis"],
                     ["ollama", "Ollama · en tu PC"], ["anthropic", "Claude · de pago"],
                     ["openai", "OpenAI · de pago"], ["openrouter", "OpenRouter"]],
    },
    "cerebro.modelo": {"tipo": "texto", "etiqueta": "Modelo",
                       "sugerencias": ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "gemini-3.5-flash-lite",
                                       "gemma4:e2b", "claude-haiku-4-5"]},
    "oido.motor": {
        "tipo": "opciones", "etiqueta": "Oído",
        "opciones": [["auto", "Automático · Groq si tienes la llave"], ["groq", "Groq · nube"],
                     ["whisper", "Whisper · en tu PC"]],
    },
    "oido.modelo_nube": {
        "tipo": "opciones", "etiqueta": "Precisión del oído en Groq",
        "opciones": [["whisper-large-v3", "Máxima · recomendado"], ["whisper-large-v3-turbo", "Turbo · un poco más rápido"]],
    },
    "oido.pistas": {"tipo": "texto", "etiqueta": "Nombres que debe reconocer",
                    "ayuda": "Tus apps, proyectos y palabras raras, separadas por comas."},
    "audio.microfono": {"tipo": "opciones", "etiqueta": "Micrófono", "opciones": [[None, "El de Windows (predeterminado)"]],
                        "dinamico": "microfonos"},
    "voz.motor": {"tipo": "opciones", "etiqueta": "Motor de voz",
                  "opciones": [["edge", "Natural · necesita internet"], ["kokoro", "Local · sin internet"]]},
    "voz.edge_voz": {"tipo": "opciones", "etiqueta": "Voz", "opciones": [list(v) for v in VOCES_EDGE]},
    "voz.edge_velocidad": {"tipo": "opciones", "etiqueta": "Velocidad al hablar",
                           "opciones": [["-10%", "Pausada"], ["+0%", "Normal"], ["+8%", "Ágil"],
                                        ["+15%", "Rápida"], ["+25%", "Muy rápida"]]},
    "activacion.umbral": {"tipo": "deslizador", "etiqueta": "Sensibilidad de \"Hey Jarvis\"",
                          "min": 0.2, "max": 0.8, "paso": 0.05, "invertido": True,
                          "ayuda": "Más a la izquierda: te oye más fácil. Más a la derecha: se despierta menos solo."},
    "activacion.por_transcripcion": {"tipo": "interruptor", "etiqueta": "Entender \"Jarvis\" dicho en español"},
    "activacion.segundos_conversacion": {"tipo": "deslizador", "etiqueta": "Sigue escuchando después de responder",
                                         "min": 3, "max": 30, "paso": 1, "unidad": "s"},
    "activacion.interrupcion": {"tipo": "opciones", "etiqueta": "Para interrumpirlo",
                                "opciones": [["palabra", "Decir \"Hey Jarvis\" · con parlantes"],
                                             ["voz", "Solo hablar · con audífonos"]]},
    "activacion.sonidos": {"tipo": "interruptor", "etiqueta": "Sonidos al despertar y dormir"},
    "navegador": {"tipo": "opciones", "etiqueta": "Navegador que uso", "opciones": [["", "El predeterminado de Windows"]],
                  "dinamico": "navegadores"},
    "minero_repo": {"tipo": "texto", "etiqueta": "Repo de tu minero de estrategias (vacío = no leerlo)"},
    "ventana.tema": {"tipo": "opciones", "etiqueta": "Tema", "opciones": [
        ["noche", "Noche"], ["dia", "Día"], ["trading", "Trading"], ["auto", "Automático (día de 7 a 18)"]]},
    "ventana.efectos": {"tipo": "opciones", "etiqueta": "Efectos", "opciones": [
        ["alto", "Altos · orbe 3D completo"], ["medio", "Medios · orbe 3D liviano"], ["bajo", "Bajos · para ahorrar batería"]]},
    "ventana.sin_marco": {"tipo": "interruptor", "etiqueta": "Ventana sin marco de Windows (con modo mini)"},
    "ventana.vidrio": {"tipo": "interruptor", "etiqueta": "Vidrio esmerilado sobre tu escritorio"},
    "manos": {"tipo": "interruptor", "etiqueta": "Dejar que use el mouse y el teclado"},
    "ojos": {"tipo": "interruptor", "etiqueta": "Mirar la pantalla con visión cuando una app no deja leer sus botones"},
}

NOMBRES_LLAVES = {
    "GITHUB_TOKEN": "GitHub (solo lectura, para tu minero)",
    "GROQ_API_KEY": "Groq", "GEMINI_API_KEY": "Gemini", "ANTHROPIC_API_KEY": "Claude (Anthropic)",
    "OPENAI_API_KEY": "OpenAI", "OPENROUTER_API_KEY": "OpenRouter",
}
assert set(LLAVES.values()) <= set(NOMBRES_LLAVES)


def ruta_config() -> Path:
    return Path(os.environ.get("JARVIS_CONFIG") or CARPETA_CONFIG / "jarvis.yaml")


def ruta_env() -> Path:
    return Path(os.environ.get("JARVIS_ENV") or RAIZ / ".env")


def _escalar(valor: Any) -> str:
    if isinstance(valor, bool):
        return "true" if valor else "false"
    if valor is None:
        return "null"
    if isinstance(valor, (int, float)):
        return repr(round(valor, 4)) if isinstance(valor, float) else str(valor)
    return json.dumps(str(valor), ensure_ascii=False)  # un texto JSON es YAML válido


def poner(texto: str, campo: str, valor: Any) -> str:
    """Cambia ``seccion.clave`` (o ``clave`` de primer nivel) conservando el resto."""
    lineas = texto.splitlines()
    nuevo = _escalar(valor)
    partes = campo.split(".")
    if len(partes) == 1:
        clave = partes[0]
        for i, l in enumerate(lineas):
            m = re.match(rf"^{re.escape(clave)}:\s*(?P<v>[^#\n]*?)(?P<c>\s+#.*)?$", l)
            if m:
                lineas[i] = f"{clave}: {nuevo}{m.group('c') or ''}"
                return "\n".join(lineas) + "\n"
        lineas.append(f"{clave}: {nuevo}")
        return "\n".join(lineas) + "\n"

    seccion, clave = partes
    inicio = next((i for i, l in enumerate(lineas) if re.match(rf"^{re.escape(seccion)}:\s*(#.*)?$", l)), None)
    if inicio is None:
        lineas += ["", f"{seccion}:", f"  {clave}: {nuevo}"]
        return "\n".join(lineas) + "\n"
    fin = len(lineas)
    for j in range(inicio + 1, len(lineas)):
        if lineas[j] and not lineas[j].startswith((" ", "\t", "#")):
            fin = j
            break
    for k in range(inicio + 1, fin):
        m = re.match(rf"^(?P<s>\s+){re.escape(clave)}:\s*(?P<v>[^#\n]*?)(?P<c>\s+#.*)?$", lineas[k])
        if m:
            lineas[k] = f"{m.group('s')}{clave}: {nuevo}{m.group('c') or ''}"
            return "\n".join(lineas) + "\n"
    ultima = inicio
    for k in range(inicio + 1, fin):
        if lineas[k].strip() and not lineas[k].lstrip().startswith("#"):
            ultima = k
    lineas.insert(ultima + 1, f"  {clave}: {nuevo}")
    return "\n".join(lineas) + "\n"


def leer_texto() -> str:
    ruta = ruta_config()
    if not ruta.exists():
        ejemplo = CARPETA_CONFIG / "jarvis.example.yaml"
        ruta.parent.mkdir(parents=True, exist_ok=True)
        if ejemplo.exists():
            shutil.copyfile(ejemplo, ruta)
        else:
            ruta.write_text("", encoding="utf-8")
    return ruta.read_text(encoding="utf-8")


def valores(config: Config) -> dict[str, Any]:
    datos = config.model_dump()
    salida = {}
    for campo in CAMPOS:
        actual: Any = datos
        for parte in campo.split("."):
            actual = actual.get(parte) if isinstance(actual, dict) else None
        salida[campo] = actual
    return salida


def guardar(cambios: dict[str, Any]) -> Config:
    """Aplica los cambios, comprueba que la configuración sigue siendo válida y la guarda."""
    desconocidos = set(cambios) - set(CAMPOS)
    if desconocidos:
        raise ValueError(f"No se puede cambiar: {', '.join(sorted(desconocidos))}")
    texto = leer_texto()
    for campo, valor in cambios.items():
        texto = poner(texto, campo, valor)
    config = Config.model_validate(yaml.safe_load(texto) or {})  # lanza error si algo quedó mal
    ruta_config().write_text(texto, encoding="utf-8")
    return config


def llaves_guardadas() -> dict[str, bool]:
    return {n: bool(os.environ.get(n, "").strip()) for n in NOMBRES_LLAVES}


def guardar_llave(nombre: str, valor: str) -> None:
    if nombre not in NOMBRES_LLAVES:
        raise ValueError("Esa llave no existe")
    valor = (valor or "").strip()
    if any(c in valor for c in "\r\n\0") or len(valor) > 400:
        raise ValueError("La llave tiene caracteres raros")
    ruta = ruta_env()
    texto = ruta.read_text(encoding="utf-8") if ruta.exists() else ""
    lineas = texto.splitlines()
    for i, l in enumerate(lineas):
        if re.match(rf"^\s*{nombre}\s*=", l):
            lineas[i] = f"{nombre}={valor}"
            break
    else:
        lineas.append(f"{nombre}={valor}")
    ruta.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    if valor:
        os.environ[nombre] = valor
    else:
        os.environ.pop(nombre, None)
