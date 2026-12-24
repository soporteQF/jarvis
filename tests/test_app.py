"""La ventana de Jarvis: ajustes, servidor local, bus de eventos, motor y actualizador."""

import asyncio
import os
import subprocess
import sys
import threading
from pathlib import Path

import numpy as np
import pytest
import yaml
from aiohttp.test_utils import TestClient, TestServer

from jarvis.app import ajustes
from jarvis.app.bus import Bus
from jarvis.app.servidor import Acciones, crear_app
from jarvis.config import Config, RAIZ

EJEMPLO = (RAIZ / "config" / "jarvis.example.yaml").read_text(encoding="utf-8")


# ------------------------------------------------------------------ ajustes
def test_poner_conserva_comentarios_y_cambia_el_valor():
    nuevo = ajustes.poner(EJEMPLO, "activacion.umbral", 0.6)
    linea = next(l for l in nuevo.splitlines() if l.strip().startswith("umbral:"))
    assert linea.startswith("  umbral: 0.6") and "#" in linea  # el comentario sigue
    assert yaml.safe_load(nuevo)["activacion"]["umbral"] == 0.6
    assert len(nuevo.splitlines()) == len(EJEMPLO.splitlines())


def test_poner_textos_raros_y_claves_nuevas():
    texto = ajustes.poner(EJEMPLO, "voz.edge_velocidad", "+15%")
    texto = ajustes.poner(texto, "usuario.tratamiento", 'jefe "Ana" # no es comentario')
    texto = ajustes.poner(texto, "manos", False)
    texto = ajustes.poner(texto, "seccion_nueva.dato", 3)
    datos = yaml.safe_load(texto)
    assert datos["voz"]["edge_velocidad"] == "+15%"
    assert datos["usuario"]["tratamiento"] == 'jefe "Ana" # no es comentario'
    assert datos["manos"] is False
    assert datos["seccion_nueva"]["dato"] == 3


def test_poner_clave_que_falta_dentro_de_su_seccion():
    texto = "usuario:\n  nombre: Ana\n\nvoz:\n  motor: edge\n"
    nuevo = ajustes.poner(texto, "usuario.ciudad", "Lima")
    assert yaml.safe_load(nuevo) == {"usuario": {"nombre": "Ana", "ciudad": "Lima"}, "voz": {"motor": "edge"}}


@pytest.fixture
def archivos(tmp_path, monkeypatch):
    cfg = tmp_path / "jarvis.yaml"
    env = tmp_path / ".env"
    cfg.write_text(EJEMPLO, encoding="utf-8")
    env.write_text("# llaves\nGROQ_API_KEY=\nGEMINI_API_KEY=vieja\n", encoding="utf-8")
    monkeypatch.setenv("JARVIS_CONFIG", str(cfg))
    monkeypatch.setenv("JARVIS_ENV", str(env))
    antes = {n: os.environ.get(n) for n in ajustes.NOMBRES_LLAVES}
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    yield cfg, env
    for n, v in antes.items():  # guardar_llave cambia os.environ: se deja como estaba
        if v is None:
            os.environ.pop(n, None)
        else:
            os.environ[n] = v


def test_guardar_valida_antes_de_escribir(archivos):
    cfg, _ = archivos
    config = ajustes.guardar({"cerebro.motor": "groq", "activacion.segundos_conversacion": 12})
    assert config.cerebro.motor == "groq"
    assert "motor: \"groq\"" in cfg.read_text(encoding="utf-8")
    antes = cfg.read_text(encoding="utf-8")
    with pytest.raises(Exception):
        ajustes.guardar({"activacion.umbral": 5})  # fuera de rango
    with pytest.raises(ValueError):
        ajustes.guardar({"habilidades.confirmar_riesgosas": False})  # no se cambia desde la ventana
    assert cfg.read_text(encoding="utf-8") == antes


def test_llaves_se_guardan_en_env_y_nunca_se_leen_de_vuelta(archivos):
    _, env = archivos
    ajustes.guardar_llave("GROQ_API_KEY", "  gsk_secreta  ")
    ajustes.guardar_llave("GEMINI_API_KEY", "")
    texto = env.read_text(encoding="utf-8")
    assert "GROQ_API_KEY=gsk_secreta" in texto and "GEMINI_API_KEY=\n" in texto
    assert os.environ["GROQ_API_KEY"] == "gsk_secreta"
    assert ajustes.llaves_guardadas()["GROQ_API_KEY"] is True
    with pytest.raises(ValueError):
        ajustes.guardar_llave("PATH", "x")
    with pytest.raises(ValueError):
        ajustes.guardar_llave("GROQ_API_KEY", "a\nOTRA=b")


# ------------------------------------------------------------------ bus
async def test_bus_entrega_eventos_publicados_desde_otro_hilo():
    bus = Bus()
    cola = bus.suscribir()
    oidos = []
    bus.al_publicar(oidos.append)
    hilo = threading.Thread(target=lambda: [bus.publicar("tu", texto="hola"), bus.publicar("nivel", mic=0.5),
                                            bus.publicar("estado", estado="pensando")])
    hilo.start()
    hilo.join()
    tipos = [(await asyncio.wait_for(cola.get(), 1))["tipo"] for _ in range(3)]
    assert tipos == ["tu", "nivel", "estado"]
    foto = bus.foto()
    assert [e["tipo"] for e in foto["historial"]] == ["tu"]
    assert foto["ultimo"]["estado"]["estado"] == "pensando" and "nivel" not in foto["ultimo"]
    assert len(oidos) == 3


# ------------------------------------------------------------------ servidor
@pytest.fixture
async def cliente(archivos, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_no_debe_salir")
    bus = Bus()
    ordenes = []
    reinicios = []
    acciones = Acciones(orden=lambda o, v: ordenes.append((o, v)), reiniciar=lambda: reinicios.append(1))
    app = crear_app(bus, lambda: Config(), acciones, token="clave123")
    async with TestClient(TestServer(app, host="127.0.0.1")) as c:
        c.bus, c.ordenes, c.reinicios = bus, ordenes, reinicios
        yield c


async def test_sin_clave_o_desde_otro_sitio_no_entra(cliente):
    assert (await cliente.get("/api/estado")).status == 403
    assert (await cliente.get("/api/estado?t=mala")).status == 403
    r = await cliente.get("/api/estado", headers={"X-Jarvis": "clave123", "Host": "malo.com"})
    assert r.status == 403
    assert (await cliente.get("/api/estado", headers={"X-Jarvis": "clave123"})).status == 200


async def test_sirve_la_interfaz(cliente):
    r = await cliente.get("/?t=clave123")
    html = await r.text()
    assert r.status == 200 and 'id="orbe"' in html and "/web/app.js" in html
    for archivo in ("app.js", "orbe.js", "app.css"):
        assert (await cliente.get(f"/web/{archivo}")).status == 200


async def test_ajustes_no_muestran_las_llaves(cliente):
    r = await cliente.get("/api/ajustes", headers={"X-Jarvis": "clave123"})
    texto = await r.text()
    assert "gsk_no_debe_salir" not in texto
    datos = await r.json()
    assert datos["llaves"]["GROQ_API_KEY"]["guardada"] is True
    assert datos["valores"]["activacion.umbral"] == 0.45


async def test_guardar_ajustes_y_reiniciar(cliente, archivos):
    cfg, env = archivos
    r = await cliente.post("/api/ajustes", headers={"X-Jarvis": "clave123"},
                           json={"cambios": {"voz.edge_voz": "es-PE-CamilaNeural"},
                                 "llaves": {"GEMINI_API_KEY": "nueva"}})
    assert (await r.json())["ok"] is True
    await asyncio.sleep(0.5)
    assert cliente.reinicios == [1]
    assert "es-PE-CamilaNeural" in cfg.read_text(encoding="utf-8")
    assert "GEMINI_API_KEY=nueva" in env.read_text(encoding="utf-8")
    r = await cliente.post("/api/ajustes", headers={"X-Jarvis": "clave123"},
                           json={"cambios": {"activacion.umbral": 9}})
    assert r.status == 400


async def test_audio_de_lo_que_oyo(cliente):
    info = cliente.bus.grabaciones.guardar(np.zeros(1600, np.int16).tobytes(), 16000)
    r = await cliente.get(f"/api/audio/{info['id']}?t=clave123")
    assert r.status == 200 and r.content_type == "audio/wav"
    assert (await cliente.get("/api/audio/999?t=clave123")).status == 404
    assert (await cliente.get(f"/api/audio/{info['id']}")).status == 403
    assert "microfonos" in await (await cliente.get("/api/microfonos?t=clave123")).json()


def test_elegir_microfono(archivos):
    cfg, _ = archivos
    assert ajustes.guardar({"audio.microfono": 3}).audio.microfono == 3
    assert ajustes.guardar({"audio.microfono": None}).audio.microfono is None


async def test_websocket_en_vivo(cliente):
    cliente.bus.publicar("jarvis", texto="Buenas tardes")
    async with cliente.ws_connect("/ws?t=clave123") as ws:
        foto = await ws.receive_json(timeout=2)
        assert foto["tipo"] == "foto" and foto["historial"][0]["texto"] == "Buenas tardes"
        cliente.bus.publicar("estado", estado="escuchando")
        assert (await ws.receive_json(timeout=2))["estado"] == "escuchando"
        await ws.send_json({"tipo": "texto", "valor": "abre spotify"})
        await ws.send_json({"tipo": "silenciar", "valor": True})
        await ws.send_json({"tipo": "borrar_todo"})  # se ignora
        await asyncio.sleep(0.2)
    assert cliente.ordenes == [("texto", "abre spotify"), ("silenciar", True)]


# ------------------------------------------------------------------ motor
def test_motor_arranca_reinicia_y_sale(archivos):
    from jarvis.app.programa import Motor

    vueltas = []

    async def correr_falso(config, consola, controles):
        vueltas.append(config.cerebro.motor)
        consola.estado(__import__("jarvis.voz.compuerta", fromlist=["Estado"]).Estado.ESCUCHANDO)
        while True:
            orden, _ = await controles.cola.get()
            if orden == "detener":
                return

    bus = Bus()
    motor = Motor(bus, None, correr=correr_falso)
    motor.arrancar()
    assert motor.url.startswith("http://127.0.0.1:")
    _esperar(lambda: vueltas == ["ollama"])
    ajustes.guardar({"cerebro.motor": "gemini"})
    motor.reiniciar()
    _esperar(lambda: vueltas == ["ollama", "gemini"])
    assert bus.ultimo["estado"]["estado"] == "escuchando"
    motor.salir()
    motor.hilo.join(5)
    assert not motor.hilo.is_alive()


def test_motor_avisa_si_la_voz_se_cae(archivos):
    from jarvis.app.programa import Motor

    async def correr_roto(config, consola, controles):
        raise RuntimeError("no hay micrófono")

    bus = Bus()
    motor = Motor(bus, None, correr=correr_roto)
    motor.arrancar()
    _esperar(lambda: bus.ultimo.get("motor", {}).get("estado") == "caido")
    assert any("no hay micrófono" in e.get("texto", "") for e in bus.historial)
    motor.salir()
    motor.hilo.join(5)


def _esperar(condicion, segundos=5.0):
    import time

    fin = time.time() + segundos
    while time.time() < fin:
        if condicion():
            return
        time.sleep(0.05)
    raise AssertionError("no pasó a tiempo")


# ------------------------------------------------------------------ actualizador
def _git(carpeta, *args):
    subprocess.run(["git", "-C", str(carpeta), *args], check=True, capture_output=True)


@pytest.mark.skipif(not __import__("shutil").which("git"), reason="sin git")
def test_actualizador_con_git(tmp_path):
    from jarvis.app import actualizar

    origen = tmp_path / "origen.git"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(origen)], check=True, capture_output=True)
    autor = tmp_path / "autor"
    subprocess.run(["git", "clone", str(origen), str(autor)], check=True, capture_output=True)
    for c in (("config", "user.email", "a@b.c"), ("config", "user.name", "Prueba")):
        _git(autor, *c)
    (autor / "a.txt").write_text("1")
    _git(autor, "add", ".")
    _git(autor, "commit", "-m", "Primera versión")
    _git(autor, "push", "origin", "HEAD:main")
    jarvis = tmp_path / "jarvis"
    subprocess.run(["git", "clone", str(origen), str(jarvis)], check=True, capture_output=True)
    (jarvis / ".env").write_text("GROQ_API_KEY=mia")  # no está en git: no se toca

    assert actualizar.buscar(jarvis).disponible is False
    (autor / "a.txt").write_text("2")
    _git(autor, "commit", "-am", "Ventana nueva")
    _git(autor, "push", "origin", "HEAD:main")

    novedades = actualizar.buscar(jarvis)
    assert novedades.disponible and novedades.cantidad == 1 and novedades.cambios == ["Ventana nueva"]
    mensajes = []
    assert actualizar.bajar(jarvis, avisar=mensajes.append)
    assert (jarvis / "a.txt").read_text() == "2"
    assert (jarvis / ".env").read_text() == "GROQ_API_KEY=mia"


def test_actualizador_sin_git_explica_que_hacer(tmp_path):
    from jarvis.app import actualizar

    n = actualizar.buscar(tmp_path)
    assert not n.disponible and "instalar.bat" in n.motivo


# ------------------------------------------------------------------ niveles e icono
def test_niveles_de_audio():
    from jarvis.niveles import nivel

    assert nivel(np.zeros(320, np.int16).tobytes()) == 0.0
    fuerte = (np.sin(np.linspace(0, 60, 320)) * 20000).astype(np.int16).tobytes()
    suave = (np.sin(np.linspace(0, 60, 320)) * 300).astype(np.int16).tobytes()
    assert nivel(fuerte) > 0.8 > nivel(suave) > 0.0


def test_icono(tmp_path):
    from jarvis.app.icono import COLORES, dibujar, guardar_ico

    img = dibujar(COLORES["pensando"], 64)
    assert img.size == (64, 64) and img.getpixel((32, 32))[3] > 200
    assert guardar_ico(tmp_path / "j.ico").stat().st_size > 1000


# ------------------------------------------------------------------ Windows
@pytest.mark.skipif(sys.platform != "win32", reason="solo Windows")
def test_arrancar_con_windows(tmp_path, monkeypatch):
    from jarvis.app import autoarranque
    from jarvis.app.icono import guardar_ico

    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert not autoarranque.activado()
    autoarranque.activar(guardar_ico(tmp_path / "j.ico"))
    assert autoarranque.activado() and autoarranque.acceso().stat().st_size > 100
    autoarranque.desactivar()
    assert not autoarranque.activado()


# ------------------------------------------------------------------ memoria en la ventana
@pytest.fixture
async def cliente_memoria(tmp_path):
    from jarvis.memoria import Memoria

    memoria = Memoria(tmp_path / "m.db")
    bus = Bus()
    memoria.al_cambiar(lambda a, r: bus.publicar("memoria", accion=a, texto=r.texto if r else None))
    app = crear_app(bus, lambda: Config(), Acciones(memoria=lambda: memoria), token="k")
    async with TestClient(TestServer(app, host="127.0.0.1")) as c:
        c.memoria, c.bus = memoria, bus
        yield c


async def test_ver_agregar_editar_y_olvidar_desde_la_ventana(cliente_memoria):
    c = cliente_memoria
    h = {"X-Jarvis": "k"}
    r = await c.post("/api/memoria", headers=h, json={"texto": "Su perro se llama Rocky", "tipo": "persona"})
    nuevo = await r.json()
    assert r.status == 200 and nuevo["tipo"] == "persona"
    r = await c.put(f"/api/memoria/{nuevo['id']}", headers=h, json={"texto": "Su perro se llama Rocky y es un labrador"})
    assert (await r.json())["texto"].endswith("labrador")
    c.memoria.anotar("tu", "hola")
    datos = await (await c.get("/api/memoria", headers=h)).json()
    assert len(datos["recuerdos"]) == 1 and datos["historial"][0]["texto"] == "hola" and "persona" in datos["tipos"]
    r = await c.post("/api/memoria", headers=h, json={"texto": "Mi contraseña es 1234"})
    assert r.status == 400 and "contraseñas" in await r.text()
    assert (await c.delete(f"/api/memoria/{nuevo['id']}", headers=h)).status == 200
    assert (await c.delete(f"/api/memoria/{nuevo['id']}", headers=h)).status == 404
    assert c.bus.ultimo["memoria"]["accion"] == "olvidar"


async def test_borrar_todo_pide_confirmar(cliente_memoria):
    c = cliente_memoria
    h = {"X-Jarvis": "k"}
    c.memoria.recordar("Le gusta el ceviche", "gusto")
    assert (await c.post("/api/memoria/borrar/recuerdos", headers=h, json={})).status == 400
    assert c.memoria.listar()
    r = await c.post("/api/memoria/borrar/recuerdos", headers=h, json={"confirmar": True})
    assert (await r.json())["borrados"] == 1 and not c.memoria.listar()
    assert (await c.get("/api/memoria")).status == 403  # sin clave, nada


# ------------------------------------------------------------------ casa en la ventana
async def test_panel_casa(tmp_path):
    from test_casa import FocoFalso

    from jarvis.casa import wiz
    from jarvis.casa.hogar import Hogar

    bucle = asyncio.get_running_loop()
    t, foco = await bucle.create_datagram_endpoint(lambda: FocoFalso("a8bb50000009", 5), local_addr=("127.0.0.1", 0))

    async def sin_teles():
        return []

    casa = Hogar(tmp_path / "casa.json", cliente_wiz=wiz.Wiz(destinos=[("127.0.0.1", t.get_extra_info("sockname")[1])],
                                                             espera=0.3), buscar_teles=sin_teles)
    bus = Bus()
    casa.oyentes.append(lambda: bus.publicar("casa"))
    app = crear_app(bus, lambda: Config(), Acciones(casa=lambda: casa), token="k")
    h = {"X-Jarvis": "k"}
    try:
        async with TestClient(TestServer(app, host="127.0.0.1")) as c:
            d = await (await c.post("/api/casa/buscar", headers=h, json={})).json()
            assert d["focos"][0]["mac"] == "a8bb50000009" and d["cuartos"] == ["Casa"]
            r = await c.post("/api/casa/luces", headers=h, json={"accion": "prender", "donde": "casa", "color": "verde"})
            assert (await r.json())["ok"] and foco.estado["g"] == 255
            await c.put("/api/casa/foco/a8bb50000009", headers=h, json={"cuarto": "Estudio", "nombre": "Escritorio"})
            d = await (await c.get("/api/casa", headers=h)).json()
            assert d["cuartos"] == ["Estudio"] and d["focos"][0]["nombre"] == "Escritorio"
            r = await c.post("/api/casa/luces", headers=h, json={"accion": "prender", "color": "transparente"})
            assert r.status == 400 and "color" in (await r.json())["texto"]
            r = await c.post("/api/casa/tele", headers=h, json={"accion": "prender"})
            assert r.status == 400  # no hay tele
            assert bus.ultimo.get("casa")
            assert (await c.get("/api/casa")).status == 403
    finally:
        t.close()
