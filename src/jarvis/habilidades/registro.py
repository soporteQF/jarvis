"""Registro de habilidades, compartido por el enrutador rápido y la IA."""

from __future__ import annotations

import inspect
import re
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
    habilidad: str = ""  # quién lo resolvió (para el diagnóstico)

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


# Acciones cuyo resultado ya es la respuesta ("Abriendo Spotify.", "Luces prendidas."). Si el pedido era de un
# solo paso, Jarvis lo dice directo y no le pide a la IA una segunda vuelta solo para repetirlo: ahorra
# 0,5 a 1,5 s por pedido y la mitad de los pedidos del cupo gratis de la nube.
SE_EXPLICAN_SOLAS = {
    "abrir_app", "cerrar_app", "volumen", "multimedia", "abrir_sitio", "buscar_google", "buscar_youtube",
    "abrir_carpeta", "abrir_archivo", "crear_carpeta", "ventana", "abrir_ajuste", "brillo", "modo_oscuro",
    "captura_pantalla", "luces", "tele", "fire_tv", "poner_alarma", "temporizador", "quitar_alarma",
    "apagar_alarma", "posponer_alarma", "recordar_algo", "terminar_pendiente", "borrar_recordatorio",
    "abrir_proyecto", "abrir", "cambiar_ventana", "recordar", "olvidar", "bloquear_pc", "cancelar_apagado",
    "abrir_en_navegador", "codigo_tele",
}
_VARIOS_PASOS = re.compile(r"(,|;|\by\b|\bluego\b|\bdespu[eé]s\b|\bentonces\b|\bpara que\b|\bhasta\b)", re.I)


def un_solo_paso(contexto) -> bool:
    """¿El último pedido del usuario era de una sola cosa? (si trae "y luego…", la IA tiene que seguir)."""
    try:
        for m in reversed(contexto.get_messages()):
            if isinstance(m, dict) and m.get("role") == "user":
                texto = m.get("content")
                texto = texto if isinstance(texto, str) else " ".join(
                    p.get("text", "") for p in texto or [] if isinstance(p, dict))
                return not _VARIOS_PASOS.search(texto)
    except Exception:  # noqa: BLE001
        pass
    return False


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
        # Lo que Jarvis dice directo, sin segunda vuelta de la IA (por id de llamada).
        self.para_decir: dict[str, str] = {}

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
        # Siempre en el mismo orden y con las de siempre primero: así el comienzo del pedido es idéntico de
        # un turno a otro y la nube lo reutiliza de su caché (lo cacheado no cuenta para el límite gratis).
        from .seleccion import NUCLEO

        habilidades = sorted(self._habilidades.values(), key=lambda h: self.grupos.get(h.nombre, "general") not in NUCLEO)
        for h in habilidades:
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
            if (nombre in SE_EXPLICAN_SOLAS and resultado.ok and resultado.texto and resultado.control is None
                    and un_solo_paso(getattr(params, "context", None))):
                from pipecat.frames.frames import FunctionCallResultProperties

                self.para_decir[params.tool_call_id] = resultado.texto
                await params.result_callback(resultado.para_ia(),
                                             properties=FunctionCallResultProperties(run_llm=False))
                return
            await params.result_callback(resultado.para_ia())

        manejar.__name__ = f"habilidad_{nombre}"
        return manejar
