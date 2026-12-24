"""Arma cada cerebro de verdad (sin internet ni llave real): así un error de nombres o de
ajustes en la fábrica se ve en las pruebas y no al abrir Jarvis."""

import pytest

from jarvis.cerebro import fabrica
from jarvis.cerebro.resiliente import CerebroResiliente
from jarvis.config import Config


@pytest.mark.parametrize(
    "motor,modelo,variable",
    [
        ("groq", "openai/gpt-oss-120b", "GROQ_API_KEY"),
        ("groq", "llama-3.3-70b-versatile", "GROQ_API_KEY"),
        ("gemini", "gemini-3.5-flash-lite", "GEMINI_API_KEY"),
        ("openrouter", "algo/modelo", "OPENROUTER_API_KEY"),
        ("openai", "gpt-5-mini", "OPENAI_API_KEY"),
    ],
)
def test_crea_cerebro_compatible_openai(monkeypatch, motor, modelo, variable):
    monkeypatch.setenv(variable, "llave-de-prueba")
    llm = fabrica.crear_llm(Config(), "Eres Jarvis.", motor=motor, modelo=modelo)
    assert isinstance(llm, CerebroResiliente)
    params = llm.build_chat_completion_params({"messages": [], "tools": None, "tool_choice": None})
    assert params["model"] == modelo
    assert ("reasoning_effort" in params) == ("gpt-oss" in modelo)


def test_crea_cerebro_ollama():
    assert fabrica.crear_llm(Config(), "Eres Jarvis.", motor="ollama", modelo="qwen3:8b") is not None


def test_crea_cerebro_anthropic(monkeypatch):
    pytest.importorskip("anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "llave-de-prueba")
    assert fabrica.crear_llm(Config(), "Eres Jarvis.", motor="anthropic", modelo="claude-haiku-5-5") is not None


def test_sin_llave_avisa_en_vez_de_romperse(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(fabrica.FaltaLlave):
        fabrica.crear_llm(Config(), "Eres Jarvis.", motor="groq", modelo="openai/gpt-oss-120b")
