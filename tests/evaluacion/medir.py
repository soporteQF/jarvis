"""Mide cuántos pedidos llegan a la acción correcta, sin IA ni internet.

    python -m tests.evaluacion.medir          (desde la carpeta de Jarvis, con PYTHONPATH=src)
"""

from __future__ import annotations

from dataclasses import dataclass

from jarvis.config import Config
from jarvis.enrutador import interpretar, interpretar_pasos, limpiar
from jarvis.habilidades.fabrica import crear_registro
from jarvis.habilidades.seleccion import elegir
from jarvis.plataforma.simulada import PlataformaSimulada

try:
    from .pedidos import PEDIDOS
except ImportError:  # corrida desde pytest
    from evaluacion.pedidos import PEDIDOS


@dataclass
class Fallo:
    texto: str
    esperado: str
    obtenido: str


def _registro():
    import tempfile
    from pathlib import Path

    from jarvis.memoria import Memoria

    memoria = Memoria(Path(tempfile.mkdtemp()) / "m.db")
    registro, _ = crear_registro(Config(), PlataformaSimulada(), memoria)
    return registro


def ruta(texto: str) -> str:
    """Lo que hace Jarvis con el texto: 'atajo:<habilidad>' o 'ia'."""
    if not limpiar(texto):
        return "nada"
    pasos = interpretar_pasos(texto)
    if pasos:
        return f"atajo:{pasos[0].habilidad}"
    intencion = interpretar(texto)
    return f"atajo:{intencion.habilidad}" if intencion else "ia"


def evaluar(registro=None, pedidos=None) -> tuple[int, list[Fallo]]:
    registro = registro or _registro()
    pedidos = PEDIDOS if pedidos is None else pedidos
    fallos: list[Fallo] = []
    for pedido in pedidos:
        texto, esperado = pedido[0], pedido[1]
        anterior = pedido[2] if len(pedido) > 2 else None
        obtenido = ruta(texto)
        if esperado.startswith("atajo:"):
            if obtenido != esperado:
                fallos.append(Fallo(texto, esperado, obtenido))
            continue
        if obtenido != "ia":
            fallos.append(Fallo(texto, esperado, obtenido))
            continue
        herramienta = esperado.partition(":")[2]
        if herramienta:
            mensajes = ([{"role": "user", "content": anterior}] if anterior else []) + [{"role": "user", "content": texto}]
            if herramienta not in elegir(registro, mensajes):
                fallos.append(Fallo(texto, esperado, "ia sin la herramienta"))
    return len(pedidos) - len(fallos), fallos


if __name__ == "__main__":
    from .pedidos_aparte import PEDIDOS as APARTE

    for nombre, lista in (("de ajuste", PEDIDOS), ("aparte", APARTE)):
        bien, fallos = evaluar(pedidos=lista)
        total = bien + len(fallos)
        print(f"Pedidos {nombre}: {bien}/{total} llegan a la acción correcta ({100 * bien / total:.0f} %)")
        for f in fallos:
            print(f"  ✗ {f.texto!r}: esperaba {f.esperado}, pasó {f.obtenido}")
