"""Servidor local de la ventana: sirve la interfaz y habla con el motor por WebSocket.

Solo escucha en 127.0.0.1 y cada pedido necesita la clave de esta sesión, así que
ninguna página web ni otra PC puede tocar a Jarvis ni leer tus llaves.
"""

from __future__ import annotations

import asyncio
import secrets
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aiohttp import WSMsgType, web
from loguru import logger

from ..config import Config
from . import ajustes
from .bus import Bus

WEB = Path(__file__).parent / "web"
VERSION = "2.0"
CLAVE = web.AppKey("token", str)


@dataclass
class Acciones:
    """Lo que la ventana le puede pedir al programa. Cada una es opcional."""

    orden: Callable[[str, Any], None] | None = None  # texto, despertar, silenciar, callar
    reiniciar: Callable[[], None] | None = None
    actualizar: Callable[[], Any] | None = None
    buscar_actualizacion: Callable[[], Any] | None = None
    autoarranque: Callable[[bool | None], bool] | None = None
    abrir_registros: Callable[[], None] | None = None
    mostrar: Callable[[], None] | None = None
    memoria: Callable[[], Any] | None = None  # devuelve la Memoria (o None si está apagada)
    casa: Callable[[], Any] | None = None  # devuelve el Hogar (focos y tele)
    extra: dict[str, Any] = field(default_factory=dict)


def crear_app(bus: Bus, config_actual: Callable[[], Config], acciones: Acciones, token: str | None = None) -> web.Application:
    token = token or secrets.token_urlsafe(24)

    @web.middleware
    async def seguridad(request: web.Request, handler):
        host = (request.host or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost"):
            raise web.HTTPForbidden(text="Solo desde esta PC")
        if request.path.startswith(("/api/", "/ws")):
            dado = request.headers.get("X-Jarvis") or request.query.get("t")
            if not dado or not secrets.compare_digest(dado, token):
                raise web.HTTPForbidden(text="Clave incorrecta")
        respuesta = await handler(request)
        respuesta.headers.setdefault("Cache-Control", "no-store")
        respuesta.headers.setdefault("X-Content-Type-Options", "nosniff")
        return respuesta

    app = web.Application(middlewares=[seguridad], client_max_size=64 * 1024)
    app[CLAVE] = token

    async def inicio(_):
        return web.FileResponse(WEB / "index.html")

    def resumen() -> dict[str, Any]:
        config = config_actual()
        return {
            "version": VERSION,
            "nombre": config.nombre,
            "usuario": config.usuario.tratamiento,
            "windows": sys.platform == "win32",
            "autoarranque": acciones.autoarranque(None) if acciones.autoarranque else False,
            "ventana": config.ventana.model_dump(),
        }

    async def api_estado(_):
        return web.json_response({**resumen(), **bus.foto()})

    async def api_ajustes(_):
        config = config_actual()
        return web.json_response({
            "campos": ajustes.CAMPOS,
            "valores": ajustes.valores(config),
            "llaves": {n: {"nombre": e, "guardada": g} for (n, e), g in
                       zip(ajustes.NOMBRES_LLAVES.items(), ajustes.llaves_guardadas().values())},
        })

    async def api_guardar(request: web.Request):
        datos = await request.json()
        try:
            await asyncio.to_thread(ajustes.guardar, dict(datos.get("cambios") or {}))
            for nombre, valor in (datos.get("llaves") or {}).items():
                if valor is not None:
                    await asyncio.to_thread(ajustes.guardar_llave, nombre, str(valor))
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": str(e)}, status=400)
        reiniciar = bool(datos.get("reiniciar", True))
        if reiniciar and acciones.reiniciar:
            asyncio.get_running_loop().call_later(0.3, acciones.reiniciar)
        return web.json_response({"ok": True, "reinicia": reiniciar and acciones.reiniciar is not None})

    async def api_autoarranque(request: web.Request):
        if not acciones.autoarranque:
            return web.json_response({"ok": False, "error": "Solo en Windows"}, status=400)
        activo = bool((await request.json()).get("activo"))
        try:
            estado = await asyncio.to_thread(acciones.autoarranque, activo)
        except Exception as e:  # noqa: BLE001
            return web.json_response({"ok": False, "error": str(e)}, status=400)
        return web.json_response({"ok": True, "activo": estado})

    async def api_buscar_actualizacion(_):
        if not acciones.buscar_actualizacion:
            return web.json_response({"disponible": False, "motivo": "No disponible"})
        n = await asyncio.to_thread(acciones.buscar_actualizacion)
        return web.json_response({"disponible": n.disponible, "cantidad": n.cantidad,
                                  "cambios": n.cambios, "motivo": n.motivo})

    async def api_actualizar(_):
        if not acciones.actualizar:
            return web.json_response({"ok": False}, status=400)
        asyncio.get_running_loop().run_in_executor(None, acciones.actualizar)
        return web.json_response({"ok": True})

    async def api_simple(request: web.Request):
        nombre = request.match_info["accion"]
        funcion = {"registros": acciones.abrir_registros, "mostrar": acciones.mostrar,
                   "reiniciar": acciones.reiniciar}.get(nombre)
        if funcion is None:
            raise web.HTTPNotFound()
        await asyncio.to_thread(funcion)
        return web.json_response({"ok": True})

    async def api_audio(request: web.Request):
        try:
            wav = bus.grabaciones.leer(int(request.match_info["id"]))
        except ValueError:
            wav = None
        if wav is None:
            raise web.HTTPNotFound()
        return web.Response(body=wav, content_type="audio/wav")

    async def api_microfonos(_):
        try:
            from ..doctor import microfonos

            lista = await asyncio.to_thread(microfonos)
        except Exception as e:  # noqa: BLE001
            return web.json_response({"microfonos": [], "error": str(e)})
        return web.json_response({"microfonos": [{"id": i, "nombre": n} for i, n, entradas, _ in lista if entradas]})

    cache_mercado: dict[str, Any] = {"t": 0.0, "datos": {}}

    async def api_diagnostico(_) -> web.Response:
        from ..diagnostico import abrir as abrir_diagnostico

        return web.json_response({"texto": abrir_diagnostico().texto()})

    async def api_mercado(_):
        """MNQ y MES para la cinta del tema trading (se guarda un minuto)."""
        import time as _t

        from ..habilidades.mercado import serie

        if _t.time() - cache_mercado["t"] > 60:
            datos = {}

            async def uno(corto: str, ticker: str) -> None:
                try:
                    d = await serie(ticker)
                    p, previo = float(d["precio"]), float(d["previo"] or d["precio"])
                    datos[corto] = {"precio": round(p, 2), "cambio_pct": round((p - previo) / previo * 100, 2)}
                except Exception as e:  # noqa: BLE001
                    logger.debug(f"Cinta {corto}: {e}")

            await asyncio.gather(uno("MNQ", "MNQ=F"), uno("MES", "MES=F"))
            if datos:  # si no hubo internet, lo intenta de nuevo en la próxima vuelta
                cache_mercado.update(t=_t.time(), datos=datos)
        return web.json_response(cache_mercado["datos"])

    async def api_navegadores(_):
        try:
            from ..plataforma import obtener

            lista = await asyncio.to_thread(lambda: obtener().navegadores())
        except Exception as e:  # noqa: BLE001
            return web.json_response({"navegadores": [], "error": str(e)})
        return web.json_response({"navegadores": [{"nombre": n.nombre, "predeterminado": n.predeterminado}
                                                  for n in lista]})

    def _memoria():
        m = acciones.memoria() if acciones.memoria else None
        if m is None:
            raise web.HTTPServiceUnavailable(text="La memoria está apagada")
        return m

    async def api_memoria(_):
        from ..memoria import TIPOS

        m = _memoria()
        recuerdos, historial = await asyncio.to_thread(lambda: ([r.para_ventana() for r in m.listar()], m.historial(7, 300)))
        return web.json_response({"recuerdos": recuerdos, "tipos": TIPOS, "historial": historial})

    async def _con_errores(funcion):
        from ..memoria import NoSeGuarda

        try:
            return await asyncio.to_thread(funcion)
        except NoSeGuarda as e:
            raise web.HTTPBadRequest(text=str(e)) from e
        except KeyError as e:
            raise web.HTTPNotFound() from e

    async def api_memoria_nuevo(request: web.Request):
        m, datos = _memoria(), await request.json()
        r = await _con_errores(lambda: m.recordar(str(datos.get("texto", "")), str(datos.get("tipo", "dato"))))
        return web.json_response(r.para_ventana())

    async def api_memoria_editar(request: web.Request):
        m, datos = _memoria(), await request.json()
        ident = int(request.match_info["id"])
        r = await _con_errores(lambda: m.editar(ident, str(datos.get("texto", "")), datos.get("tipo")))
        return web.json_response(r.para_ventana())

    async def api_memoria_borrar(request: web.Request):
        m = _memoria()
        r = await asyncio.to_thread(m.borrar, int(request.match_info["id"]))
        if r is None:
            raise web.HTTPNotFound()
        return web.json_response({"ok": True})

    async def api_memoria_todo(request: web.Request):
        m, datos = _memoria(), await request.json()
        if datos.get("confirmar") is not True:
            raise web.HTTPBadRequest(text="Falta confirmar")
        que = request.match_info["que"]
        if que == "recuerdos":
            n = await asyncio.to_thread(m.borrar_todo)
        elif que == "historial":
            n = await asyncio.to_thread(m.borrar_historial)
        else:
            raise web.HTTPNotFound()
        return web.json_response({"ok": True, "borrados": n})

    def _casa():
        h = acciones.casa() if acciones.casa else None
        if h is None:
            raise web.HTTPServiceUnavailable(text="La casa está apagada en Ajustes")
        return h

    async def api_casa(_):
        h = _casa()
        try:
            await asyncio.wait_for(h.refrescar(), 2)
        except TimeoutError:
            pass
        return web.json_response(h.resumen())

    async def api_casa_buscar(_):
        h = _casa()
        r = await h.buscar()
        return web.json_response({**r, **h.resumen()})

    async def api_casa_foco_ip(request: web.Request):
        h, d = _casa(), await request.json()
        texto, ok = await h.agregar_foco(str(d.get("ip") or ""))
        return web.json_response({"ok": ok, "texto": texto, **h.resumen()}, status=200 if ok else 400)

    def _entero(v):
        try:
            return int(v) if v not in (None, "") else None
        except (TypeError, ValueError):
            return None

    async def api_casa_luces(request: web.Request):
        h, d = _casa(), await request.json()
        texto, ok = await h.luces(str(d.get("accion", "prender")), d.get("donde") or None, _entero(d.get("brillo")),
                                  d.get("color") or None, d.get("escena") or None)
        return web.json_response({"ok": ok, "texto": texto, **h.resumen()}, status=200 if ok else 400)

    async def api_casa_foco(request: web.Request):
        h, d = _casa(), await request.json()
        try:
            h.renombrar(request.match_info["mac"], d.get("nombre"), d.get("cuarto"))
        except KeyError as e:
            raise web.HTTPNotFound() from e
        return web.json_response(h.resumen())

    async def api_casa_tele(request: web.Request):
        h, d = _casa(), await request.json()
        texto, ok = await h.tele_accion(str(d.get("accion", "")), d.get("app") or None, _entero(d.get("cantidad")))
        return web.json_response({"ok": ok, "texto": texto, **h.resumen()}, status=200 if ok else 400)

    async def api_casa_enlazar(request: web.Request):
        h, d = _casa(), await request.json()
        texto, ok = await h.emparejar(str(d.get("codigo") or "") or None)
        return web.json_response({"ok": ok, "texto": texto, **h.resumen()}, status=200 if ok else 400)

    async def api_casa_firetv(request: web.Request):
        h, d = _casa(), await request.json()
        texto, ok = await h.firetv_accion(str(d.get("accion", "")), d.get("app") or None, _entero(d.get("cantidad")))
        return web.json_response({"ok": ok, "texto": texto, **h.resumen()}, status=200 if ok else 400)

    async def api_casa_firetv_conectar(_):
        h = _casa()
        texto, ok = await h.conectar_firetv()
        return web.json_response({"ok": ok, "texto": texto, **h.resumen()}, status=200 if ok else 400)

    async def ws(request: web.Request):
        socket = web.WebSocketResponse(heartbeat=20, max_msg_size=16 * 1024)
        await socket.prepare(request)
        cola = bus.suscribir()
        await socket.send_json({"tipo": "foto", **resumen(), **bus.foto()})

        async def enviar():
            while True:
                evento = await cola.get()
                await socket.send_json(evento)

        tarea = asyncio.create_task(enviar())
        try:
            async for mensaje in socket:
                if mensaje.type != WSMsgType.TEXT:
                    continue
                try:
                    datos = mensaje.json()
                except ValueError:
                    continue
                tipo = datos.get("tipo")
                if tipo in ("texto", "despertar", "dormir", "silenciar", "callar", "alarma") and acciones.orden:
                    valor = datos.get("valor")
                    if tipo == "texto":
                        valor = str(valor or "")[:2000]
                    elif tipo == "alarma":
                        valor = "posponer" if valor == "posponer" else "apagar"
                    acciones.orden(tipo, valor)
        except Exception as e:  # noqa: BLE001
            logger.debug(f"WebSocket cerrado: {e}")
        finally:
            tarea.cancel()
            bus.desuscribir(cola)
        return socket

    app.router.add_get("/", inicio)
    app.router.add_static("/web/", WEB, show_index=False)
    app.router.add_get("/api/estado", api_estado)
    app.router.add_get("/api/ajustes", api_ajustes)
    app.router.add_post("/api/ajustes", api_guardar)
    app.router.add_post("/api/autoarranque", api_autoarranque)
    app.router.add_get("/api/actualizacion", api_buscar_actualizacion)
    app.router.add_post("/api/actualizar", api_actualizar)
    app.router.add_get("/api/casa", api_casa)
    app.router.add_post("/api/casa/buscar", api_casa_buscar)
    app.router.add_post("/api/casa/luces", api_casa_luces)
    app.router.add_post("/api/casa/firetv", api_casa_firetv)
    app.router.add_post("/api/casa/firetv/conectar", api_casa_firetv_conectar)
    app.router.add_put("/api/casa/foco/{mac}", api_casa_foco)
    app.router.add_post("/api/casa/foco_ip", api_casa_foco_ip)
    app.router.add_post("/api/casa/tele", api_casa_tele)
    app.router.add_post("/api/casa/tele/enlazar", api_casa_enlazar)
    app.router.add_get("/api/memoria", api_memoria)
    app.router.add_post("/api/memoria", api_memoria_nuevo)
    app.router.add_put("/api/memoria/{id:\\d+}", api_memoria_editar)
    app.router.add_delete("/api/memoria/{id:\\d+}", api_memoria_borrar)
    app.router.add_post("/api/memoria/borrar/{que}", api_memoria_todo)
    app.router.add_get("/api/audio/{id}", api_audio)
    app.router.add_get("/api/microfonos", api_microfonos)
    app.router.add_get("/api/navegadores", api_navegadores)
    app.router.add_get("/api/mercado", api_mercado)
    app.router.add_get("/api/diagnostico", api_diagnostico)
    app.router.add_post("/api/{accion}", api_simple)
    app.router.add_get("/ws", ws)
    return app


async def iniciar(app: web.Application, puerto: int = 0) -> tuple[web.AppRunner, str]:
    """Arranca el servidor en un puerto libre y devuelve la dirección con la clave."""
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    sitio = web.TCPSite(runner, "127.0.0.1", puerto)
    await sitio.start()
    puerto_real = sitio._server.sockets[0].getsockname()[1]  # noqa: SLF001
    return runner, f"http://127.0.0.1:{puerto_real}/?t={app[CLAVE]}"
