from pipecat.frames.frames import LLMContextFrame, TTSSpeakFrame
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.tests.utils import run_test

from jarvis.atajos import ProcesadorAtajos, recortar_historial
from jarvis.habilidades.fabrica import crear_registro


def turno(texto: str) -> LLMContextFrame:
    return LLMContextFrame(context=LLMContext(messages=[{"role": "user", "content": texto}]))


async def test_atajo_responde_sin_la_ia(config, plataforma):
    registro, _ = crear_registro(config, plataforma)
    abajo, _ = await run_test(
        ProcesadorAtajos(registro),
        frames_to_send=[turno("Hey Jarvis, abre Spotify")],
        expected_down_frames=[TTSSpeakFrame],
    )
    assert abajo[0].text == "Abriendo Spotify."
    assert ("abrir_app", "Spotify") in plataforma.acciones


async def test_lo_demas_pasa_a_la_ia(config, plataforma):
    registro, _ = crear_registro(config, plataforma)
    await run_test(
        ProcesadorAtajos(registro),
        frames_to_send=[turno("¿Qué opinas del oro esta semana?")],
        expected_down_frames=[LLMContextFrame],
    )


async def test_confirmacion_de_apagado(config, plataforma):
    registro, _ = crear_registro(config, plataforma)
    abajo, _ = await run_test(
        ProcesadorAtajos(registro),
        frames_to_send=[turno("Apaga la computadora"), turno("Sí, hazlo")],
        expected_down_frames=[TTSSpeakFrame, TTSSpeakFrame],
    )
    assert "Seguro" in abajo[0].text
    assert ("apagar", 30) in plataforma.acciones


async def test_un_no_cancela(config, plataforma):
    registro, _ = crear_registro(config, plataforma)
    await run_test(
        ProcesadorAtajos(registro),
        frames_to_send=[turno("Apaga la computadora"), turno("no, mejor no")],
        expected_down_frames=[TTSSpeakFrame, TTSSpeakFrame],
    )
    assert not any(a[0] == "apagar" for a in plataforma.acciones)


def test_recortar_historial_empieza_en_usuario():
    mensajes = []
    for i in range(10):
        mensajes += [{"role": "user", "content": f"u{i}"}, {"role": "assistant", "content": f"a{i}"}]
    contexto = LLMContext(messages=mensajes)
    recortar_historial(contexto, 5)
    restantes = contexto.get_messages()
    assert restantes[0]["role"] == "user" and len(restantes) <= 5
