"""Los ojos de Jarvis: mira una captura de pantalla con una IA con visión.

Sirve de respaldo cuando una app no deja leer sus botones (UI Automation) ni el texto
en pantalla basta. Para ubicar dónde hacer clic usa una cuadrícula en dos pasos:
primero la celda en toda la pantalla y luego una más fina dentro de esa zona, porque
los modelos con visión aciertan mucho mejor eligiendo una celda que dando píxeles.
"""

from __future__ import annotations

import base64
import io
import json
import re
import string
from dataclasses import dataclass

import httpx
from loguru import logger
from PIL import Image, ImageDraw, ImageFont

GROQ = "https://api.groq.com/openai/v1"
# Modelos con visión de Groq, del mejor al más simple; si ninguno está, se busca otro con visión.
PREFERIDOS = [
    "meta-llama/llama-4-maverick-17b-128e-instruct",
    "meta-llama/llama-4-scout-17b-16e-instruct",
]


@dataclass
class Celda:
    columnas: int
    filas: int
    ancho: float
    alto: float

    def nombre(self, c: int, f: int) -> str:
        return f"{string.ascii_uppercase[c]}{f + 1}"

    def centro(self, nombre: str) -> tuple[float, float] | None:
        m = re.fullmatch(r"\s*([A-Za-z])\s*(\d{1,2})\s*", nombre or "")
        if not m:
            return None
        c = string.ascii_uppercase.index(m.group(1).upper())
        f = int(m.group(2)) - 1
        if not (0 <= c < self.columnas and 0 <= f < self.filas):
            return None
        return (c + 0.5) * self.ancho, (f + 0.5) * self.alto


def _fuente(tam: int):
    try:
        return ImageFont.load_default(size=tam)
    except TypeError:  # Pillow viejo
        return ImageFont.load_default()


def con_cuadricula(imagen: Image.Image, columnas: int, filas: int) -> tuple[Image.Image, Celda]:
    """Dibuja una cuadrícula con el nombre de cada celda (A1, B1…) encima de la imagen."""
    img = imagen.convert("RGB").copy()
    w, h = img.size
    celda = Celda(columnas, filas, w / columnas, h / filas)
    capa = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(capa)
    tam = max(11, int(min(celda.ancho, celda.alto) / 4.5))
    fuente = _fuente(tam)
    for c in range(1, columnas):
        x = int(c * celda.ancho)
        d.line([(x, 0), (x, h)], fill=(255, 0, 80, 150), width=2)
    for f in range(1, filas):
        y = int(f * celda.alto)
        d.line([(0, y), (w, y)], fill=(255, 0, 80, 150), width=2)
    for c in range(columnas):
        for f in range(filas):
            x, y = int(c * celda.ancho) + 2, int(f * celda.alto) + 2
            texto = celda.nombre(c, f)
            caja = d.textbbox((x, y), texto, font=fuente)
            d.rectangle([caja[0] - 1, caja[1] - 1, caja[2] + 2, caja[3] + 1], fill=(255, 255, 255, 190))
            d.text((x, y), texto, fill=(200, 0, 60, 255), font=fuente)
    img.paste(capa, (0, 0), capa)
    return img, celda


def a_jpeg(imagen: Image.Image, ancho_max: int = 1280) -> str:
    img = imagen.convert("RGB")
    if img.width > ancho_max:
        img = img.resize((ancho_max, round(img.height * ancho_max / img.width)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=82)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _json(texto: str) -> dict:
    m = re.search(r"\{.*\}", texto or "", re.S)
    if not m:
        return {}
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return {}


class Ojos:
    """Habla con un modelo con visión por la API compatible con OpenAI (Groq por defecto)."""

    def __init__(self, clave: str, modelo: str = "auto", url: str = GROQ, cliente: httpx.AsyncClient | None = None):
        self.clave = clave
        self.url = url.rstrip("/")
        self._modelo = None if modelo in ("", "auto") else modelo
        self._cliente = cliente

    def _http(self) -> httpx.AsyncClient:
        if self._cliente is None:
            self._cliente = httpx.AsyncClient(timeout=25)
        return self._cliente

    async def modelo(self) -> str:
        if self._modelo:
            return self._modelo
        try:
            r = await self._http().get(f"{self.url}/models", headers={"Authorization": f"Bearer {self.clave}"})
            r.raise_for_status()
            ids = [m.get("id", "") for m in r.json().get("data", [])]
        except Exception as e:  # noqa: BLE001
            logger.debug(f"No pude listar modelos con visión: {e}")
            ids = []
        elegido = next((p for p in PREFERIDOS if p in ids), None) or next(
            (i for i in ids if re.search(r"llama-4|vision|[-_]vl\b|vl-|qwen.*vl|gemma-3", i, re.I)), PREFERIDOS[-1])
        self._modelo = elegido
        logger.info(f"Ojos: {elegido}")
        return elegido

    async def preguntar(self, imagen: Image.Image, pregunta: str, en_json: bool = False, ancho_max: int = 1280) -> str:
        cuerpo = {
            "model": await self.modelo(),
            "temperature": 0,
            "max_completion_tokens": 400,
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": pregunta},
                {"type": "image_url", "image_url": {"url": a_jpeg(imagen, ancho_max)}},
            ]}],
        }
        if en_json:
            cuerpo["response_format"] = {"type": "json_object"}
        r = await self._http().post(f"{self.url}/chat/completions", json=cuerpo,
                                    headers={"Authorization": f"Bearer {self.clave}"})
        if r.status_code >= 400 and en_json:  # algunos modelos no aceptan json_object
            cuerpo.pop("response_format")
            r = await self._http().post(f"{self.url}/chat/completions", json=cuerpo,
                                        headers={"Authorization": f"Bearer {self.clave}"})
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"] or ""

    async def describir(self, imagen: Image.Image, pregunta: str = "") -> str:
        pedido = pregunta.strip() or "¿Qué hay en la pantalla?"
        return (await self.preguntar(
            imagen,
            "Eres los ojos de un asistente de voz y esta es la pantalla de la computadora del usuario. "
            f"Responde en español, breve y concreto (máximo 3 frases), solo con lo que se ve: {pedido}",
            ancho_max=1600,
        )).strip()

    async def ubicar(self, imagen: Image.Image, objetivo: str) -> tuple[int, int, str] | None:
        """Devuelve (x, y, qué es) en píxeles de ``imagen``, o None si no lo ve."""
        img1, celda1 = con_cuadricula(imagen, 16, 10)
        r1 = _json(await self.preguntar(
            img1,
            "Esta es una captura de pantalla con una cuadrícula roja; cada celda tiene su nombre (A1, B1…). "
            f"Busca en la pantalla: «{objetivo}». Ignora la cuadrícula al leer. Responde solo un JSON: "
            '{"encontrado": true o false, "celda": "nombre de la celda donde está el centro", '
            '"que_es": "qué elemento es, en pocas palabras"}. Si no lo ves con claridad, encontrado false.',
            en_json=True,
        ))
        if not r1.get("encontrado"):
            return None
        centro = celda1.centro(str(r1.get("celda", "")))
        if centro is None:
            return None
        # Segundo paso: acercarse a la zona (3x3 celdas alrededor) con una cuadrícula más fina.
        cx, cy = centro
        x0 = max(0, int(cx - 1.5 * celda1.ancho))
        y0 = max(0, int(cy - 1.5 * celda1.alto))
        x1 = min(imagen.width, int(cx + 1.5 * celda1.ancho))
        y1 = min(imagen.height, int(cy + 1.5 * celda1.alto))
        zona = imagen.crop((x0, y0, x1, y1))
        escala = max(1.0, 960 / max(1, zona.width))
        zona = zona.resize((round(zona.width * escala), round(zona.height * escala)), Image.LANCZOS)
        img2, celda2 = con_cuadricula(zona, 8, 6)
        try:
            r2 = _json(await self.preguntar(
                img2,
                f"Esta es una parte ampliada de la pantalla con una cuadrícula. Busca «{objetivo}» "
                f"({r1.get('que_es', '')}). Responde solo un JSON: "
                '{"encontrado": true o false, "celda": "celda donde está el centro del elemento"}.',
                en_json=True, ancho_max=960,
            ))
        except Exception as e:  # noqa: BLE001
            logger.debug(f"Segundo paso de los ojos falló: {e}")
            r2 = {}
        fino = celda2.centro(str(r2.get("celda", ""))) if r2.get("encontrado") else None
        if fino is None:
            return int(cx), int(cy), str(r1.get("que_es", objetivo))
        return int(x0 + fino[0] / escala), int(y0 + fino[1] / escala), str(r1.get("que_es", objetivo))
