"""Navegadores instalados, leer páginas y moverse dentro del navegador."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from pipecat.frames.frames import LLMContextFrame, TTSSpeakFrame
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.tests.utils import run_test

from jarvis.atajos import ProcesadorAtajos
from jarvis.enrutador import interpretar
from jarvis.habilidades import manos
from jarvis.habilidades.fabrica import crear_registro
from jarvis.habilidades.navegador import extraer_texto
from jarvis.plataforma.simulada import PlataformaSimulada

ARTICULO = """<html><head><title>El cóndor andino vuelve al Colca</title></head><body>
<nav>Inicio | Noticias | Deportes | Contacto</nav>
<article><h1>El cóndor andino vuelve al Colca</h1>
<p>Los guardaparques del valle del Colca contaron este año más de cuarenta cóndores andinos, la cifra más alta
desde que empezó el conteo. El aumento se debe a la protección de los miradores y a menos caza en la zona.</p>
<p>Los expertos piden a los visitantes no usar drones cerca de los nidos, porque asustan a las aves jóvenes y
pueden hacer que abandonen el lugar durante semanas enteras, algo que ya pasó en otros valles.</p>
<p>El mejor momento para verlos es entre las ocho y las diez de la mañana, cuando aprovechan las corrientes de
aire caliente que suben por el cañón.</p></article>
<footer>Publicidad · Términos · Suscríbete</footer></body></html>"""


@pytest.fixture(scope="module")
def sitio():
    class Manejador(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            cuerpo = ARTICULO.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)

        def log_message(self, *a):
            pass

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{servidor.server_address[1]}/condor"
    servidor.shutdown()


@pytest.fixture
def plat():
    return PlataformaSimulada()


@pytest.fixture(autouse=True)
def sin_ojos(monkeypatch):
    monkeypatch.setattr(manos, "crear_ojos", lambda config: None)


def test_extrae_el_articulo_sin_menus():
    titulo, texto = extraer_texto(ARTICULO)
    assert titulo == "El cóndor andino vuelve al Colca"
    assert "cuarenta cóndores" in texto and "drones" in texto
    assert "Suscríbete" not in texto and "Deportes" not in texto


async def test_lista_y_usa_el_navegador_que_digas(config, plat):
    registro, _ = crear_registro(config, plat)
    r = await registro.ejecutar("navegadores")
    assert "Opera GX" in r.texto and "predeterminado es Chrome" in r.texto
    r = await registro.ejecutar("abrir_en_navegador", que="youtube", navegador="firefox")
    assert r.ok and plat.acciones[-1] == ("url", "https://www.youtube.com", "Firefox")
    r = await registro.ejecutar("abrir_en_navegador", que="recetas de ceviche", navegador="opera gx")
    assert plat.acciones[-1][2] == "Opera GX" and "google.com/search?q=recetas+de+ceviche" in plat.acciones[-1][1]
    r = await registro.ejecutar("abrir_en_navegador", que="hola", navegador="netscape")
    assert not r.ok
    r = await registro.ejecutar("buscar_google", consulta="clima cusco", navegador="edge")
    assert r.ok and plat.acciones[-1][2] == "Edge"


async def test_navegador_fijo_en_ajustes(config, plat):
    config.navegador = "Firefox"
    registro, _ = crear_registro(config, plat)
    await registro.ejecutar("abrir_sitio", sitio="youtube")
    assert plat.acciones[-1] == ("url", "https://www.youtube.com", "Firefox")


async def test_lee_y_resume_la_pagina_abierta(config, plat, sitio):
    plat.url = sitio
    registro, _ = crear_registro(config, plat)
    r = await registro.ejecutar("leer_pagina")
    assert r.ok and "cuarenta cóndores" in r.datos["texto"] and "Resúmelo" in r.datos["instruccion"]
    r = await registro.ejecutar("leer_pagina", modo="completo")
    assert r.texto.startswith("El cóndor andino vuelve al Colca.") and "ocho y las diez" in r.texto


async def test_pagina_con_sesion_se_copia_de_la_pestana(config, plat):
    plat.url = "http://127.0.0.1:9/correo"  # no se puede descargar
    plat.texto_pagina = "Bandeja de entrada\n\n" + "Correo de Ana sobre el viaje a Cusco. " * 20
    registro, _ = crear_registro(config, plat)
    r = await registro.ejecutar("leer_pagina")
    assert r.ok and "Correo de Ana" in r.datos["texto"]


async def test_abrir_un_resultado_de_la_busqueda(config, plat):
    registro, _ = crear_registro(config, plat)
    registro.ultimos_resultados = [{"numero": 1, "titulo": "Uno", "fuente": "https://uno.pe"},
                                   {"numero": 2, "titulo": "Dos", "fuente": "https://dos.pe"}]
    r = await registro.ejecutar("abrir_resultado", numero=2)
    assert r.ok and ("url", "https://dos.pe") in plat.acciones


async def test_navegar_dentro_de_la_pagina(config, plat):
    registro, _ = crear_registro(config, plat)
    plat.ventanas = lambda: ["Noticias - Google Chrome"]
    plat.titulo_activo = lambda: "Noticias - Google Chrome"
    for accion, tecla in [("atras", "alt+izquierda"), ("nueva_pestana", "ctrl+t"), ("cerrar_pestana", "ctrl+w")]:
        assert (await registro.ejecutar("navegar", accion=accion)).ok
        assert plat.acciones[-1] == ("teclas", tecla)
    await registro.ejecutar("navegar", accion="ir_a_pestana", numero=3)
    assert plat.acciones[-1] == ("teclas", "ctrl+3")
    await registro.ejecutar("navegar", accion="buscar_en_pagina", texto="precio")
    assert plat.acciones[-2:] == [("teclas", "ctrl+f"), ("escribir", "precio", True)]


async def test_leeme_esta_pagina_sin_pasar_por_la_ia(config, plat, sitio):
    plat.url = sitio
    registro, _ = crear_registro(config, plat)
    abajo, _ = await run_test(
        ProcesadorAtajos(registro),
        frames_to_send=[LLMContextFrame(context=LLMContext(messages=[{"role": "user", "content": "Jarvis, léeme esta página"}]))],
        expected_down_frames=[TTSSpeakFrame],
    )
    assert "cuarenta cóndores" in abajo[0].text


async def test_apps_instaladas_y_recien_instaladas(config, plat):
    from jarvis.plataforma.base import AppInstalada

    registro, buscador = crear_registro(config, plat)
    r = await registro.ejecutar("apps_instaladas", filtro="microsoft")
    assert r.datos["apps"] == ["Microsoft Excel"]
    plat._apps.append(AppInstalada("DaVinci Resolve", r"C:\Program Files\Blackmagic Design\Resolve.exe"))
    r = await registro.ejecutar("abrir_app", nombre="davinci resolve")
    assert r.ok and ("abrir_app", "DaVinci Resolve") in plat.acciones


def test_enrutador_del_navegador():
    casos = {
        "abre youtube en firefox": "abrir_en_navegador", "busca recetas de lomo saltado en opera gx": "abrir_en_navegador",
        "abre el segundo resultado": "abrir_resultado", "léeme esta página": "leer_pagina",
        "léeme el artículo completo": "leer_pagina", "vuelve atrás": "navegar", "abre una nueva pestaña": "navegar",
        "cierra esta pestaña": "navegar", "baja la página": "navegar", "busca precio en la página": "navegar",
    }
    for frase, habilidad in casos.items():
        i = interpretar(frase)
        assert i is not None and i.habilidad == habilidad, frase
    assert interpretar("abre chrome").habilidad == "abrir"
    assert interpretar("busca lofi en youtube").habilidad == "buscar_youtube"
