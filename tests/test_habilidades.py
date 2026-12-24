from datetime import datetime
from zoneinfo import ZoneInfo

from jarvis.habilidades import Registro
from jarvis.habilidades import tiempo
from jarvis.habilidades.fabrica import crear_registro


async def test_abre_app_aunque_no_digas_el_nombre_exacto(config, plataforma):
    registro, _ = crear_registro(config, plataforma)
    r = await registro.ejecutar("abrir", nombre="visual studio")
    assert r.ok and ("abrir_app", "Visual Studio Code") in plataforma.acciones
    r = await registro.ejecutar("abrir", nombre="excel")
    assert ("abrir_app", "Microsoft Excel") in plataforma.acciones


async def test_alias_de_comando(config, plataforma):
    registro, _ = crear_registro(config, plataforma)
    r = await registro.ejecutar("abrir", nombre="la calculadora")
    assert r.ok and ("abrir", "calc.exe") in plataforma.acciones


async def test_abrir_sitio(config, plataforma):
    registro, _ = crear_registro(config, plataforma)
    r = await registro.ejecutar("abrir", nombre="youtube")
    assert r.ok and ("url", "https://www.youtube.com") in plataforma.acciones


async def test_app_desconocida_no_dice_listo(config):
    from jarvis.plataforma.simulada import PlataformaSimulada

    class SinAbrir(PlataformaSimulada):
        def abrir(self, objetivo):
            return False

    registro, _ = crear_registro(config, SinAbrir(apps=[]))
    r = await registro.ejecutar("abrir", nombre="programa inventado")
    assert not r.ok and "No" in r.texto


async def test_volumen(config, plataforma):
    registro, _ = crear_registro(config, plataforma)
    r = await registro.ejecutar("volumen", accion="subir", nivel=10)
    assert r.ok and "60" in r.texto
    r = await registro.ejecutar("volumen", accion="poner", nivel=25)
    assert plataforma.volumen() == 25


async def test_apagar_pide_confirmacion(config, plataforma):
    registro, _ = crear_registro(config, plataforma)
    r = await registro.ejecutar("apagar_pc")
    assert r.confirmar is not None and not any(a[0] == "apagar" for a in plataforma.acciones)
    hecho = await r.confirmar()
    assert hecho.ok and ("apagar", 30) in plataforma.acciones


async def test_lo_riesgoso_pedido_por_la_ia_queda_esperando_tu_si(config, plataforma):
    registro, _ = crear_registro(config, plataforma)
    herramientas = {h.name: h for h in registro.herramientas()}
    assert {"abrir_app", "volumen", "buscar_en_internet", "mercado", "clima", "apagar_pc"} <= set(herramientas)

    class Params:
        arguments = {}
        recibido = None

        async def result_callback(self, r):
            Params.recibido = r

    await herramientas["apagar_pc"].handler(Params())
    assert Params.recibido["necesita_confirmacion"] is True
    assert registro.pendiente is not None
    assert not any(a[0] == "apagar" for a in plataforma.acciones)


def _reloj(y, m, d, hh, mm):
    return lambda: datetime(y, m, d, hh, mm, tzinfo=ZoneInfo("America/Lima"))


async def test_mercado_antes_de_abrir(config):
    # Martes 22 de diciembre de 2026, 8:00 en Lima = 8:00 en Nueva York (invierno).
    r = Registro()
    tiempo.registrar(r, config, reloj=_reloj(2026, 12, 22, 8, 0))
    res = await r.ejecutar("mercado")
    assert "1 hora y 30 minutos" in res.texto and "hoy" in res.texto


async def test_mercado_abierto(config):
    r = Registro()
    tiempo.registrar(r, config, reloj=_reloj(2026, 12, 22, 15, 0))
    res = await r.ejecutar("mercado")
    assert res.datos["abierto"] and "1 hora" in res.texto


async def test_mercado_fin_de_semana(config):
    r = Registro()
    tiempo.registrar(r, config, reloj=_reloj(2026, 12, 26, 10, 0))  # sábado
    res = await r.ejecutar("mercado")
    assert "lunes" in res.texto


async def test_hora_en_otra_ciudad(config):
    r = Registro()
    tiempo.registrar(r, config, reloj=_reloj(2026, 7, 1, 10, 0))  # verano en NY: +1 h
    res = await r.ejecutar("hora", lugar="nueva york")
    assert res.datos["hora"] == "11:00"


def test_hora_hablada():
    assert tiempo.hora_hablada(datetime(2026, 1, 1, 15, 25)) == "Son las 3 y 25 de la tarde"
    assert tiempo.hora_hablada(datetime(2026, 1, 1, 13, 30)) == "Es la 1 y media de la tarde"
