"""Arma el registro con todas las habilidades."""

from __future__ import annotations

import re

from ..config import Config
from ..texto import normalizar
from ..plataforma import Plataforma
from . import agenda, archivos, codigo, manos, mercado, navegador, pc, sistema, tiempo, web
from .registro import Habilidad, Registro, Resultado


def crear_registro(config: Config, plataforma: Plataforma, memoria=None) -> tuple[Registro, sistema.BuscadorApps]:
    registro = Registro()
    if memoria is not None:
        from . import memoria as habilidades_memoria

        registro.grupo_actual = "memoria"
        habilidades_memoria.registrar(registro, config, memoria)
    registro.grupo_actual = "sistema"
    buscador = sistema.registrar(registro, config, plataforma)
    registro.grupo_actual = "tiempo"
    tiempo.registrar(registro, config)
    registro.grupo_actual = "mercado"
    mercado.registrar(registro, config)
    registro.grupo_actual = "web"
    web.registrar(registro, config, plataforma)
    registro.grupo_actual = "navegador"
    navegador.registrar(registro, config, plataforma)
    registro.grupo_actual = "codigo"
    codigo.registrar(registro, config, plataforma)
    registro.grupo_actual = "archivos"
    archivos.registrar(registro, config, plataforma)
    registro.grupo_actual = "pc"
    pc.registrar(registro, config, plataforma)
    registro.grupo_actual = "agenda"
    agenda.registrar(registro, config, plataforma)
    if config.casa:
        from . import casa

        registro.grupo_actual = "casa"
        casa.registrar(registro, config)
    if config.manos and plataforma.manos_disponibles():
        registro.grupo_actual = "manos"
        manos.registrar(registro, config, plataforma)

    registro.grupo_actual = "general"
    alias_apps = {normalizar(k) for k in config.habilidades.apps}
    sitios = {normalizar(k) for k in config.habilidades.sitios}

    async def abrir(nombre: str) -> Resultado:
        """Abre una app o un sitio: decide solo cuál es."""
        n = re.sub(r"^(la |el |mi |la pagina de |la web de )+", "", normalizar(nombre))
        if n in sitios and n not in alias_apps:
            return await registro.ejecutar("abrir_sitio", sitio=n)
        resultado = await registro.ejecutar("abrir_app", nombre=nombre)
        if not resultado.ok:
            sitio = await registro.ejecutar("abrir_sitio", sitio=n)
            if sitio.ok:
                return sitio
        return resultado

    registro.agregar(Habilidad(
        "abrir", "Abre una app o un sitio web.", abrir,
        {"nombre": {"type": "string"}}, ["nombre"], para_ia=False,
    ))

    async def dormir() -> Resultado:
        return Resultado("Aquí estaré.", control="dormir")

    async def callar() -> Resultado:
        return Resultado("", control="callar")

    registro.agregar(Habilidad("dormir", "Jarvis deja de escuchar hasta el próximo Hey Jarvis.", dormir, para_ia=False))
    registro.agregar(Habilidad("callar", "Jarvis se calla.", callar, para_ia=False))
    return registro, buscador
