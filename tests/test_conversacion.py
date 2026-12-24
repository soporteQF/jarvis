"""Conversación completa en modo texto, con una IA falsa que usa herramientas."""

from llm_falso import LLMFalso
from pipecat.services.openai.llm import OpenAILLMService

from jarvis.asistente import correr_texto
from jarvis.consola import Consola
from jarvis.persona import instrucciones


class ConsolaMuda(Consola):
    def __init__(self):
        super().__init__()
        self.dichos: list[str] = []

    def jarvis(self, texto):
        self.dichos.append(texto)


async def test_conversacion_con_atajos_y_herramientas(config, plataforma):
    consola = ConsolaMuda()
    async with LLMFalso() as falso:
        llm = OpenAILLMService(
            api_key="falsa", base_url=falso.url,
            settings=OpenAILLMService.Settings(model="falso", system_instruction=instrucciones(config)),
        )
        await correr_texto(
            config, consola, plataforma=plataforma, llm=llm,
            lineas=["sube el volumen", "hola", "¿me pones algo en Spotify para concentrarme?"],
        )

    # 1) Atajo: sin IA
    assert ("volumen", 60) in plataforma.acciones
    assert "Volumen al 60 por ciento." in consola.dichos
    # 2) La IA conversa
    assert any("en qué te ayudo" in d for d in consola.dichos)
    # 3) La IA usa una herramienta de verdad y responde con el resultado real
    assert ("abrir_app", "Spotify") in plataforma.acciones
    assert any("abriendo spotify" in d.lower() for d in consola.dichos)
    # La IA recibió las herramientas y la personalidad
    nombres = {t["function"]["name"] for t in falso.pedidos[0]["tools"]}
    assert {"abrir_app", "buscar_en_internet", "mercado"} <= nombres
    assert "Jarvis" in falso.pedidos[0]["messages"][0]["content"]
    # La IA nunca vio "sube el volumen": lo resolvió el atajo
    assert all("sube el volumen" not in str(p["messages"][-1]) for p in falso.pedidos)


async def test_la_ia_pide_algo_riesgoso_y_espera_tu_si(config, plataforma):
    consola = ConsolaMuda()
    async with LLMFalso() as falso:
        llm = OpenAILLMService(
            api_key="falsa", base_url=falso.url,
            settings=OpenAILLMService.Settings(model="falso", system_instruction="Eres Jarvis"),
        )
        await correr_texto(
            config, consola, plataforma=plataforma, llm=llm,
            lineas=["dime la fecha usando powershell", "sí, hazlo"],
        )
    assert any("¿Ejecuto este comando" in d for d in consola.dichos)  # preguntó primero
    assert ("powershell", "Get-Date") in plataforma.acciones  # y lo hizo solo tras el "sí"
    assert consola.dichos[-1] == "Listo."
