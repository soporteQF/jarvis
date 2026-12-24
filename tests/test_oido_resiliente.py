"""El oído no se queda sordo: cambia de modelo con el cupo agotado, usa Whisper local sin internet y avisa
cuando no salió nada, en vez de dejar a Jarvis "pensando" en silencio."""

import json

import numpy as np
from aiohttp import web
from pipecat.frames.frames import ErrorFrame, TranscriptionFrame, TTSSpeakFrame
from pipecat.transcriptions.language import Language

from jarvis.voz.oido import NO_TE_OI, SORDO, OidoResiliente


class GroqFalso:
    def __init__(self, guion):
        self.guion = list(guion)
        self.modelos = []

    async def __aenter__(self):
        app = web.Application()
        app.router.add_post("/v1/audio/transcriptions", self._transcribir)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        sitio = web.TCPSite(self._runner, "127.0.0.1", 0)
        await sitio.start()
        self.url = f"http://127.0.0.1:{sitio._server.sockets[0].getsockname()[1]}/v1"
        return self

    async def __aexit__(self, *exc):
        await self._runner.cleanup()

    async def _transcribir(self, pedido):
        datos = await pedido.post()
        self.modelos.append(datos["model"])
        paso = self.guion.pop(0) if self.guion else "Abre Spotify."
        if paso == "429":
            return web.json_response({"error": {"message": "Rate limit reached on requests per day (RPD). "
                                                "Please try again in 1h2m3s.", "code": "rate_limit_exceeded"}}, status=429)
        if paso == "500":
            return web.json_response({"error": {"message": "Internal Server Error"}}, status=500)
        return web.Response(text=json.dumps({"text": paso}), content_type="application/json")


class LocalFalso:
    def __init__(self, texto="Abre Spotify."):
        self.texto = texto
        self.usos = 0

    def transcribir(self, pcm):
        self.usos += 1
        return self.texto


def _voz(segundos=2.0):
    return (np.random.default_rng(0).normal(0, 3000, int(16000 * segundos))).astype(np.int16).tobytes()


async def _oir(url, local=None, segundos=2.0, veces=1):
    oido = OidoResiliente(api_key="gsk_falsa", base_url=url, modelos=["whisper-large-v3", "whisper-large-v3-turbo"],
                          local=local, settings=OidoResiliente.Settings(model="whisper-large-v3", language=Language.ES))
    salidas = []
    for _ in range(veces):
        salidas.append([f async for f in oido.run_stt(_voz(segundos))])
    return oido, salidas


async def test_cupo_agotado_pasa_al_otro_modelo():
    async with GroqFalso(["429"]) as groq:
        oido, [frames] = await _oir(groq.url)
    assert groq.modelos == ["whisper-large-v3", "whisper-large-v3-turbo"]
    assert [f.text for f in frames if isinstance(f, TranscriptionFrame)] == ["Abre Spotify."]


async def test_modelo_agotado_no_se_vuelve_a_pedir_hasta_que_vuelva_el_cupo():
    async with GroqFalso(["429"]) as groq:
        await _oir(groq.url, veces=3)
    assert groq.modelos.count("whisper-large-v3") == 1


async def test_sin_nube_transcribe_en_la_pc():
    local = LocalFalso()
    async with GroqFalso(["500"]) as groq:
        oido, [frames] = await _oir(groq.url, local=local)
    assert local.usos == 1 and oido.ultimo_origen == "local"
    assert [f.text for f in frames if isinstance(f, TranscriptionFrame)] == ["Abre Spotify."]


async def test_si_nada_funciona_lo_dice():
    async with GroqFalso(["500"]) as groq:
        _, [frames] = await _oir(groq.url, local=None)
    assert any(isinstance(f, ErrorFrame) for f in frames)
    assert [f.text for f in frames if isinstance(f, TTSSpeakFrame)] == [SORDO]


async def test_voz_sin_texto_pide_repetir_pero_el_ruido_corto_no():
    async with GroqFalso(["", "", ""]) as groq:
        _, [largo] = await _oir(groq.url, segundos=2.0)
        _, [corto] = await _oir(groq.url, segundos=0.5)
    assert [f.text for f in largo if isinstance(f, TTSSpeakFrame)] == [NO_TE_OI]
    assert not corto
