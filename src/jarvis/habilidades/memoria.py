"""Habilidades de memoria: recordar, olvidar y buscar lo que le contaste o le pediste."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from ..config import Config
from ..memoria import TIPOS, Memoria, NoSeGuarda
from .registro import Habilidad, Registro, Resultado


def _cuando(t: float, zona: str) -> str:
    d = datetime.fromtimestamp(t, ZoneInfo(zona))
    hoy = datetime.now(ZoneInfo(zona)).date()
    dias = (hoy - d.date()).days
    dia = "hoy" if dias == 0 else "ayer" if dias == 1 else f"hace {dias} días"
    return f"{dia} a las {d:%H:%M}"


def registrar(registro: Registro, config: Config, memoria: Memoria) -> None:
    zona = config.usuario.zona_horaria

    async def recordar(texto: str, tipo: str = "dato") -> Resultado:
        try:
            r = memoria.recordar(texto, tipo)
        except NoSeGuarda as e:
            return Resultado(str(e), ok=False)
        return Resultado("Lo recordaré.", datos={"recordado": r.texto, "tipo": r.tipo})

    async def olvidar(que: str = "") -> Resultado:
        r = memoria.olvidar(que) if que.strip() else memoria.ultimo()
        if r is None:
            return Resultado("No tengo nada guardado sobre eso.", ok=False)
        return Resultado("Listo, lo olvidé.", datos={"olvidado": r.texto})

    async def olvidar_eso() -> Resultado:
        r = memoria.ultimo()
        if r is None:
            return Resultado("No guardé nada nuevo hace poco.", ok=False)
        memoria.borrar(r.id)
        return Resultado("Listo, lo olvidé.", datos={"olvidado": r.texto})

    async def buscar_en_memoria(consulta: str = "", dias: int = 14) -> Resultado:
        recuerdos = memoria.buscar(consulta) if consulta.strip() else memoria.listar()[:10]
        pedidos = memoria.buscar_historial(consulta, dias=dias)
        if not recuerdos and not pedidos:
            return Resultado("No encontré nada sobre eso en mi memoria.", ok=False)
        return Resultado(
            "Esto encontré en tu memoria.",
            datos={
                "recuerdos": [r.texto for r in recuerdos],
                "lo_que_me_pediste": [f"{_cuando(p['t'], zona)}: {p['texto']}" for p in pedidos],
            },
        )

    registro.agregar(Habilidad(
        "recordar",
        "Guarda para siempre un dato que te contó y que vale la pena saber en el futuro: sobre él, "
        "sus gustos, sus proyectos, personas de su vida o algo pendiente. Escríbelo corto y en tercera "
        "persona (por ejemplo 'Su hija se llama Ana'). Úsalo también cuando te diga 'recuerda que…'.",
        recordar,
        {"texto": {"type": "string", "description": "El dato, en una frase corta."},
         "tipo": {"type": "string", "enum": list(TIPOS), "description": "dato, gusto, proyecto, persona o pendiente"}},
        ["texto"],
    ))
    registro.agregar(Habilidad(
        "olvidar",
        "Borra de tu memoria lo que te pide olvidar. Sin 'que', borra lo último que guardaste.",
        olvidar,
        {"que": {"type": "string", "description": "De qué se trata lo que hay que olvidar."}},
    ))
    registro.agregar(Habilidad("olvidar_eso", "Olvida lo último que guardaste.", olvidar_eso, para_ia=False))
    registro.agregar(Habilidad(
        "buscar_en_memoria",
        "Busca en lo que recuerdas de él y en lo que te pidió los últimos días (por ejemplo "
        "'¿qué te pedí ayer?' o '¿te acuerdas de lo del dentista?').",
        buscar_en_memoria,
        {"consulta": {"type": "string", "description": "De qué tema buscar; vacío para lo reciente."},
         "dias": {"type": "integer", "description": "Cuántos días hacia atrás (por defecto 14)."}},
    ))
