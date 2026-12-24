from pipecat.frames.frames import TTSSpeakFrame
from pipecat.tests.utils import run_test
from test_atajos import turno

from jarvis.atajos import SIN_CEREBRO, ProcesadorAtajos
from jarvis.cerebro.fabrica import elegir_cerebro
from jarvis.habilidades.fabrica import crear_registro


def _sin_llaves(monkeypatch):
    for n in ("GROQ_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(n, raising=False)


def test_sin_ollama_usa_groq_si_hay_llave(config, monkeypatch):
    _sin_llaves(monkeypatch)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_prueba")
    monkeypatch.setattr("jarvis.cerebro.fabrica.modelo_disponible", lambda m, mod, *a, **k: (mod, ""))
    config.cerebro.url = "http://127.0.0.1:9/v1"  # nadie escucha ahí
    motor, modelo, aviso = elegir_cerebro(config)
    assert motor == "groq" and modelo == "openai/gpt-oss-120b" and "groq" in aviso


def test_sin_ollama_ni_llaves_queda_solo_con_atajos(config, monkeypatch):
    _sin_llaves(monkeypatch)
    config.cerebro.url = "http://127.0.0.1:9/v1"
    motor, _, aviso = elegir_cerebro(config)
    assert motor is None and "Groq" in aviso


def test_nube_elegida_sin_llave_no_revienta(config, monkeypatch):
    _sin_llaves(monkeypatch)
    config.cerebro.motor = "anthropic"
    config.cerebro.url = "http://127.0.0.1:9/v1"
    motor, _, aviso = elegir_cerebro(config)
    assert motor is None and "ANTHROPIC_API_KEY" in aviso


async def test_sin_cerebro_explica_en_vez_de_quedarse_callado(config, plataforma):
    registro, _ = crear_registro(config, plataforma)
    abajo, _ = await run_test(
        ProcesadorAtajos(registro, sin_cerebro=True),
        frames_to_send=[turno("¿Quién ganó anoche?"), turno("abre spotify")],
        expected_down_frames=[TTSSpeakFrame, TTSSpeakFrame],
    )
    assert abajo[0].text == SIN_CEREBRO
    assert abajo[1].text == "Abriendo Spotify."


async def test_si_la_ia_falla_lo_dice_en_voz(config, plataforma):
    from pipecat.frames.frames import ErrorFrame
    from pipecat.processors.frame_processor import FrameDirection

    registro, _ = crear_registro(config, plataforma)
    abajo, arriba = await run_test(
        ProcesadorAtajos(registro),
        frames_to_send=[ErrorFrame(error="Connection error")],
        frames_to_send_direction=FrameDirection.UPSTREAM,
        expected_up_frames=[ErrorFrame],
    )
    from jarvis.atajos import AVISOS_ERROR

    assert any(isinstance(f, TTSSpeakFrame) and f.text == AVISOS_ERROR["conexion"] for f in abajo)


async def test_solo_hey_jarvis_no_va_a_la_ia(config, plataforma):
    from jarvis.voz.compuerta import OrdenJarvisFrame

    registro, _ = crear_registro(config, plataforma)
    abajo, arriba = await run_test(
        ProcesadorAtajos(registro),
        frames_to_send=[turno("Hey Jarvis.")],
        expected_down_frames=[],
    )
    assert any(isinstance(f, OrdenJarvisFrame) and f.accion == "escuchar" for f in arriba)


async def test_modelo_que_ya_no_existe_se_cambia_por_uno_disponible():
    import asyncio

    from llm_falso import LLMFalso

    from jarvis.cerebro.fabrica import modelo_disponible

    async with LLMFalso() as falso:
        modelo, aviso = await asyncio.to_thread(
            modelo_disponible, "groq", "llama-3.3-70b-versatile", "gsk_prueba", falso.url
        )
        igual, sin_aviso = await asyncio.to_thread(
            modelo_disponible, "groq", "openai/gpt-oss-20b", "gsk_prueba", falso.url
        )
    assert modelo == "openai/gpt-oss-20b" and "ya no está" in aviso
    assert igual == "openai/gpt-oss-20b" and sin_aviso == ""


async def test_si_la_nube_rechaza_el_modelo_lo_dice_y_sigue_con_atajos(config, plataforma):
    from pipecat.frames.frames import ErrorFrame, LLMContextFrame
    from pipecat.processors.frame_processor import FrameDirection

    from jarvis.atajos import CEREBRO_RECHAZADO

    class IAInservible:
        is_usable = False

    registro, _ = crear_registro(config, plataforma)
    atajos = ProcesadorAtajos(registro)
    abajo, _ = await run_test(
        atajos,
        frames_to_send=[ErrorFrame(error="404 model does not exist", processor=IAInservible())],
        frames_to_send_direction=FrameDirection.UPSTREAM,
    )
    assert any(isinstance(f, TTSSpeakFrame) and f.text == CEREBRO_RECHAZADO for f in abajo)
    # Lo siguiente que no es atajo ya no va a la IA muerta: recibe una explicación.
    abajo, _ = await run_test(atajos, frames_to_send=[turno("¿Qué opinas del oro?")])
    assert not any(isinstance(f, LLMContextFrame) for f in abajo)
    assert any(isinstance(f, TTSSpeakFrame) for f in abajo)
