"""Registro de habilidades, compartido por el enrutador rápido y la IA."""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from loguru import logger


@dataclass
class Resultado:
    """Lo que pasó al ejecutar una habilidad.

    ``texto`` es lo que Jarvis dice. ``ok`` refleja si de verdad se hizo: Jarvis
    nunca dice "listo" si la acción falló.
    """

    texto: str
    ok: bool = True
    datos: dict[str, Any] = field(default_factory=dict)
    # Pide un "sí" antes de ejecutar ``confirmar`` (acciones riesgosas).
    confirmar: Callable[[], Awaitable["Resultado"]] | None = None
    # Acción para el propio Jarvis: "dormir", "callar"...
    control: str | None = None

    def para_ia(self) -> dict[str, Any]:
        # La tarjeta es para la ventana; la IA no la necesita.
        return {"ok": self.ok, "resultado": self.texto, **{k: v for k, v in self.datos.items() if k != "tarjeta"}}


@dataclass
class Habilidad:
    nombre: str
    descripcion: str
    funcion: Callable[..., Awaitable[Resultado]]
    parametros: dict[str, dict[str, Any]] = field(default_factory=dict)
    requeridos: list[str] = field(default_factory=list)
    para_ia: bool = True  # si la IA puede llamarla como herramienta
    riesgosa: bool = False


class Registro:
    def __init__(self) -> None:
        self._habilidades: dict[str, Habilidad] = {}
        # Acción riesgosa esperando tu "sí" (la pidió un atajo o la IA).
        self.pendiente: Callable[[], Awaitable[Resultado]] | None = None
        # La ventana muestra como tarjeta lo que traiga datos["tarjeta"] (gráficos, clima, alarmas…).
        self.al_tarjeta: Callable[[dict], None] | None = None
        # A qué grupo pertenece cada habilidad (agenda, casa, archivos…): a la IA se le mandan solo los
        # grupos que tocan con lo que dijiste, para no gastar el límite gratis de tokens del cerebro.
        self.grupo_actual = "general"
        self.grupos: dict[str, str] = {}
        # Lo último que hizo una herramienta: si el cerebro falla después, igual se confirma en voz.
        self.ultimo_hecho: tuple[float, str, Resultado] | None = None

    def agregar(self, habilidad: Habilidad) -> None:
        self._habilidades[habilidad.nombre] = habilidad
        self.grupos.setdefault(habilidad.nombre, self.grupo_actual)

    def __contains__(self, nombre: str) -> bool:
        return nombre in self._habilidades

    def __getitem__(self, nombre: str) -> Habilidad:
        return self._habilidades[nombre]

    def nombres(self) -> list[str]:
        return list(self._habilidades)

    async def ejecutar(self, nombre: str, /, **argumentos: Any) -> Resultado:
        habilidad = self._habilidades.get(nombre)
        if habilidad is None:
            return Resultado(f"No sé hacer '{nombre}' todavía.", ok=False)
        firma = inspect.signature(habilidad.funcion)
        aceptados = {k: v for k, v in argumentos.items() if k in firma.parameters}
        try:
            resultado = await habilidad.funcion(**aceptados)
        except Exception as e:  # noqa: BLE001
            logger.exception(f"Falló la habilidad {nombre}")
            return Resultado(f"Algo falló al intentar eso: {e}", ok=False)
        tarjeta = resultado.datos.get("tarjeta") if isinstance(resultado.datos, dict) else None
        if tarjeta and self.al_tarjeta is not None:
            try:
                self.al_tarjeta(tarjeta)
            except Exception as e:  # noqa: BLE001
                logger.debug(f"Tarjeta: {e}")
        return resultado

    def herramientas(self, nombres: set[str] | None = None, con_manejador: bool = True):
        """Las habilidades como herramientas para la IA (FunctionSchema de Pipecat). ``nombres`` limita
        cuáles se mandan; ``con_manejador=False`` cuando los manejadores ya se registraron aparte."""
        from pipecat.adapters.llm.schemas.function_schema import FunctionSchema

        esquemas = []
        for h in self._habilidades.values():
            if not h.para_ia or (nombres is not None and h.nombre not in nombres):
                continue
            esquemas.append(
                FunctionSchema(
                    name=h.nombre,
                    description=h.descripcion,
                    properties=h.parametros,
                    required=h.requeridos,
                    handler=self._manejador(h.nombre) if con_manejador else None,
                )
            )
        return esquemas

    def manejadores(self) -> dict[str, Callable]:
        return {h.nombre: self._manejador(h.nombre) for h in self._habilidades.values() if h.para_ia}

    def _manejador(self, nombre: str):
        async def manejar(params) -> None:
            resultado = await self.ejecutar(nombre, **(params.arguments or {}))
            if resultado.ok and resultado.confirmar is None and resultado.texto:
                import time as _t

                self.ultimo_hecho = (_t.monotonic(), nombre, resultado)
            if resultado.confirmar is not None:
                # Lo riesgoso nunca se hace directo: queda esperando el "sí" del usuario.
                self.pendiente = resultado.confirmar
                await params.result_callback({
                    "ok": False,
                    "necesita_confirmacion": True,
                    "pregunta": resultado.texto,
                    "instruccion": "Haz esta pregunta al usuario en una frase y espera su respuesta. "
                    "Todavía no se hizo nada; no digas que ya está hecho.",
                })
                return
            await params.result_callback(resultado.para_ia())

        manejar.__name__ = f"habilidad_{nombre}"
        return manejar
