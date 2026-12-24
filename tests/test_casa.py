"""La casa con focos y tele de mentira: el mismo protocolo que los de verdad, pero en esta PC."""

import asyncio
import json

import pytest
from aiohttp import web

from jarvis.casa import tele as tv
from jarvis.casa import wiz
from jarvis.casa.hogar import Hogar


class FocoFalso(asyncio.DatagramProtocol):
    """Responde como un foco WiZ (getSystemConfig, getPilot, setPilot)."""

    def __init__(self, mac, cuarto, modulo="ESP01_SHRGB1C_31"):
        self.mac, self.cuarto, self.modulo = mac, cuarto, modulo
        self.estado = {"state": False, "dimming": 50, "temp": 2700}
        self.ordenes = []
        self.mudo = False

    def connection_made(self, transporte):
        self.transporte = transporte

    def datagram_received(self, data, addr):
        if self.mudo:
            return
        pedido = json.loads(data)
        metodo = pedido["method"]
        if metodo == "getSystemConfig":
            r = {"mac": self.mac, "moduleName": self.modulo, "roomId": self.cuarto, "homeId": 1}
        elif metodo == "getPilot":
            r = {"mac": self.mac, **self.estado}
        elif metodo == "setPilot":
            self.ordenes.append(pedido["params"])
            p = pedido["params"]
            if "r" in p:
                self.estado.pop("temp", None)
            self.estado.update(p)
            r = {"success": True}
        else:
            self.transporte.sendto(json.dumps({"error": {"code": -32601, "message": "Method not found"}}).encode(), addr)
            return
        self.transporte.sendto(json.dumps({"method": metodo, "result": r}).encode(), addr)


@pytest.fixture
async def focos():
    bucle = asyncio.get_running_loop()
    creados = []
    for mac, cuarto in (("a8bb50000001", 11), ("a8bb50000002", 11), ("a8bb50000003", 22)):
        t, p = await bucle.create_datagram_endpoint(lambda m=mac, c=cuarto: FocoFalso(m, c), local_addr=("127.0.0.1", 0))
        creados.append((t, p))
    destinos = [("127.0.0.1", t.get_extra_info("sockname")[1]) for t, _ in creados]
    yield wiz.Wiz(destinos=destinos, espera=0.3), [p for _, p in creados]
    for t, _ in creados:
        t.close()


async def sin_teles():
    return []


async def test_descubrir_focos(focos):
    cliente, falsos = focos
    hallados = await cliente.descubrir(segundos=0.6)
    assert sorted(f.mac for f in hallados) == ["a8bb50000001", "a8bb50000002", "a8bb50000003"]
    assert all(f.encendido is False and f.brillo == 50 for f in hallados)
    assert all(f.tiene_color for f in hallados)


def test_parametros_en_espanol():
    assert wiz.parametros("apagar") == {"state": False}
    assert wiz.parametros("prender", escena="modo cine")["sceneId"] == 18
    assert wiz.parametros("prender", escena="película")["sceneId"] == 18
    assert wiz.parametros("prender", color="rojo") == {"state": True, "r": 255, "g": 0, "b": 0}
    assert wiz.parametros("prender", color="blanco cálido")["temp"] == 2700
    assert wiz.parametros("prender", brillo=5)["dimming"] == 10
    with pytest.raises(ValueError):
        wiz.parametros("prender", color="transparente")


async def test_luces_por_cuarto_con_nombres(focos, tmp_path):
    cliente, falsos = focos
    casa = Hogar(tmp_path / "casa.json", cliente_wiz=cliente, buscar_teles=sin_teles)
    await casa.buscar()
    assert casa.cuartos() == ["Cuarto 1", "Cuarto 2"]
    casa.renombrar("a8bb50000001", cuarto="Sala")
    casa.renombrar("a8bb50000002", cuarto="Sala", nombre="Lámpara")
    casa.renombrar("a8bb50000003", cuarto="Dormitorio")
    texto, ok = await casa.luces("prender", "la sala")
    assert ok and texto == "Prendí las luces de Sala."
    assert falsos[0].estado["state"] and falsos[1].estado["state"] and not falsos[2].estado["state"]
    texto, ok = await casa.luces("prender", "dormitorio", escena="cine")
    assert ok and falsos[2].ordenes[-1]["sceneId"] == 18
    await casa.luces("prender", None, color="azul")
    assert all(f.estado.get("r") == 0 and f.estado.get("b") == 255 for f in falsos)
    await casa.luces("apagar", "lámpara")
    assert falsos[1].estado["state"] is False and falsos[0].estado["state"] is True
    texto, ok = await casa.luces("prender", "cocina")
    assert not ok and "Sala" in texto and "Dormitorio" in texto
    # Los nombres se guardan para la próxima vez
    otra = Hogar(tmp_path / "casa.json", cliente_wiz=cliente, buscar_teles=sin_teles)
    assert set(otra.cuartos()) == {"Sala", "Dormitorio"}
    assert otra.resumen()["focos"][1]["nombre"] == "Lámpara"


async def test_foco_que_no_responde(focos, tmp_path):
    cliente, falsos = focos
    casa = Hogar(tmp_path / "casa.json", cliente_wiz=cliente, buscar_teles=sin_teles)
    await casa.buscar()
    falsos[2].mudo = True
    texto, ok = await casa.luces("prender")
    assert ok and "no respondió" in texto


async def test_sin_focos_lo_explica(tmp_path):
    casa = Hogar(tmp_path / "casa.json", cliente_wiz=wiz.Wiz(destinos=[], espera=0.1), buscar_teles=sin_teles)
    texto, ok = await casa.luces("prender")
    assert not ok and "No encontré focos" in texto


# ------------------------------------------------------------------ tele
DESCRIPCION = """<?xml version="1.0"?>
<root xmlns="urn:schemas-upnp-org:device-1-0"><device>
<deviceType>urn:schemas-upnp-org:device:MediaRenderer:1</deviceType>
<friendlyName>Hisense 55A6</friendlyName><manufacturer>Hisense</manufacturer><modelName>55A6K</modelName>
</device></root>"""


async def test_buscar_tele_por_ssdp_y_detectar_google_tv():
    # Servidor de descripción + puertos de Google TV abiertos
    app = web.Application()

    async def descripcion(_):
        return web.Response(text=DESCRIPCION, headers={"Application-URL": f"http://127.0.0.1:{puerto}/apps/"})

    app.router.add_get("/dd.xml", descripcion)
    runner = web.AppRunner(app)
    await runner.setup()
    sitio = web.TCPSite(runner, "127.0.0.1", 0)
    await sitio.start()
    puerto = sitio._server.sockets[0].getsockname()[1]

    class Responde(asyncio.DatagramProtocol):
        def connection_made(self, t):
            self.t = t

        def datagram_received(self, data, addr):
            assert b"M-SEARCH" in data
            self.t.sendto(f"HTTP/1.1 200 OK\r\nLOCATION: http://127.0.0.1:{puerto}/dd.xml\r\nST: dial\r\n\r\n".encode(), addr)

    bucle = asyncio.get_running_loop()
    t_ssdp, _ = await bucle.create_datagram_endpoint(Responde, local_addr=("127.0.0.1", 0))
    servidor_google = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0)
    p_google = servidor_google.sockets[0].getsockname()[1]
    try:
        teles = await tv.buscar_teles(0.4, destino=("127.0.0.1", t_ssdp.get_extra_info("sockname")[1]))
        assert len(teles) == 1
        t = teles[0]
        assert t.nombre == "Hisense 55A6" and t.fabricante == "Hisense" and t.dial.endswith("/apps")
        await tv.detectar_sistema(t, {"googletv": p_google, "googletv_par": 1, "vidaa": 1})
        assert t.sistema == "googletv"
        t2 = tv.Tele(ip="127.0.0.1")
        await tv.detectar_sistema(t2, {"googletv": 1, "googletv_par": 1, "vidaa": p_google})
        assert t2.sistema == "vidaa"
    finally:
        t_ssdp.close()
        servidor_google.close()
        await runner.cleanup()


def test_despertar_arma_el_paquete_magico(monkeypatch):
    enviados = []

    class S:
        def __init__(self, *a):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def setsockopt(self, *a):
            pass

        def sendto(self, datos, destino):
            enviados.append((datos, destino))

    monkeypatch.setattr(tv.socket, "socket", S)
    assert tv.despertar("A8:BB:50:00:00:01")
    assert enviados[0][0] == b"\xff" * 6 + bytes.fromhex("a8bb50000001") * 16
    assert not tv.despertar("no-es-mac")


class RemotoFalso:
    """Se comporta como AndroidTVRemote."""

    def __init__(self, tele):
        self.teclas, self.apps, self.codigo = [], [], None
        self.is_on = False
        self.volume_info = {"level": 10, "max": 100}

    async def async_generate_cert_if_missing(self):
        return True

    async def async_start_pairing(self):
        pass

    async def async_finish_pairing(self, codigo):
        if codigo != "AB12CD":
            raise ValueError("código malo")
        self.codigo = codigo

    async def async_connect(self):
        pass

    def keep_reconnecting(self):
        pass

    def send_key_command(self, k):
        self.teclas.append(k)
        if k == "KEYCODE_POWER":
            self.is_on = not self.is_on

    def send_launch_app_command(self, app):
        self.apps.append(app)

    def disconnect(self):
        pass


async def test_tele_google_tv_enlazar_y_controlar(tmp_path):
    remotos = []

    def fabrica(t):
        remotos.append(RemotoFalso(t))
        return remotos[-1]

    casa = Hogar(tmp_path / "casa.json", cliente_wiz=wiz.Wiz(destinos=[], espera=0.1), buscar_teles=sin_teles,
                 fabrica_tv=fabrica)
    casa.tele = tv.Tele(ip="192.168.1.50", nombre="Hisense", sistema="googletv")
    texto, ok = await casa.tele_accion("prender")
    assert not ok and "enlazar" in texto.lower()
    assert (await casa.emparejar())[1]
    assert not (await casa.emparejar("zzzzzz"))[1]
    assert (await casa.emparejar("ab12cd"))[1] and casa.tele.emparejada
    assert await casa.tele_accion("prender") == ("Prendiendo la tele.", True)
    assert (await casa.tele_accion("prender"))[0] == "La tele ya está prendida."
    await casa.tele_accion("abrir", "Netflix")
    await casa.tele_accion("volumen", cantidad=13)
    r = remotos[-1]
    assert r.apps == ["com.netflix.ninja"]
    assert r.teclas.count("KEYCODE_VOLUME_UP") == 3
    assert (await casa.tele_accion("abrir", "Atari"))[1] is False


async def test_tele_vidaa_explica_lo_que_puede(tmp_path, monkeypatch):
    casa = Hogar(tmp_path / "casa.json", cliente_wiz=wiz.Wiz(destinos=[], espera=0.1), buscar_teles=sin_teles)
    casa.tele = tv.Tele(ip="192.168.1.60", sistema="vidaa", mac="a8:bb:50:00:00:99")
    monkeypatch.setattr(tv, "despertar", lambda mac: True)
    assert await casa.tele_accion("prender") == ("Prendiendo la tele.", True)
    texto, ok = await casa.tele_accion("subir")
    assert not ok and "VIDAA" in texto


async def test_habilidades_y_atajos_de_la_casa(focos, tmp_path, config):
    from jarvis.enrutador import interpretar
    from jarvis.habilidades import casa as habilidades
    from jarvis.habilidades.registro import Registro

    cliente, falsos = focos
    casa = Hogar(tmp_path / "casa.json", cliente_wiz=cliente, buscar_teles=sin_teles)
    registro = Registro()
    habilidades.registrar(registro, config, casa)
    i = interpretar("Jarvis, pon las luces en modo cine")
    r = await registro.ejecutar(i.habilidad, **i.argumentos)
    assert r.ok and all(f.estado.get("sceneId") == 18 for f in falsos)
    r = await registro.ejecutar("buscar_dispositivos")
    assert r.texto == "Encontré 3 focos."


async def test_agregar_foco_por_ip_cuando_no_aparece(focos, tmp_path, monkeypatch):
    cliente, falsos = focos
    puerto = cliente.destinos[2][1]
    cliente.destinos = cliente.destinos[:2]  # el tercer foco no contesta a la búsqueda
    monkeypatch.setattr(cliente, "puerto", puerto)  # su IP se prueba directo en su puerto
    casa = Hogar(tmp_path / "casa.json", cliente_wiz=cliente, buscar_teles=sin_teles)
    await casa.buscar()
    assert len(casa.focos) == 2
    texto, ok = await casa.agregar_foco("127.0.0.1")
    assert ok and "agregué" in texto and "a8bb50000003" in casa.focos
    texto, ok = await casa.agregar_foco("hola")
    assert not ok and "IP" in texto
    texto, ok = await casa.agregar_foco("8.8.8.8")
    assert not ok


def test_barrido_de_la_red_de_casa(monkeypatch):
    import ipaddress

    monkeypatch.setattr(wiz, "_redes", lambda: [ipaddress.IPv4Interface("192.168.1.40/24"),
                                               ipaddress.IPv4Interface("10.0.0.5/8")])
    hosts = wiz._hosts_locales()
    assert "192.168.1.1" in hosts and "192.168.1.254" in hosts and "10.0.0.1" in hosts
    assert len(hosts) == 254 * 2  # la red enorme se recorta a la parte cercana
    assert wiz._redes_locales() == ["10.255.255.255", "192.168.1.255"]
    barrido = wiz.Wiz()._barrido()
    assert ("192.168.1.40", 38899) not in barrido and ("192.168.1.41", 38899) in barrido


async def test_barrer_la_red_encuentra_fire_tv_y_google_tv():
    from jarvis.casa import tele as tv

    async def atender(lector, escritor):
        escritor.close()

    adb = await asyncio.start_server(atender, "127.0.0.1", 0)
    puerto_adb = adb.sockets[0].getsockname()[1]
    try:
        hallados = await tv.barrer_red(["127.0.0.1"], adb=puerto_adb, google=(1,), segundos=0.5)
        assert len(hallados) == 1 and hallados[0].sistema == "firetv" and hallados[0].ip == "127.0.0.1"
        hallados = await tv.barrer_red(["127.0.0.1"], adb=2, google=(puerto_adb,), segundos=0.5)
        assert len(hallados) == 1 and hallados[0].sistema == "googletv"
    finally:
        adb.close()
        await adb.wait_closed()


async def test_si_la_busqueda_normal_no_ve_el_fire_tv_lo_encuentra_recorriendo_la_red(focos, tmp_path):
    from jarvis.casa import tele as tv

    cliente, _ = focos

    async def recorrer():
        return [tv.Tele(ip="192.168.1.50", nombre="Fire TV", fabricante="Amazon", sistema="firetv")]

    casa = Hogar(tmp_path / "casa.json", cliente_wiz=cliente, buscar_teles=sin_teles, barrer_red=recorrer)
    r = await casa.buscar()
    assert r["firetv"] == "Fire TV" and casa.firetv.ip == "192.168.1.50"
