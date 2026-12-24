"""Cerebro que aguanta los tropiezos de la nube gratis.

- Límite de Groq (429/413): espera lo que pide si es poco o se pasa un rato a otro modelo de Groq,
  que tiene su propio cupo.
- Conexión que se corta, demora o error del servidor: reintenta una o dos veces.
- "tool_use_failed" (el modelo armó mal una herramienta, pasa con gpt-oss): reintenta y, si vuelve,
  responde sin herramientas.
- Un 400 cualquiera ya no "mata" el cerebro el resto del día: solo la llave mala o el modelo inexistente.
Nunca reintenta si ya empezó a hablar o a usar una herramienta, para no repetir nada.
"""

from __future__ import annotations

import asyncio
import time

from loguru import logger
from pipecat.frames.frames import FunctionCallsStartedFrame, LLMTextFrame
from pipecat.processors.frame_processor import FrameDirection
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.utils.errors import ErrorCategory


def clasificar(e: BaseException) -> str:
    """limite | conexion | tiempo | servidor | herramienta | llave | modelo | otro"""
    nombre = type(e).__name__
    texto = str(e).lower()
    estado = getattr(e, "status_code", None) or getattr(getattr(e, "response", None), "status_code", None)
    if isinstance(e, TimeoutError) or "timeout" in nombre.lower() or "timed out" in texto:
        return "tiempo"
    if estado in (429, 413) or "rate limit" in texto or "rate_limit" in texto or "too many requests" in texto:
        return "limite"
    if estado == 401 or "invalid api key" in texto or "authentication" in nombre.lower():
        return "llave"
    if estado == 404 or "model_not_found" in texto or "does not exist" in texto or "decommissioned" in texto:
        return "modelo"
    if "tool_use_failed" in texto or "failed to call a function" in texto or "tool call validation" in texto \
            or "output_parse_failed" in texto or "parsing failed" in texto:
        return "herramienta"
    if (estado and 500 <= estado < 600) or "internal server error" in texto or "service unavailable" in texto \
            or "overloaded" in texto:
        return "servidor"
    if "connect" in nombre.lower() or "connection" in texto or isinstance(e, (ConnectionError, OSError)):
        return "conexion"
    return "otro"


def espera_pedida(e: BaseException) -> float | None:
    """Los segundos que pide la nube antes de reintentar (cabecera retry-after o el texto del error)."""
    respuesta = getattr(e, "response", None)
    try:
        valor = respuesta.headers.get("retry-after") if respuesta is not None else None
        if valor:
            return float(valor)
    except (AttributeError, ValueError):
        pass
    import re

    m = re.search(r"try again in (?:(\d+)m)?([\d.]+)s", str(e))
    if m:
        return int(m.group(1) or 0) * 60 + float(m.group(2))
    return None


REINTENTABLES = {"limite", "conexion", "tiempo", "servidor", "herramienta", "modelo"}


class CerebroResiliente(OpenAILLMService):
    def __init__(self, *args, respaldos: list[str] | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self._respaldos = [m for m in (respaldos or [])]
        self._temporal: str | None = None
        self._temporal_hasta = 0.0
        self._sin_herramientas = False
        self._salida = 0
        self.ultimo_tipo_error: str | None = None

    # ------------------------------------------------------------------ pedido
    def _modelo_actual(self, configurado: str) -> str:
        if self._temporal and time.monotonic() < self._temporal_hasta:
            return self._temporal
        self._temporal = None
        return configurado

    def build_chat_completion_params(self, params_from_context) -> dict:
        params = super().build_chat_completion_params(params_from_context)
        modelo = self._modelo_actual(params.get("model", ""))
        params["model"] = modelo
        if "gpt-oss" not in modelo and "qwen" not in modelo:
            params.pop("reasoning_effort", None)
            if isinstance(params.get("extra_body"), dict):
                params["extra_body"].pop("reasoning_effort", None)
        if self._sin_herramientas:
            params.pop("tools", None)
            params.pop("tool_choice", None)
        return params

    def _siguiente_modelo(self, actual: str) -> str | None:
        for m in self._respaldos:
            if m != actual and m != self._temporal:
                return m
        return None

    async def push_frame(self, frame, direction: FrameDirection = FrameDirection.DOWNSTREAM):
        if isinstance(frame, (LLMTextFrame, FunctionCallsStartedFrame)):
            self._salida += 1
        await super().push_frame(frame, direction)

    async def _process_context(self, context):
        configurado = self._settings.model
        try:
            for intento in range(3):
                self._salida = 0
                try:
                    await super()._process_context(context)
                    self.ultimo_tipo_error = None
                    return
                except asyncio.CancelledError:
                    raise
                except Exception as e:  # noqa: BLE001
                    tipo = clasificar(e)
                    self.ultimo_tipo_error = tipo
                    if self._salida or tipo not in REINTENTABLES or intento == 2:
                        raise
                    actual = self._modelo_actual(configurado)
                    logger.warning(f"Cerebro ({actual}): {tipo}, reintento {intento + 1}: {str(e)[:200]}")
                    if tipo in ("limite", "modelo"):
                        espera = espera_pedida(e)
                        siguiente = self._siguiente_modelo(actual)
                        if tipo == "limite" and espera is not None and espera <= 2.5:
                            await asyncio.sleep(espera)
                        elif siguiente:
                            self._temporal, self._temporal_hasta = siguiente, time.monotonic() + 90
                            logger.info(f"Cerebro: uso {siguiente} por un rato ({tipo} en {actual})")
                        else:
                            await asyncio.sleep(min(espera or 2.0, 4.0))
                    elif tipo == "herramienta":
                        self._sin_herramientas = intento >= 1
                    else:
                        await asyncio.sleep(0.7 * (intento + 1))
        finally:
            self._sin_herramientas = False

    # ------------------------------------------------------------------ errores
    async def push_error(self, error_msg: str, exception: Exception | None = None, fatal: bool = False,
                         category: ErrorCategory | None = None, force_treat_as_permanent: bool = False):
        if exception is not None and category is None:
            tipo = clasificar(exception)
            self.ultimo_tipo_error = tipo
            category = {
                "limite": ErrorCategory.RATE_LIMIT, "conexion": ErrorCategory.CONNECTIVITY,
                "tiempo": ErrorCategory.CONNECTIVITY, "servidor": ErrorCategory.SERVER,
                "herramienta": ErrorCategory.APPLICATION, "otro": ErrorCategory.APPLICATION,
                "llave": ErrorCategory.AUTHENTICATION, "modelo": ErrorCategory.INVALID_REQUEST,
            }[tipo]
        await super().push_error(error_msg, exception=exception, fatal=fatal, category=category,
                                 force_treat_as_permanent=force_treat_as_permanent)
