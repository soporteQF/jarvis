"""Manejar apps, Claude Code y escribirle a Claude (con la plataforma simulada)."""

from pathlib import Path

from pipecat.frames.frames import TTSSpeakFrame
from pipecat.tests.utils import run_test
from test_atajos import turno

from jarvis.atajos import ProcesadorAtajos
from jarvis.enrutador import interpretar
from jarvis.habilidades.fabrica import crear_registro
from jarvis.plataforma.manos_windows import combo_a_sendkeys


def test_atajos_de_teclado():
    assert combo_a_sendkeys("ctrl+s") == "{Ctrl}s"
    assert combo_a_sendkeys("Ctrl + Shift + T") == "{Ctrl}{Shift}t"
    assert combo_a_sendkeys("win+d") == "{Win}d"
    assert combo_a_sendkeys("enter") == "{Enter}"
    assert combo_a_sendkeys("alt+f4") == "{Alt}{F4}"


async def test_manos_ver_clic_y_escribir(config, plataforma):
    registro, _ = crear_registro(config, plataforma)
    r = await registro.ejecutar("ver_pantalla")
    assert "Bloc de notas" in r.texto and r.datos["elementos"][0].startswith("[1] campo")
    assert (await registro.ejecutar("hacer_clic", elemento="1")).ok
    assert (await registro.ejecutar("escribir_texto", texto="hola Jarvis", enter=False)).ok
    assert (await registro.ejecutar("presionar_teclas", teclas="ctrl+s")).ok
    assert ("escribir", "hola Jarvis", False) in plataforma.acciones
    assert ("teclas", "ctrl+s") in plataforma.acciones
    assert not (await registro.ejecutar("hacer_clic", elemento="algo que no existe")).ok


async def test_comando_de_powershell_pide_si(config, plataforma):
    registro, _ = crear_registro(config, plataforma)
    r = await registro.ejecutar("ejecutar_comando", comando="Get-Date", para_que="ver la fecha")
    assert r.confirmar is not None and not any(a[0] == "powershell" for a in plataforma.acciones)
    assert (await r.confirmar()).ok and ("powershell", "Get-Date") in plataforma.acciones


def _repos(tmp_path: Path):
    for nombre in ("atlas", "nebulaapp", "mi-minero"):
        (tmp_path / "GitHub" / nombre / ".git").mkdir(parents=True)
    (tmp_path / "GitHub" / "notas").mkdir()
    return [str(tmp_path / "GitHub")]


async def test_abrir_proyecto_en_vs_code(config, plataforma, tmp_path):
    config.codigo.carpetas = _repos(tmp_path)
    registro, _ = crear_registro(config, plataforma)
    i = interpretar("Abre el proyecto Atlas")
    assert i.habilidad == "abrir_proyecto"
    r = await registro.ejecutar(i.habilidad, **i.argumentos)
    assert r.ok and ("abrir_con", "code", str(tmp_path / "GitHub" / "atlas")) in plataforma.acciones
    r = await registro.ejecutar("abrir_proyecto", proyecto="minero de estrategias")
    assert r.ok


async def test_claude_code_solo_con_tu_si(config, plataforma, tmp_path):
    config.codigo.carpetas = _repos(tmp_path)
    registro, _ = crear_registro(config, plataforma)
    r = await registro.ejecutar("trabajar_en_codigo", proyecto="nebu la", tarea="arregla el login")
    assert "plan" in r.texto and r.confirmar is not None
    assert not any(a[0] == "terminal" for a in plataforma.acciones)
    hecho = await r.confirmar()
    assert hecho.ok
    carpeta = str(tmp_path / "GitHub" / "nebulaapp")
    assert ("terminal", carpeta, ("claude", "arregla el login")) in plataforma.acciones


async def test_claude_code_en_conversacion_y_un_no_lo_cancela(config, plataforma, tmp_path):
    config.codigo.carpetas = _repos(tmp_path)
    registro, _ = crear_registro(config, plataforma)
    r = await registro.ejecutar("trabajar_en_codigo", proyecto="atlas", tarea="agrega pruebas")
    registro.pendiente = r.confirmar  # como si la IA lo hubiera pedido
    abajo, _ = await run_test(
        ProcesadorAtajos(registro), frames_to_send=[turno("no, mejor no")], expected_down_frames=[TTSSpeakFrame]
    )
    assert "no lo hago" in abajo[0].text and not any(a[0] == "terminal" for a in plataforma.acciones)


async def test_escribir_a_claude(config, plataforma, monkeypatch):
    import asyncio

    async def sin_espera(_):
        return None

    monkeypatch.setattr(asyncio, "sleep", sin_espera)
    registro, _ = crear_registro(config, plataforma)
    r = await registro.ejecutar("escribir_a_claude", mensaje="Hola, revisa el minero")
    assert r.ok and ("url", "https://claude.ai/messages") in plataforma.acciones
    assert ("escribir", "Hola, revisa el minero", False) in plataforma.acciones  # escrito, no enviado


def test_tiempos():
    import asyncio

    from pipecat.frames.frames import (
        BotStartedSpeakingFrame,
        LLMTextFrame,
        TranscriptionFrame,
        UserStoppedSpeakingFrame,
        VADUserStoppedSpeakingFrame,
    )
    from pipecat.observers.base_observer import FramePushed
    from pipecat.processors.frame_processor import FrameDirection

    from jarvis.tiempos import ObservadorTiempos

    t = [0.0]
    vistos = []
    obs = ObservadorTiempos(vistos.append, reloj=lambda: t[0])

    async def correr():
        for momento, f in [
            (0.0, VADUserStoppedSpeakingFrame()), (0.4, TranscriptionFrame("hola", "", "")),
            (0.7, UserStoppedSpeakingFrame()), (1.2, LLMTextFrame("Hola")), (1.6, BotStartedSpeakingFrame()),
        ]:
            t[0] = momento
            await obs.on_push_frame(FramePushed(source=None, destination=None, frame=f,
                                                direction=FrameDirection.DOWNSTREAM, timestamp=0))

    asyncio.run(correr())
    assert vistos and round(vistos[0]["total"], 1) == 1.6
    assert round(vistos[0]["oído"], 1) == 0.4 and round(vistos[0]["cerebro"], 1) == 0.5
