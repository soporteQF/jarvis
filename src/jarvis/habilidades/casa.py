"""Habilidades de la casa: luces WiZ y la tele."""

from __future__ import annotations

from ..casa.wiz import COLORES, ESCENAS
from ..config import Config
from .registro import Habilidad, Registro, Resultado


def registrar(registro: Registro, config: Config, hogar=None) -> None:
    def casa():
        if hogar is not None:
            return hogar
        from ..casa.hogar import abrir

        return abrir()

    async def luces(accion: str = "prender", donde: str = "", brillo: int | None = None,
                    color: str = "", escena: str = "") -> Resultado:
        texto, ok = await casa().luces(accion, donde or None, brillo, color or None, escena or None)
        return Resultado(texto, ok=ok)

    async def tele(accion: str, app: str = "", cantidad: int | None = None) -> Resultado:
        texto, ok = await casa().tele_accion(accion, app or None, cantidad)
        return Resultado(texto, ok=ok)

    async def fire_tv(accion: str, app: str = "", cantidad: int | None = None) -> Resultado:
        texto, ok = await casa().firetv_accion(accion, app or None, cantidad)
        return Resultado(texto, ok=ok)

    async def buscar_dispositivos() -> Resultado:
        r = await casa().buscar()
        partes = [f"{r['focos']} focos" if r["focos"] != 1 else "1 foco"]
        if r["tele"]:
            partes.append(f"la tele {r['tele']}")
        if r.get("firetv"):
            partes.append("el Fire TV")
        return Resultado("Encontré " + " y ".join(partes) + ".", datos=r)

    async def codigo_tele(codigo: str = "") -> Resultado:
        texto, ok = await casa().emparejar(codigo or None)
        return Resultado(texto, ok=ok)

    registro.agregar(Habilidad(
        "luces",
        "Controla los focos WiZ de la casa: prender, apagar o alternar; brillo de 10 a 100; color; o una escena. "
        "'donde' es el cuarto o el foco (vacío = todos).",
        luces,
        {"accion": {"type": "string", "enum": ["prender", "apagar", "alternar"]},
         "donde": {"type": "string", "description": "Cuarto o foco, por ejemplo 'sala'. Vacío para todos."},
         "brillo": {"type": "integer", "description": "Porcentaje de 10 a 100."},
         "color": {"type": "string", "description": "Color en español: " + ", ".join(COLORES) + ", blanco cálido, blanco frío."},
         "escena": {"type": "string", "description": "Escena: " + ", ".join(list(ESCENAS)[:20]) + "…"}},
        ["accion"],
    ))
    registro.agregar(Habilidad(
        "tele",
        "Controla la tele Hisense (Google TV) de la casa. Si el usuario dice Fire TV, Fire Stick o 'el Amazon', usa fire_tv. "
        "Acciones: prender, apagar, abrir una app (Netflix, YouTube, Prime Video, Disney, Max, Spotify), "
        "subir, bajar, silenciar o poner el volumen en un número, y teclas: inicio, atras, pausa.",
        tele,
        {"accion": {"type": "string", "enum": ["prender", "apagar", "abrir", "subir", "bajar", "silenciar", "volumen",
                                               "inicio", "atras", "pausa", "hdmi 1", "hdmi 2", "hdmi 3"]},
         "app": {"type": "string"}, "cantidad": {"type": "integer"}},
        ["accion"],
    ))
    registro.agregar(Habilidad(
        "fire_tv",
        "Controla el Fire TV de Amazon: prender, apagar, abrir una app (Netflix, YouTube, Prime Video, Disney, Max, "
        "Spotify, Twitch o cualquiera instalada), subir o bajar el volumen, silenciar, y teclas: inicio, atras, pausa, "
        "play, siguiente, anterior, arriba, abajo, izquierda, derecha, ok, adelantar, retroceder.",
        fire_tv,
        {"accion": {"type": "string", "enum": ["prender", "apagar", "abrir", "subir", "bajar", "silenciar", "inicio",
                                               "atras", "pausa", "play", "siguiente", "anterior", "arriba", "abajo",
                                               "izquierda", "derecha", "ok", "adelantar", "retroceder", "buscar"]},
         "app": {"type": "string"}, "cantidad": {"type": "integer"}},
        ["accion"],
    ))
    registro.agregar(Habilidad(
        "buscar_dispositivos", "Busca de nuevo los focos y la tele en el wifi de la casa.", buscar_dispositivos,
    ))
    registro.agregar(Habilidad(
        "codigo_tele", "Enlaza la tele Google TV con el código que muestra en pantalla.", codigo_tele,
        {"codigo": {"type": "string"}}, para_ia=False,
    ))
