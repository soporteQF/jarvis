"""Servidor falso compatible con OpenAI, para probar la conversación sin IA real.

- Si el último mensaje es el resultado de una herramienta: responde con texto.
- Si le piden Spotify: pide la herramienta abrir_app.
- Si no: saluda.
"""

from __future__ import annotations

import json

from aiohttp import web


class LLMFalso:
    def __init__(self, guion: list | None = None):
        # guion: lo que hace en cada pedido, en orden (cuando se acaba, responde normal):
        #   "vacio" | "colgado" | "429_diario" | "429_minuto" | "404" | ("texto", "...")
        self.guion = list(guion or [])
        self.pedidos: list[dict] = []
        self._runner = None
        self.url = ""

    async def __aenter__(self):
        app = web.Application()
        app.router.add_post("/v1/chat/completions", self._responder)
        app.router.add_get("/v1/models", self._modelos)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        sitio = web.TCPSite(self._runner, "127.0.0.1", 0)
        await sitio.start()
        puerto = sitio._server.sockets[0].getsockname()[1]
        self.url = f"http://127.0.0.1:{puerto}/v1"
        return self

    async def __aexit__(self, *exc):
        await self._runner.cleanup()

    async def _modelos(self, pedido: web.Request) -> web.Response:
        return web.json_response({"data": [{"id": "openai/gpt-oss-20b"}, {"id": "whisper-large-v3"}]})

    @staticmethod
    def _trozo(delta: dict, fin: str | None = None) -> bytes:
        datos = {
            "id": "x", "object": "chat.completion.chunk", "created": 0, "model": "falso",
            "choices": [{"index": 0, "delta": delta, "finish_reason": fin}],
        }
        return f"data: {json.dumps(datos)}\n\n".encode()

    async def _responder(self, pedido: web.Request) -> web.StreamResponse:
        import asyncio

        cuerpo = await pedido.json()
        self.pedidos.append(cuerpo)
        mensajes = cuerpo["messages"]
        paso = self.guion.pop(0) if self.guion else None
        if paso == "429_diario":
            return web.json_response({"error": {"message": f"Rate limit reached for model `{cuerpo['model']}` on "
                                                "requests per day (RPD): Limit 100, Used 100, Requested 1. "
                                                "Please try again in 2h13m5.2s.", "type": "requests", "code": "rate_limit_exceeded"}},
                                     status=429)
        if paso == "429_minuto":
            return web.json_response({"error": {"message": "Rate limit reached on requests per minute (RPM): Limit 10. "
                                                "Please try again in 20s.", "code": "rate_limit_exceeded"}}, status=429)
        if paso == "404":
            return web.json_response({"error": {"message": f"The model `{cuerpo['model']}` does not exist",
                                                "code": "model_not_found"}}, status=404)
        if paso == "colgado":
            await asyncio.sleep(30)
        r0 = None
        if paso == "vacio" or isinstance(paso, tuple):
            r0 = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
            await r0.prepare(pedido)
            if isinstance(paso, tuple):
                await r0.write(self._trozo({"role": "assistant", "content": paso[1]}))
            await r0.write(self._trozo({}, "stop"))
            await r0.write(b"data: [DONE]\n\n")
            await r0.write_eof()
            return r0
        r = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
        await r.prepare(pedido)
        ultimo = mensajes[-1]
        if ultimo["role"] == "tool":
            resultado = json.loads(ultimo["content"])
            partes = [resultado["pregunta"]] if "pregunta" in resultado else ["Listo, ", resultado.get("resultado", "hecho").lower()]
            for parte in partes:
                await r.write(self._trozo({"content": parte}))
            await r.write(self._trozo({}, "stop"))
        elif "recuerda que" in str(ultimo.get("content", "")).lower():
            dato = str(ultimo["content"]).lower().split("recuerda que", 1)[1].strip(" .")
            await r.write(self._trozo({"role": "assistant", "tool_calls": [{
                "index": 0, "id": "llamada_3", "type": "function",
                "function": {"name": "recordar", "arguments": json.dumps({"texto": dato, "tipo": "persona"})}}]}))
            await r.write(self._trozo({}, "tool_calls"))
        elif "powershell" in str(ultimo.get("content", "")).lower():
            await r.write(self._trozo({"role": "assistant", "tool_calls": [{
                "index": 0, "id": "llamada_2", "type": "function",
                "function": {"name": "ejecutar_comando",
                             "arguments": '{"comando": "Get-Date", "para_que": "ver la fecha"}'}}]}))
            await r.write(self._trozo({}, "tool_calls"))
        elif "spotify" in str(ultimo.get("content", "")).lower():
            await r.write(self._trozo({"role": "assistant", "tool_calls": [{
                "index": 0, "id": "llamada_1", "type": "function",
                "function": {"name": "abrir_app", "arguments": ""}}]}))
            await r.write(self._trozo({"tool_calls": [{"index": 0, "function": {"arguments": '{"nombre": "Spotify"}'}}]}))
            await r.write(self._trozo({}, "tool_calls"))
        else:
            await r.write(self._trozo({"role": "assistant", "content": "Hola Ana, "}))
            await r.write(self._trozo({"content": "¿en qué te ayudo?"}))
            await r.write(self._trozo({}, "stop"))
        await r.write(b"data: [DONE]\n\n")
        await r.write_eof()
        return r
