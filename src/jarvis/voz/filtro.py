"""Descarta lo que Whisper "inventa" con ruido: letras sueltas, frases típicas de
subtítulos ("Gracias por ver el video"), puntos suspensivos. Así Jarvis no responde a
algo que no dijiste."""

from __future__ import annotations

import re

from loguru import logger
from pipecat.frames.frames import Frame, TranscriptionFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from ..texto import normalizar

ALUCINACIONES = [
    r"gracias por ver( el video)?",
    r"subtitulos? (realizados? )?por",
    r"amara\.?org",
    r"suscribete",
    r"no olvides suscribirte",
    r"(\[|\()?musica(\]|\))?",
    r"(\[|\()?(risas|aplausos|silencio)(\]|\))?",
    r"(\.\s*)+",
    r"mas informacion en",
]
_ALUCINACION = re.compile(rf"^\s*(?:{'|'.join(ALUCINACIONES)})\s*[.!?¡¿]*\s*$")
# Palabras cortas que sí son respuestas válidas.
CORTAS_VALIDAS = {"si", "no", "ok", "ya", "va", "eh"}


def es_ruido(texto: str) -> bool:
    t = normalizar(texto).strip(" .,;:!?¡¿-…\"'")
    if not t:
        return True
    letras = re.sub(r"[^a-zñ0-9]", "", t)
    if len(letras) <= 2 and t not in CORTAS_VALIDAS:
        return True
    if re.search(r"amara\.?org|subtitulos? (realizados? )?por|gracias por ver el video", t):
        return True
    return bool(_ALUCINACION.match(t))


class FiltroOido(FrameProcessor):
    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, TranscriptionFrame) and es_ruido(frame.text):
            logger.info(f"Ignoro lo que parece ruido: {frame.text!r}")
            return
        await self.push_frame(frame, direction)
