"""Cerebro que aguanta los tropiezos de la nube gratis.

- Límite de Groq (429/413): espera lo que pide si es poco o se pasa un rato a otro modelo de Groq,
  que tiene su propio cupo.
- Conexión que se corta, demora o error del servidor: reintenta una o dos veces.
- "tool_use_failed" (el modelo armó mal una herramienta, pasa con gpt-oss): reintenta y, si vuelve,
  responde sin herramientas.
- Un 400 cualquiera ya no "mata" el cerebro el resto del día: solo la llave mala o el modelo inexistente.
- Respuesta vacía (gpt-oss a veces piensa y no dice nada): reintenta una vez y, si vuelve, avisa.
- Sin reintentos escondidos: el cliente de OpenAI reintentaba solo los 429 esperando hasta un minuto en
  silencio; ahora decide este cerebro (cambia de modelo al instante) y cada pedido tiene tiempo máximo.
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


class RespuestaVacia(RuntimeError):
    """La IA terminó sin decir nada ni usar herramientas."""


def clasificar(e: BaseException) -> str:
    """limite | conexion | tiempo | servidor | herramienta | llave | modelo | vacio | otro"""
    if isinstance(e, RespuestaVacia):
        return "vacio"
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

    m = re.search(r"try again in (?:(\d+)h)?(?:(\d+)m)?(?:([\d.]+)s)?", str(e))
    if m and any(m.groups()):
        return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + float(m.group(3) or 0)
    return None


def es_limite_diario(e: BaseException) -> bool:
    texto = str(e).lower()
    return "per day" in texto or "(rpd)" in texto or "(tpd)" in texto


REINTENTABLES = {"limite", "conexion", "tiempo", "servidor", "herramienta", "modelo", "vacio"}


class CerebroResiliente(OpenAILLMService):
    # Segundos: conectar, y esperar cada trozo de la respuesta (Groq suele dar el primero en menos de 1 s).
    TIEMPO_CONEXION = 5.0
    TIEMPO_RESPUESTA = 15.0

    def __init__(self, *args, respaldos: list[str] | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self._respaldos = [m for m in (respaldos or [])]
        self._temporal: str | None = None
        self._temporal_hasta = 0.0
        self._agotados: dict[str, float] = {}  # modelo -> hasta cuándo no tiene cupo
        self._sin_herramientas = False
        self._salida = 0
        self.ultimo_tipo_error: str | None = None
        self.ultimo_error: BaseException | None = None
        self.al_cupo = None  # recibe lo que la nube dice del cupo restante (para el diagnóstico)

    def create_client(self, api_key=None, base_url=None, organization=None, project=None, default_headers=None,
                      **kwargs):
        """Sin reintentos escondidos y con tiempo máximo; las conexiones viejas se cierran solas
        (antes quedaban abiertas para siempre y la primera pregunta tras un rato fallaba)."""
        import importlib

        from openai import AsyncOpenAI, DefaultAsyncHttpxClient
        from pipecat.utils.http import connection_limits

        # openai usa httpx o httpx2 según la versión: el Timeout tiene que ser del mismo.
        modulo = importlib.import_module(DefaultAsyncHttpxClient.__mro__[1].__module__.split(".")[0])
        tiempo = modulo.Timeout(self.TIEMPO_RESPUESTA, connect=self.TIEMPO_CONEXION)

        async def leer_cupo(respuesta):
            if self.al_cupo is not None:
                try:
                    cupo = {k: v for k, v in respuesta.headers.items() if k.startswith("x-ratelimit")}
                    if cupo:
                        self.al_cupo(cupo)
                except Exception:  # noqa: BLE001
                    pass

        return AsyncOpenAI(
            api_key=api_key, base_url=base_url, organization=organization, project=project,
            default_headers=default_headers, max_retries=0, timeout=tiempo,
            http_client=DefaultAsyncHttpxClient(
                timeout=tiempo,
                limits=connection_limits(max_keepalive_connections=4, max_connections=20, keepalive_expiry=20),
                event_hooks={"response": [leer_cupo]},
            ),
        )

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
        # Cada familia entiende otro "cuánto pensar": gpt-oss low/medium/high, qwen none/default, el resto nada.
        esfuerzo = "low" if "gpt-oss" in modelo else ("none" if "qwen" in modelo else None)
        for lugar in (params, params.get("extra_body") if isinstance(params.get("extra_body"), dict) else {}):
            if "reasoning_effort" in lugar:
                if esfuerzo:
                    lugar["reasoning_effort"] = esfuerzo
                else:
                    lugar.pop("reasoning_effort")
        if self._sin_herramientas:
            params.pop("tools", None)
            params.pop("tool_choice", None)
        return params

    def _siguiente_modelo(self, actual: str) -> str | None:
        ahora = time.monotonic()
        for m in self._respaldos:
            if m != actual and self._agotados.get(m, 0) <= ahora:
                return m
        return None

    def _cambiar_de_modelo(self, actual: str, segundos: float, motivo: str) -> bool:
        """Usa otro modelo mientras el actual no tenga cupo. Devuelve False si no queda ninguno."""
        self._agotados[actual] = time.monotonic() + segundos
        siguiente = self._siguiente_modelo(actual)
        if not siguiente:
            return False
        self._temporal, self._temporal_hasta = siguiente, self._agotados[actual]
        logger.info(f"Cerebro: uso {siguiente} por {segundos:.0f} s ({motivo} en {actual})")
        return True

    @staticmethod
    def _ultimo_rol(context) -> str | None:
        try:
            mensajes = context.get_messages()
            return mensajes[-1].get("role") if mensajes and isinstance(mensajes[-1], dict) else None
        except Exception:  # noqa: BLE001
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
                    if not self._salida and self._ultimo_rol(context) == "user":
                        # Pensó y no dijo nada (pasa con gpt-oss): una vez más y, si no, se avisa.
                        raise RespuestaVacia("la IA respondió vacío")
                    self.ultimo_tipo_error = None
                    return
                except asyncio.CancelledError:
                    raise
                except Exception as e:  # noqa: BLE001
                    tipo = clasificar(e)
                    self.ultimo_tipo_error, self.ultimo_error = tipo, e
                    tope = 1 if tipo == "vacio" else 2
                    if self._salida or tipo not in REINTENTABLES or intento >= tope:
                        raise
                    actual = self._modelo_actual(configurado)
                    logger.warning(f"Cerebro ({actual}): {tipo}, reintento {intento + 1}: {str(e)[:200]}")
                    if tipo == "modelo":
                        # Un modelo de respaldo que ya no existe: se saca de la lista para siempre.
                        if actual in self._respaldos:
                            self._respaldos.remove(actual)
                        if not self._cambiar_de_modelo(actual, 24 * 3600, "no existe"):
                            raise
                    elif tipo == "limite":
                        espera = espera_pedida(e)
                        if espera is not None and espera <= 2.5 and not es_limite_diario(e):
                            await asyncio.sleep(espera)
                        elif not self._cambiar_de_modelo(actual, max(espera or 60.0, 20.0),
                                                         "límite diario" if es_limite_diario(e) else "límite"):
                            raise
                    elif tipo == "herramienta":
                        self._sin_herramientas = intento >= 1
                    elif tipo != "vacio":
                        await asyncio.sleep(0.5 * (intento + 1))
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
                "vacio": ErrorCategory.APPLICATION, "llave": ErrorCategory.AUTHENTICATION,
                # Solo es definitivo si el modelo que elegiste no existe; un respaldo que falta no mata al cerebro.
                "modelo": ErrorCategory.INVALID_REQUEST if self._settings.model == self._modelo_actual(
                    self._settings.model) else ErrorCategory.APPLICATION,
            }[tipo]
        await super().push_error(error_msg, exception=exception, fatal=fatal, category=category,
                                 force_treat_as_permanent=force_treat_as_permanent)
