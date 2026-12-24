"""Acciones sobre el sistema operativo.

``obtener()`` devuelve la implementación real en Windows y una simulada en otros
sistemas (la que usan las pruebas en la nube).
"""

from __future__ import annotations

import sys

from .base import AppInstalada, Elemento, Navegador, Plataforma


def obtener() -> Plataforma:
    if sys.platform == "win32":
        from .windows import PlataformaWindows

        return PlataformaWindows()
    from .simulada import PlataformaSimulada

    return PlataformaSimulada()


__all__ = ["AppInstalada", "Elemento", "Navegador", "Plataforma", "obtener"]
