"""Rediseño: tarjetas visuales, mercado, tema y efectos, sonido de despertar, cinta del tema trading."""

import pytest
from aiohttp.test_utils import TestClient, TestServer

from jarvis.app.ajustes import poner
from jarvis.app.bus import HISTORIAL, Bus
from jarvis.app.servidor import Acciones, crear_app
from jarvis.config import Config
from jarvis.enrutador import interpretar
from jarvis.habilidades import mercado
from jarvis.habilidades.registro import Habilidad, Registro, Resultado
from jarvis.voz import sonidos


def _serie_falsa(precio=21487.25, previo=21308.5):
    puntos = [(1700000000 + i * 300, previo + i * 2.5) for i in range(60)]
    return {"precio": precio, "previo": previo, "puntos": puntos, "hora": 1700018000}


async def test_precio_trae_tarjeta_con_grafico_y_no_la_manda_a_la_ia(monkeypatch):
    async def serie(ticker, cliente=None):
        assert ticker == "MNQ=F"
        return _serie_falsa()

    monkeypatch.setattr(mercado, "serie", serie)
    registro = Registro()
    mercado.registrar(registro, Config())
    vistas = []
    registro.al_tarjeta = vistas.append
    r = await registro.ejecutar("precio", simbolo="el MNQ")
    assert r.ok and "MNQ está en 21 487.25" in r.texto and "sube 0.84" in r.texto
    t = vistas[0]
    assert t["tipo"] == "precio" and t["simbolo"] == "MNQ" and len(t["serie"]) == 60 and t["cambio_pct"] == 0.84
    assert "tarjeta" not in r.para_ia()  # el gráfico es para la ventana, no gasta tokens del cerebro


async def test_precio_de_algo_que_no_conoce():
    registro = Registro()
    mercado.registrar(registro, Config())
    r = await registro.ejecutar("precio", simbolo="acciones de mi tío")
    assert not r.ok and "MNQ" in r.texto


async def test_tarjeta_que_falla_al_dibujarse_no_rompe_la_respuesta():
    registro = Registro()

    async def algo():
        return Resultado("listo", datos={"tarjeta": {"tipo": "x"}})

    registro.agregar(Habilidad("algo", "prueba", algo, {}, []))

    def roto(_):
        raise RuntimeError("ventana cerrada")

    registro.al_tarjeta = roto
    r = await registro.ejecutar("algo")
    assert r.ok and r.texto == "listo"


@pytest.mark.parametrize("frase,simbolo", [
    ("cómo va el MNQ", "mnq"), ("precio del oro", "oro"), ("a cuánto está el bitcoin", "bitcoin"),
    ("gráfico del nasdaq", "nasdaq"), ("cómo va el MES", "mes"),
])
def test_frases_de_precio(frase, simbolo):
    pedido = interpretar(frase)
    assert pedido is not None and pedido.habilidad == "precio"
    assert pedido.argumentos["simbolo"].lower() == simbolo


def test_la_tarjeta_queda_en_el_historial_de_la_ventana():
    assert "tarjeta" in HISTORIAL
    bus = Bus()
    bus.publicar("tarjeta", tarjeta={"tipo": "clima", "temp": 22})
    assert any(e["tipo"] == "tarjeta" for e in list(bus.historial))


def test_tema_y_efectos_por_defecto_y_validados(tmp_path):
    c = Config()
    assert c.ventana.tema == "noche" and c.ventana.efectos == "alto" and c.ventana.sin_marco and c.ventana.vidrio
    with pytest.raises(Exception):
        Config.model_validate({"ventana": {"tema": "arcoiris"}})
    with pytest.raises(Exception):
        Config.model_validate({"ventana": {"efectos": "ultra"}})
    texto = poner("usuario:\n  nombre: Ana\n", "ventana.efectos", "bajo")
    assert "ventana:" in texto and 'efectos: "bajo"' in texto


def test_sonidos_suaves_de_despertar_y_dormir():
    import numpy as np

    for pcm, largo in ((sonidos.DESPERTAR, 0.75), (sonidos.DORMIR, 0.6)):
        audio = np.frombuffer(pcm, dtype=np.int16).astype(float) / 32767
        assert len(audio) == int(sonidos.TASA * largo)
        assert np.abs(audio).max() < 0.25  # bajito
        assert abs(audio[0]) < 0.02 and abs(audio[-1]) < 0.01  # sin chasquido al empezar ni al terminar


async def test_cinta_del_tema_trading_y_ventana_en_el_estado(monkeypatch):
    llamadas = []

    async def serie(ticker, cliente=None):
        llamadas.append(ticker)
        return _serie_falsa(precio=100.0, previo=99.0)

    monkeypatch.setattr(mercado, "serie", serie)
    app = crear_app(Bus(), lambda: Config(), Acciones(), token="k")
    async with TestClient(TestServer(app, host="127.0.0.1")) as c:
        cab = {"X-Jarvis": "k"}
        d = await (await c.get("/api/mercado", headers=cab)).json()
        assert d["MNQ"] == {"precio": 100.0, "cambio_pct": 1.01} and "MES" in d
        await c.get("/api/mercado", headers=cab)
        assert llamadas == ["MNQ=F", "MES=F"]  # la segunda vez usa lo guardado
        estado = await (await c.get("/api/estado", headers=cab)).json()
        assert estado["ventana"]["tema"] == "noche"


@pytest.mark.parametrize("frase,codigo", [
    ("el código es A1B2C3", "A1B2C3"), ("código de la tele 4f9a2c", "4F9A2C"), ("el codigo es 4 F 9 A 2 C", "4F9A2C"),
])
def test_codigo_de_la_tele_por_el_chat_o_la_voz(frase, codigo):
    pedido = interpretar(frase)
    assert pedido is not None and pedido.habilidad == "codigo_tele" and pedido.argumentos["codigo"] == codigo


def test_codigo_sin_numeros_no_es_codigo_de_tele():
    pedido = interpretar("el código es hoy")
    assert pedido is None or pedido.habilidad != "codigo_tele"
