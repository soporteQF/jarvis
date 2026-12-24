"""Fire TV por ADB: conectar una vez y controlarlo, separado de la tele Hisense."""

import pytest

from jarvis.casa import firetv, wiz
from jarvis.casa.hogar import Hogar
from jarvis.casa.tele import Tele
from jarvis.enrutador import interpretar
from jarvis.habilidades.registro import Registro


class FireFalso:
    def __init__(self, tele, acepta=True):
        self.tele, self.acepta, self.comandos, self.available = tele, acepta, [], False

    async def connect(self, auth_timeout_s=10):
        if not self.acepta:
            raise TimeoutError("no aceptó")
        self.available = True

    async def shell(self, comando, read_timeout_s=8):
        self.comandos.append(comando)
        if comando.startswith("pm list packages"):
            return "package:com.netflix.ninja\npackage:com.stremio.one\npackage:com.amazon.firetv.youtube\n"
        if comando.startswith("monkey"):
            return "Events injected: 1"
        return ""

    async def close(self):
        pass


def teles_de_la_casa():
    hisense = Tele("192.168.1.20", "Hisense 55A6", "Hisense", "55A6K", sistema="googletv", emparejada=True)
    fire = Tele("192.168.1.30", "Fire TV de Ana", "Amazon", "AFTKA")
    return [hisense, fire]


@pytest.fixture
def casa(tmp_path):
    falsos = []

    def fabrica(tele):
        d = FireFalso(tele)
        falsos.append(d)
        return d

    async def buscar():
        return teles_de_la_casa()

    h = Hogar(tmp_path / "casa.json", cliente_wiz=wiz.Wiz(destinos=[], espera=0.1), buscar_teles=buscar,
              fabrica_fire=fabrica)
    h.falsos = falsos
    return h


def test_reconoce_el_fire_tv():
    hisense, fire = teles_de_la_casa()
    assert firetv.es_firetv(fire) and not firetv.es_firetv(hisense)


async def test_separa_la_tele_y_el_fire_tv(casa):
    r = await casa.buscar()
    assert r["tele"] == "Hisense 55A6" and r["firetv"] == "Fire TV de Ana"
    assert casa.tele.sistema == "googletv" and casa.firetv.sistema == "firetv"
    resumen = casa.resumen()
    assert resumen["firetv"]["conectado"] is False and "Depuración ADB" in resumen["firetv"]["pasos"]


async def test_pide_conectarlo_una_vez_y_luego_lo_controla(casa):
    await casa.buscar()
    texto, ok = await casa.firetv_accion("abrir", "netflix")
    assert not ok and "Depuración ADB" in texto
    texto, ok = await casa.conectar_firetv()
    assert ok and casa.firetv.emparejada
    d = casa.falsos[-1]
    assert (await casa.firetv_accion("abrir", "netflix"))[1]
    assert d.comandos[-1] == "monkey -p com.netflix.ninja -c android.intent.category.LAUNCHER 1"
    assert (await casa.firetv_accion("abrir", "stremio"))[1]  # una app que no está en la lista
    assert "com.stremio.one" in d.comandos[-1]
    await casa.firetv_accion("subir", cantidad=2)
    assert d.comandos[-1] == "input keyevent 24 ; input keyevent 24"
    await casa.firetv_accion("apagar")
    assert d.comandos[-1] == "input keyevent 223"
    texto, ok = await casa.firetv_accion("volumen", cantidad=30)
    assert not ok


async def test_queda_conectado_despues_de_reiniciar(casa, tmp_path):
    await casa.buscar()
    await casa.conectar_firetv()
    otra = Hogar(tmp_path / "casa.json", cliente_wiz=wiz.Wiz(destinos=[], espera=0.1), fabrica_fire=lambda t: FireFalso(t))
    assert otra.firetv.emparejada and otra.firetv.ip == "192.168.1.30"
    assert (await otra.firetv_accion("inicio"))[1]


async def test_si_no_acepta_en_la_tele_explica_los_pasos(tmp_path):
    async def buscar():
        return teles_de_la_casa()

    h = Hogar(tmp_path / "casa.json", cliente_wiz=wiz.Wiz(destinos=[], espera=0.1), buscar_teles=buscar,
              fabrica_fire=lambda t: FireFalso(t, acepta=False))
    texto, ok = await h.conectar_firetv()
    assert not ok and "Permitir siempre" in texto and not h.firetv.emparejada


async def test_habilidad_fire_tv(casa, config):
    from jarvis.habilidades import casa as habilidades_casa

    await casa.buscar()
    await casa.conectar_firetv()
    registro = Registro()
    habilidades_casa.registrar(registro, config, hogar=casa)
    r = await registro.ejecutar("fire_tv", accion="abrir", app="youtube")
    assert r.ok and "Fire TV" in r.texto


def test_llaves_adb_reales(tmp_path):
    control = firetv.ControlFireTV(Tele("192.168.1.30"), tmp_path / "firetv")
    firmante = control._llaves()
    assert (tmp_path / "firetv" / "adbkey").exists() and (tmp_path / "firetv" / "adbkey.pub").exists()
    assert len(firmante.Sign(b"x" * 20)) > 100


def test_enrutador_distingue_tele_y_fire_tv():
    casos = {
        "pon netflix en el fire tv": "fire_tv", "apaga el fire tv": "fire_tv", "prende el firestick": "fire_tv",
        "sube el volumen del fire tv": "fire_tv", "pausa el fire tv": "fire_tv", "abre prime video en el fire tv": "fire_tv",
        "pon netflix en la tele": "tele", "apaga la tele": "tele", "abre prime video en la tele": "tele",
    }
    for frase, habilidad in casos.items():
        i = interpretar(frase)
        assert i is not None and i.habilidad == habilidad, frase
