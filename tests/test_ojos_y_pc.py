"""Ojos de respaldo (texto en pantalla y visión), herramientas de la laptop y archivos en cualquier carpeta."""

import json

import httpx
import pytest
from PIL import Image

from jarvis.enrutador import interpretar
from jarvis.habilidades import manos
from jarvis.habilidades.fabrica import crear_registro
from jarvis.plataforma.base import Palabra
from jarvis.plataforma.simulada import PlataformaSimulada
from jarvis.vision import Ojos, con_cuadricula


@pytest.fixture
def carpetas(tmp_path):
    c = {k: tmp_path / v for k, v in [("descargas", "Downloads"), ("documentos", "Documents"),
                                      ("escritorio", "Desktop"), ("imagenes", "Pictures")]}
    for ruta in c.values():
        ruta.mkdir()
    return c


@pytest.fixture
def plat(carpetas):
    p = PlataformaSimulada(carpetas=carpetas)
    p.imagen = Image.new("RGB", (1600, 1000), "white")
    return p


@pytest.fixture(autouse=True)
def sin_ojos(monkeypatch):
    monkeypatch.setattr(manos, "crear_ojos", lambda config: None)


class OjosFalsos:
    def __init__(self, punto=None, texto="Se ve el Explorador con la carpeta Descargas abierta."):
        self.punto, self.texto, self.pedidos = punto, texto, []

    async def ubicar(self, imagen, objetivo):
        self.pedidos.append(objetivo)
        return self.punto

    async def describir(self, imagen, pregunta=""):
        return self.texto


def test_cuadricula_y_celdas():
    img, celda = con_cuadricula(Image.new("RGB", (1600, 1000), "white"), 16, 10)
    assert img.size == (1600, 1000)
    assert celda.centro("A1") == (50.0, 50.0)
    assert celda.centro("p10") == (1550.0, 950.0)
    assert celda.centro("Z9") is None and celda.centro("hola") is None


async def test_ojos_ubican_en_dos_pasos():
    respuestas = iter([{"encontrado": True, "celda": "C2", "que_es": "botón Enviar"},
                       {"encontrado": True, "celda": "D3"}])
    pedidos = []

    def responder(request):
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "meta-llama/llama-4-scout-17b-16e-instruct"}]})
        cuerpo = json.loads(request.content)
        pedidos.append(cuerpo)
        assert cuerpo["messages"][0]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(next(respuestas))}}]})

    ojos = Ojos("gsk_prueba", cliente=httpx.AsyncClient(transport=httpx.MockTransport(responder)))
    x, y, que = await ojos.ubicar(Image.new("RGB", (1600, 1000), "white"), "el botón Enviar")
    assert pedidos[0]["model"] == "meta-llama/llama-4-scout-17b-16e-instruct"
    # C2 = celda de 100x100 con centro (250, 150); la zona va de (100, 0) a (400, 300)
    assert 100 <= x <= 400 and 0 <= y <= 300
    assert que == "botón Enviar"


def test_buscar_texto_en_pantalla():
    palabras = [Palabra("Inicio", 10, 10, 50, 14), Palabra("Descargas", 10, 40, 80, 14),
                Palabra("Mis", 200, 40, 30, 14), Palabra("documentos", 235, 40, 90, 14)]
    assert manos.buscar_texto(palabras, "descargas")[:2] == (50, 47)
    assert manos.buscar_texto(palabras, "mis documentos")[2] == "Mis documentos"
    assert manos.buscar_texto(palabras, "imágenes") is None


async def test_clic_por_texto_cuando_la_app_no_expone_botones(config, plat):
    plat.palabras = [Palabra("Descargas", 300, 400, 100, 20)]
    registro, _ = crear_registro(config, plat)
    r = await registro.ejecutar("hacer_clic", elemento="Descargas", doble=True)
    assert r.ok and r.datos["como"] == "texto"
    assert ("clic_en", 350, 410, "izquierdo", True) in plat.acciones


async def test_clic_con_vision_de_respaldo(config, plat, monkeypatch):
    ojos = OjosFalsos(punto=(800, 120, "barra de búsqueda"))
    monkeypatch.setattr(manos, "crear_ojos", lambda config: ojos)
    registro, _ = crear_registro(config, plat)
    r = await registro.ejecutar("hacer_clic", elemento="la barra de búsqueda de arriba")
    assert r.ok and r.datos["como"] == "visión"
    assert ("clic_en", 800, 120, "izquierdo", False) in plat.acciones
    r = await registro.ejecutar("mirar_pantalla", pregunta="¿se abrió Descargas?")
    assert "Descargas" in r.texto


async def test_sin_ojos_dice_que_no_lo_ve(config, plat):
    registro, _ = crear_registro(config, plat)
    r = await registro.ejecutar("hacer_clic", elemento="un botón que no existe")
    assert not r.ok and not [a for a in plat.acciones if a[0] == "clic_en"]


async def test_herramientas_de_la_laptop(config, plat, carpetas):
    plat.portapapeles = "Texto copiado"
    registro, _ = crear_registro(config, plat)
    assert (await registro.ejecutar("ventana", accion="minimizar")).ok
    assert ("ventana", "minimizar", "") in plat.acciones
    r = await registro.ejecutar("abrir_ajuste", cual="bluetooth")
    assert r.ok and ("abrir", "ms-settings:bluetooth") in plat.acciones
    r = await registro.ejecutar("brillo", accion="subir")
    assert r.ok and plat.brillo() == 90
    assert (await registro.ejecutar("modo_oscuro", activar=True)).ok
    r = await registro.ejecutar("leer_portapapeles")
    assert r.datos["texto"] == "Texto copiado"
    r = await registro.ejecutar("captura_pantalla")
    assert r.ok and r.datos["ruta"].startswith(str(carpetas["imagenes"]))
    r = await registro.ejecutar("estado_pc")
    assert r.ok and "memoria" in r.texto


async def test_archivos_en_cualquier_carpeta(config, plat, carpetas):
    (carpetas["descargas"] / "foto.jpg").write_bytes(b"x")
    registro, _ = crear_registro(config, plat)
    r = await registro.ejecutar("crear_carpeta", nombre="Viaje Cusco", dentro="documentos")
    assert r.ok and (carpetas["documentos"] / "Viaje Cusco").is_dir()
    r = await registro.ejecutar("mover_archivo", archivo="ultimo", destino="viaje cusco")
    assert r.ok and (carpetas["documentos"] / "Viaje Cusco" / "foto.jpg").exists()
    r = await registro.ejecutar("mover_archivo", archivo="foto", destino="Machu Picchu", carpeta="viaje cusco")
    assert r.ok and (carpetas["documentos"] / "Viaje Cusco" / "Machu Picchu.jpg").exists()
    r = await registro.ejecutar("mover_archivo", archivo="machu picchu", destino="escritorio", copiar=True)
    assert r.ok and (carpetas["escritorio"] / "Machu Picchu.jpg").exists()
    r = await registro.ejecutar("mover_archivo", archivo="machu picchu", destino="escritorio", carpeta="viaje cusco")
    assert not r.ok  # nunca reemplaza
    r = await registro.ejecutar("listar_carpeta", carpeta="viaje cusco")
    assert r.datos["archivos"][0]["nombre"] == "Machu Picchu.jpg"
    r = await registro.ejecutar("borrar_archivo", archivo="machu picchu", carpeta="escritorio")
    assert r.confirmar is not None and (carpetas["escritorio"] / "Machu Picchu.jpg").exists()
    await r.confirmar()
    assert not (carpetas["escritorio"] / "Machu Picchu.jpg").exists()


def test_enrutador_de_la_laptop():
    casos = {
        "minimiza esta ventana": "ventana", "muestra el escritorio": "ventana", "cierra esta ventana": "ventana",
        "abre la configuración de bluetooth": "abrir_ajuste", "abre el administrador de tareas": "abrir_ajuste",
        "sube el brillo": "brillo", "pon el brillo al 40": "brillo", "activa el modo oscuro": "modo_oscuro",
        "toma una captura de pantalla": "captura_pantalla", "cuánta batería me queda": "estado_pc",
    }
    for frase, habilidad in casos.items():
        i = interpretar(frase)
        assert i is not None and i.habilidad == habilidad, frase
    assert interpretar("cierra esta ventana").argumentos["accion"] == "cerrar"
    assert interpretar("sube el volumen").habilidad == "volumen"
