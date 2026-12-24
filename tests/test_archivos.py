"""Carpetas y archivos sin mirar la pantalla."""

import os
import time

import pytest
from pipecat.frames.frames import LLMContextFrame, TTSSpeakFrame
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.tests.utils import run_test

from jarvis.atajos import ProcesadorAtajos
from jarvis.enrutador import interpretar, interpretar_pasos
from jarvis.habilidades.fabrica import crear_registro
from jarvis.plataforma.simulada import PlataformaSimulada


def _archivo(carpeta, nombre, hace_horas=0.0, contenido=b"x"):
    ruta = carpeta / nombre
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(contenido)
    t = time.time() - hace_horas * 3600
    os.utime(ruta, (t, t))
    return ruta


@pytest.fixture(autouse=True)
def fecha_por_mtime(monkeypatch):
    """En Windows la fecha de creación es "ahora" al escribir el archivo de prueba; aquí manda la que pusimos."""
    from jarvis.habilidades import archivos

    monkeypatch.setattr(archivos, "_cuando", lambda ruta: ruta.stat().st_mtime)


@pytest.fixture
def casa(tmp_path):
    carpetas = {c: tmp_path / n for c, n in
                [("descargas", "Downloads"), ("documentos", "Documents"), ("escritorio", "Desktop")]}
    for c in carpetas.values():
        c.mkdir()
    return carpetas


@pytest.fixture
def plat(casa):
    return PlataformaSimulada(carpetas=casa)


def turno(texto):
    return LLMContextFrame(context=LLMContext(messages=[{"role": "user", "content": texto}]))


async def test_abre_el_ultimo_archivo_descargado_hoy(config, plat, casa):
    _archivo(casa["descargas"], "viejo.pdf", hace_horas=60)
    nuevo = _archivo(casa["descargas"], "Factura_Diciembre.pdf", hace_horas=0.01)
    _archivo(casa["descargas"], "pelicula.mp4.crdownload")  # a medio bajar: no cuenta
    _archivo(casa["descargas"], "desktop.ini")
    registro, _ = crear_registro(config, plat)
    r = await registro.ejecutar("abrir_archivo", ultimo=True, carpeta="descargas", periodo="hoy")
    assert r.ok and r.confirmar is None
    assert ("abrir_ruta", str(nuevo)) in plat.acciones
    assert "Factura Diciembre" in r.texto


async def test_si_hoy_no_bajo_nada_ofrece_el_ultimo(config, plat, casa):
    _archivo(casa["descargas"], "informe.docx", hace_horas=80)
    registro, _ = crear_registro(config, plat)
    r = await registro.ejecutar("abrir_archivo", ultimo=True, periodo="hoy")
    assert not r.ok and "informe" in r.texto
    assert not [a for a in plat.acciones if a[0] == "abrir_ruta"]


async def test_un_instalador_pide_tu_si(config, plat, casa):
    exe = _archivo(casa["descargas"], "setup.exe")
    registro, _ = crear_registro(config, plat)
    r = await registro.ejecutar("abrir_archivo", ultimo=True)
    assert r.confirmar is not None
    assert not plat.acciones
    await r.confirmar()
    assert ("abrir_ruta", str(exe)) in plat.acciones


async def test_carpetas_conocidas_y_subcarpetas(config, plat, casa):
    (casa["documentos"] / "Proyectos" / "Atlas").mkdir(parents=True)
    registro, _ = crear_registro(config, plat)
    assert (await registro.ejecutar("abrir_carpeta", carpeta="descargas")).ok
    assert (await registro.ejecutar("abrir_carpeta", carpeta="mis documentos")).ok
    r = await registro.ejecutar("abrir_carpeta", carpeta="la carpeta atlas")
    assert r.ok and r.datos["ruta"].endswith("Atlas")
    assert not (await registro.ejecutar("abrir_carpeta", carpeta="carpeta que no existe xyz")).ok
    assert [a[1] for a in plat.acciones] == [str(casa["descargas"]), str(casa["documentos"]),
                                             str(casa["documentos"] / "Proyectos" / "Atlas")]


async def test_buscar_y_recientes(config, plat, casa):
    _archivo(casa["documentos"] / "Contratos", "contrato_alquiler_2026.pdf", hace_horas=200)
    _archivo(casa["descargas"], "foto1.jpg", hace_horas=1)
    _archivo(casa["descargas"], "notas.txt", hace_horas=2)
    registro, _ = crear_registro(config, plat)
    r = await registro.ejecutar("buscar_archivo", nombre="contrato de alquiler")
    assert r.ok and r.datos["archivos"][0]["nombre"] == "contrato_alquiler_2026.pdf"
    r = await registro.ejecutar("archivos_recientes", periodo="hoy")
    assert [a["nombre"] for a in r.datos["archivos"]] == ["foto1.jpg", "notas.txt"] or "ayer" in str(r.datos)
    r = await registro.ejecutar("abrir_archivo", nombre="contrato alquiler")
    assert r.ok and plat.acciones[-1][1].endswith("contrato_alquiler_2026.pdf")
    r = await registro.ejecutar("mostrar_archivo")
    assert plat.acciones[-1][0] == "mostrar"


def test_enrutador_entiende_archivos():
    casos = {
        "abre descargas": ("abrir_carpeta", "descargas"),
        "abre la carpeta de documentos": ("abrir_carpeta", "documentos"),
        "entra al explorador de windows": ("abrir_carpeta", "explorador"),
        "abre el último archivo que descargué hoy": ("abrir_archivo", "descargas"),
        "ábreme lo último que bajé": ("abrir_archivo", "descargas"),
        "qué descargué hoy": ("archivos_recientes", "descargas"),
    }
    for frase, (habilidad, carpeta) in casos.items():
        i = interpretar(frase)
        assert i is not None and i.habilidad == habilidad, frase
        assert i.argumentos["carpeta"] == carpeta, frase


def test_pedido_de_varios_pasos():
    pasos = interpretar_pasos("Jarvis, entra al explorador de windows, abre carpeta descargas y abre el "
                              "ultimo archivo descargado hoy")
    assert [(p.habilidad, p.argumentos.get("carpeta")) for p in pasos] == [
        ("abrir_carpeta", "descargas"), ("abrir_archivo", "descargas")]
    assert pasos[1].argumentos["periodo"] == "hoy"
    assert interpretar_pasos("abre spotify") is None
    assert interpretar_pasos("abre descargas y explícame la teoría de cuerdas") is None


async def test_varios_pasos_sin_la_ia(config, plat, casa):
    nuevo = _archivo(casa["descargas"], "reporte.xlsx")
    registro, _ = crear_registro(config, plat)
    abajo, _ = await run_test(
        ProcesadorAtajos(registro),
        frames_to_send=[turno("Jarvis, entra al explorador de Windows, abre la carpeta Descargas y abre el "
                              "último archivo descargado hoy")],
        expected_down_frames=[TTSSpeakFrame],
    )
    assert plat.acciones == [("abrir_ruta", str(casa["descargas"])), ("abrir_ruta", str(nuevo))]
    assert abajo[0].text == "Abriendo reporte (XLSX)."
