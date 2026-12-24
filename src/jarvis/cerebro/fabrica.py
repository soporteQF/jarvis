"""Crea el servicio de IA según la configuración. Cambiar de cerebro es cambiar
dos líneas del YAML: ``motor`` y ``modelo``."""

from __future__ import annotations

from ..config import Config, llave

URLS = {
    "ollama": "http://localhost:11434/v1",
    "groq": "https://api.groq.com/openai/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
    "openrouter": "https://openrouter.ai/api/v1",
}
LLAVES = {
    "groq": "GROQ_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}


# Si el cerebro elegido no está disponible, se usa el primero de estos que tenga llave.
RESPALDOS = [
    ("groq", "openai/gpt-oss-120b"),
    ("gemini", "gemini-3.5-flash-lite"),
]
# Si el modelo configurado ya no existe en esa nube, se usa el primero disponible de estos.
PREFERIDOS = {
    "groq": ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b", "llama-3.3-70b-versatile"],
    "gemini": ["gemini-3.5-flash-lite", "gemini-3.6-flash", "gemini-3.8-flash", "gemini-3.1-flash-lite"],
}


# Modelos que la nube dijo tener al arrancar (para no pasar a un respaldo que no existe).
VISTOS: dict[str, set[str]] = {}


def modelo_disponible(motor: str, modelo: str, clave: str | None, url: str | None = None) -> tuple[str, str]:
    """Comprueba en la nube que el modelo existe; si no, elige otro disponible.

    Devuelve (modelo, aviso). Si no se puede consultar, deja el modelo como está.
    """
    import httpx

    base = (url or URLS.get(motor) or "").rstrip("/")
    if not base or not clave or motor not in PREFERIDOS:
        return modelo, ""
    try:
        r = httpx.get(f"{base}/models", headers={"Authorization": f"Bearer {clave}"}, timeout=5)
        r.raise_for_status()
        ids = {str(m.get("id", "")).removeprefix("models/") for m in r.json().get("data", [])}
    except Exception:  # noqa: BLE001
        return modelo, ""
    if ids:
        VISTOS[motor] = ids
    if not ids or modelo in ids:
        return modelo, ""
    for candidato in PREFERIDOS[motor]:
        if candidato in ids:
            return candidato, f"el modelo {modelo} ya no está en {motor}; uso {candidato}."
    return modelo, ""


class FaltaLlave(RuntimeError):
    pass


def ollama_listo(config: Config) -> tuple[bool, str]:
    """¿Responde Ollama y tiene el modelo? Devuelve (listo, motivo si no)."""
    import httpx

    c = config.cerebro
    base = (c.url or URLS["ollama"]).removesuffix("/v1").rstrip("/")
    try:
        modelos = [m["name"] for m in httpx.get(f"{base}/api/tags", timeout=2).json().get("models", [])]
    except Exception:  # noqa: BLE001
        return False, "Ollama no está instalado o no está abierto"
    if any(m == c.modelo or m.split(":")[0] == c.modelo for m in modelos):
        return True, ""
    return False, f"Ollama no tiene el modelo {c.modelo} (ollama pull {c.modelo})"


def elegir_cerebro(config: Config) -> tuple[str | None, str | None, str]:
    """Decide qué cerebro usar de verdad: (motor, modelo, aviso).

    Si el elegido no está disponible, usa una nube gratis que tenga llave en .env.
    Si no hay ninguno, devuelve motor None: Jarvis funciona solo con atajos.
    """
    c = config.cerebro
    if c.motor == "ollama":
        listo, motivo = ollama_listo(config)
        if listo:
            return "ollama", c.modelo, ""
    elif llave(LLAVES[c.motor]):
        modelo, aviso = modelo_disponible(c.motor, c.modelo, llave(LLAVES[c.motor]), c.url)
        return c.motor, modelo, aviso
    else:
        motivo = f"falta {LLAVES[c.motor]} en el archivo .env"
    for motor, modelo in RESPALDOS:
        if motor != c.motor and llave(LLAVES[motor]):
            modelo, _ = modelo_disponible(motor, modelo, llave(LLAVES[motor]))
            return motor, modelo, f"{motivo}; uso {motor} ({modelo}) con tu llave del archivo .env."
    return None, None, (
        f"{motivo}. Por ahora solo entiendo órdenes directas (abrir apps, volumen, hora...). "
        "Para conversar, pon una llave gratis de Groq en el archivo .env (mira el README)."
    )


def crear_llm(config: Config, instrucciones: str, motor: str | None = None, modelo: str | None = None):
    c = config.cerebro.model_copy(update={"motor": motor or config.cerebro.motor, "modelo": modelo or config.cerebro.modelo})
    motor = c.motor
    llave_api = None
    if motor in LLAVES:
        llave_api = llave(LLAVES[motor])
        if not llave_api:
            raise FaltaLlave(
                f"El cerebro '{motor}' necesita {LLAVES[motor]} en el archivo .env "
                "(o cambia cerebro.motor a 'ollama' para usarlo gratis y local)."
            )

    if motor == "anthropic":
        from pipecat.services.anthropic.llm import AnthropicLLMService

        return AnthropicLLMService(
            api_key=llave_api,
            settings=AnthropicLLMService.Settings(
                model=c.modelo, system_instruction=instrucciones,
                temperature=c.temperatura, max_tokens=c.max_tokens,
            ),
        )

    if motor == "ollama":
        from pipecat.services.ollama.llm import OLLamaLLMService

        return OLLamaLLMService(
            base_url=c.url or URLS["ollama"],
            settings=OLLamaLLMService.Settings(
                model=c.modelo, system_instruction=instrucciones,
                temperature=c.temperatura, max_tokens=c.max_tokens,
            ),
        )

    from .resiliente import CerebroResiliente

    extra = {}
    if "gpt-oss" in c.modelo:
        extra["reasoning_effort"] = "low"  # piensa poco y responde rápido, mejor para voz
    # Si la nube pone límite, se pasa un rato a otro modelo de la misma nube (cada uno tiene su cupo).
    respaldos = [m for m in PREFERIDOS.get(motor, []) if m != c.modelo and (motor not in VISTOS or m in VISTOS[motor])]
    return CerebroResiliente(
        respaldos=respaldos,
        api_key=llave_api,
        base_url=c.url or URLS.get(motor),
        settings=CerebroResiliente.Settings(
            model=c.modelo, system_instruction=instrucciones,
            temperature=c.temperatura, max_tokens=c.max_tokens, extra=extra,
        ),
    )
