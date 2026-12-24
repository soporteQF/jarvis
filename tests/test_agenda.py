"""Recordatorios, alarmas, temporizadores, el minero y las rutinas."""

import json
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest

from jarvis import minero
from jarvis.agenda import Agenda, decir_hora, parsear_cuando
from jarvis.avisador import Avisador, sonido_alarma
from jarvis.enrutador import interpretar
from jarvis.habilidades.fabrica import crear_registro
from jarvis.plataforma.simulada import PlataformaSimulada

LIMA = ZoneInfo("America/Lima")
AHORA = datetime(2026, 12, 23, 14, 0, tzinfo=LIMA)  # miércoles, 2 de la tarde


@pytest.mark.parametrize("frase,alarma,esperado,resto", [
    ("despiertame a las 7", True, "mañana a las 7:00", "despiertame"),
    ("a las seis y media de la mañana", False, "mañana a las 6:30", ""),
    ("en 20 minutos sacar la ropa", False, "hoy a las 14:20", "sacar la ropa"),
    ("mañana a las 9 llamar al banco", False, "mañana a las 9:00", "llamar al banco"),
    ("a las 3 pagar la luz", False, "hoy a las 15:00", "pagar la luz"),
    ("el lunes a las 8 y 15 reunion", False, "el lunes a las 8:15", "reunion"),
    ("esta noche a las 10 ver el partido", False, "hoy a las 22:00", "ver el partido"),
    ("a las 7 y 20 pm", False, "hoy a las 19:20", ""),
    ("en una hora y media", False, "hoy a las 15:30", ""),
    ("mañana revisar el minero", False, "mañana a las 9:00", "revisar el minero"),
])
def test_entiende_las_horas(frase, alarma, esperado, resto):
    c = parsear_cuando(frase, AHORA, preferir_manana=alarma)
    assert decir_hora(c.momento, AHORA) == esperado
    assert c.texto == resto


def test_repeticiones_y_sin_hora():
    c = parsear_cuando("de lunes a viernes a las siete de la mañana", AHORA, preferir_manana=True)
    assert c.repetir == "laborables" and c.momento.hour == 7
    assert parsear_cuando("todos los dias a las 6:30", AHORA, True).repetir == "diario"
    sin = parsear_cuando("comprar leche", AHORA)
    assert sin.momento is None and sin.texto == "comprar leche"


def test_agenda_guarda_y_repite(tmp_path):
    ag = Agenda(tmp_path / "a.db")
    hoy = datetime.now(LIMA)
    alarma = ag.agregar("alarma", "", hoy - timedelta(seconds=5), "diario")
    pendiente = ag.agregar("recordatorio", "comprar leche")
    assert [a.id for a in ag.vencidos()] == [alarma.id]
    ag.avisado(ag.obtener(alarma.id), "America/Lima")
    siguiente = ag.obtener(alarma.id)
    assert not siguiente.hecho and siguiente.momento > time.time()
    assert ag.buscar("leche").id == pendiente.id
    ag.completar(pendiente.id)
    assert ag.pendientes() == []
    assert Agenda(tmp_path / "a.db").obtener(alarma.id).repetir == "diario"  # sobrevive a reinicios


class Voz:
    def __init__(self):
        self.dicho, self.ordenes, self.eventos = [], [], []

    async def decir(self, texto):
        self.dicho.append(texto)

    async def orden(self, accion):
        self.ordenes.append(accion)

    def publicar(self, tipo, **datos):
        self.eventos.append((tipo, datos))


async def test_recordatorio_suena_a_su_hora(tmp_path):
    ag, voz, plat = Agenda(tmp_path / "a.db"), Voz(), PlataformaSimulada()
    ag.agregar("recordatorio", "sacar la ropa", datetime.now(LIMA) + timedelta(seconds=30))
    av = Avisador(ag, plat, "America/Lima", voz.decir, voz.orden, voz.publicar, nombre="Ana")
    await av.revisar()
    assert voz.dicho == []
    await av.revisar(time.time() + 31)
    assert voz.dicho == ["Ana, te recuerdo: sacar la ropa."] and ("timbre",) in plat.acciones
    assert ag.pendientes()[0].momento is None  # sigue en pendientes hasta que lo taches, pero no vuelve a sonar


async def test_alarma_suena_se_apaga_y_da_el_resumen(tmp_path, monkeypatch):
    import jarvis.avisador as modulo

    monkeypatch.setattr(modulo.asyncio, "sleep", _sin_espera)
    ag, voz, plat = Agenda(tmp_path / "a.db"), Voz(), PlataformaSimulada()
    ag.agregar("alarma", "", datetime.now(LIMA) - timedelta(seconds=2))

    async def resumen():
        return "En Cusco hay 18 grados. Tienes 2 pendientes."

    av = Avisador(ag, plat, "America/Lima", voz.decir, voz.orden, voz.publicar, resumen)
    await av.revisar()
    assert av.sonando is not None and ("alarma", True) in plat.acciones
    assert "despertar_silencioso" in voz.ordenes and voz.eventos[0][0] == "alarma"
    texto = await av.apagar()
    assert ("alarma", False) in plat.acciones and av.sonando is None
    hora = datetime.now(LIMA).hour
    assert ("18 grados" in texto) == (4 <= hora < 12)


async def test_posponer_y_alarmas_perdidas(tmp_path, monkeypatch):
    import jarvis.avisador as modulo

    monkeypatch.setattr(modulo.asyncio, "sleep", _sin_espera)
    ag, voz, plat = Agenda(tmp_path / "a.db"), Voz(), PlataformaSimulada()
    a = ag.agregar("alarma", "", datetime.now(LIMA) - timedelta(seconds=2))
    av = Avisador(ag, plat, "America/Lima", voz.decir, voz.orden, voz.publicar)
    await av.revisar()
    assert "pospongo 5" in await av.posponer(5)
    movida = ag.obtener(a.id)
    assert not movida.hecho and 280 < movida.momento - time.time() < 310
    assert any(x[0] == "despertar_pc" for x in plat.acciones)
    ag.agregar("recordatorio", "pagar la luz", datetime.now(LIMA) - timedelta(hours=3))
    await av.revisar()
    assert "pagar la luz" in voz.dicho[-1]  # la laptop estaba apagada: te lo cuenta al volver


async def _sin_espera(*_a, **_k):
    return None


async def test_habilidades_de_agenda(config):
    plat = PlataformaSimulada()
    registro, _ = crear_registro(config, plat)
    r = await registro.ejecutar("recordar_algo", que="en 20 minutos sacar la ropa")
    assert r.ok and r.texto.startswith("Listo, te recuerdo sacar la ropa hoy a las")
    r = await registro.ejecutar("recordar_algo", que="comprar leche")
    assert r.texto == "Anotado en tus pendientes: comprar leche."
    r = await registro.ejecutar("pendientes")
    assert "comprar leche" in r.texto and "sacar la ropa" in r.texto
    r = await registro.ejecutar("poner_alarma", cuando="mañana a las 6 y media")
    assert r.texto.startswith("Alarma para mañana a las 6:30")
    assert any(a[0] == "despertar_pc" and a[2].endswith("06:30") for a in plat.acciones)
    r = await registro.ejecutar("temporizador", minutos=5, para_que="el arroz")
    assert r.texto == "Temporizador de 5 minutos para el arroz."
    r = await registro.ejecutar("alarmas")
    assert "6:30" in r.texto and "temporizador" in r.texto
    r = await registro.ejecutar("quitar_alarma", cual="las 6 y media")
    assert r.ok and any(a[0] == "quitar_despertar_pc" for a in plat.acciones)
    r = await registro.ejecutar("terminar_pendiente", que="leche")
    assert r.ok and "leche" not in (await registro.ejecutar("pendientes")).texto
    assert not (await registro.ejecutar("apagar_alarma")).ok


async def test_buenas_noches_pide_si_para_la_laptop(config):
    config.casa = False
    plat = PlataformaSimulada()
    registro, _ = crear_registro(config, plat)
    await registro.ejecutar("poner_alarma", cuando="a las 7")
    r = await registro.ejecutar("buenas_noches")
    assert r.texto.startswith("Buenas noches") and "Tu alarma suena" in r.texto and r.texto.endswith("¿Apago también la laptop?")
    assert not any(a[0] == "apagar" for a in plat.acciones)
    await r.confirmar()
    assert ("apagar", 60) in plat.acciones


PANEL = {
    "generado": "2026-12-23T04:40:00+00:00",
    "corridas": [{"inicio": "2026-12-23 04:21:21", "fin": "2026-12-23 04:37:22", "modo": "nocturno"}],
    "eventos": [
        {"fecha": "2026-12-23 04:27:27", "estrategia": "cruce_medias_m5", "tipo": "alta",
         "detalle": "biblioteca: la mejor de la familia F3 para evaluación; papel desde 20270105"},
        {"fecha": "2026-12-22 22:02:04", "estrategia": "gen_7b2c", "tipo": "alta", "detalle": "búsqueda"},
    ],
    "estrategias": [
        {"nombre": "rebote_soporte", "titulo": "Rebote en soporte M15", "estado": "incubando", "diagnostico": "alerta",
         "diagnostico_texto": "ALERTA, peor de lo esperado: 40 sesiones", "diagnostico_num": {"acumulado": -850},
         "papel": [{"t": 1, "pnl": 0}]},
        {"nombre": "cruce_medias_m5", "titulo": "Cruce de medias M5", "estado": "incubando", "papel": []},
    ],
    "biblioteca": {"items": [1, 2, 3]},
    "titulos": {"gen_7b2c": "Canal de tendencia ES M15"},
}


async def test_minero_cuenta_lo_nuevo_y_no_repite():
    pedidos = []

    def responder(request):
        pedidos.append(request)
        return httpx.Response(200, json=PANEL)

    cliente = httpx.AsyncClient(transport=httpx.MockTransport(responder))
    datos = await minero.bajar("usuario/mi-minero", "panel/datos.json", token="ghp_x", cliente=cliente)
    assert pedidos[0].url.path == "/repos/usuario/mi-minero/contents/panel/datos.json"
    assert pedidos[0].method == "GET"
    f = minero.foto(datos)
    texto = minero.contar(minero.novedades(None, f), f)
    assert "corrida de la noche, anoche a las 23:37" in texto
    assert "Cruce de medias M5 para evaluación" in texto
    assert "Rebote en soporte M15 está en alerta" in texto and "menos 850 dólares" in texto
    otra = minero.contar(minero.novedades(f, f), f)
    assert "No hay nada nuevo" in otra
    assert "16" not in minero.estado(f) and "2 estrategias activas" in minero.estado(f)


async def test_minero_sin_permiso_lo_explica(config, monkeypatch):
    monkeypatch.setattr(minero, "token_github", lambda: None)
    registro, _ = crear_registro(config, PlataformaSimulada())
    r = await registro.ejecutar("minero")
    assert not r.ok and "GitHub" in r.texto


def test_sonido_de_alarma_es_un_wav():
    datos = sonido_alarma()
    assert datos[:4] == b"RIFF" and len(datos) > 20000


def test_enrutador_de_agenda():
    casos = {
        "buenas noches": "buenas_noches", "me voy a dormir": "buenas_noches", "buenos días": "resumen_del_dia",
        "despiértame a las 7": "poner_alarma", "pon una alarma de lunes a viernes a las 7": "poner_alarma",
        "temporizador de 20 minutos": "temporizador", "avísame en 10 minutos": "temporizador",
        "apaga la alarma": "apagar_alarma", "pospón 5 minutos": "posponer_alarma", "cinco minutos más": "posponer_alarma",
        "qué alarmas tengo": "alarmas", "quita la alarma de las 7": "quitar_alarma",
        "recuérdame comprar leche": "recordar_algo", "recuérdame mañana a las 9 llamar al banco": "recordar_algo",
        "qué tengo pendiente": "pendientes", "tacha comprar leche": "terminar_pendiente",
        "qué encontró el minero anoche": "minero", "cómo va el minero": "minero",
    }
    for frase, habilidad in casos.items():
        i = interpretar(frase)
        assert i is not None and i.habilidad == habilidad, frase
    assert interpretar("a dormir").habilidad == "dormir"
    assert json  # noqa: B018
