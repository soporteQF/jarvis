"""Utilidades de texto en español."""

from __future__ import annotations

import re
import unicodedata

_NUMEROS = {
    "cero": 0, "uno": 1, "una": 1, "un": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5,
    "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12,
    "trece": 13, "catorce": 14, "quince": 15, "dieciseis": 16, "diecisiete": 17,
    "dieciocho": 18, "diecinueve": 19, "veinte": 20, "veinticinco": 25, "treinta": 30,
    "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80,
    "noventa": 90, "cien": 100, "ciento": 100, "maximo": 100, "medio": 50, "mitad": 50,
}


def sin_tildes(texto: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    )


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes ni signos, espacios simples. 'Ábreme Spotify!' -> 'abreme spotify'."""
    texto = sin_tildes(texto.lower())
    texto = re.sub(r"[^\w\s%:/.-]", " ", texto)
    texto = re.sub(r"(?<!\w)[.-]|[.-](?!\w)", " ", texto)  # puntos y guiones sueltos
    return re.sub(r"\s+", " ", texto).strip()


def numero(texto: str) -> int | None:
    """Saca un número de un texto: '50', 'cincuenta', 'treinta y cinco', 'al 70%'."""
    t = normalizar(texto)
    m = re.search(r"\d+", t)
    if m:
        return int(m.group())
    total, visto = 0, False
    for palabra in t.split():
        if palabra in _NUMEROS:
            total += _NUMEROS[palabra]
            visto = True
    return total if visto else None


def para_voz(texto: str) -> str:
    """Quita formato que no se puede decir en voz alta (markdown, emojis, enlaces)."""
    texto = re.sub(r"https?://\S+", "", texto)
    texto = re.sub(r"[*_`#>|~]+", "", texto)
    texto = re.sub(r"^\s*[-•]\s+", "", texto, flags=re.MULTILINE)
    texto = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF]", "", texto)
    return re.sub(r"[ \t]+", " ", texto).strip()
