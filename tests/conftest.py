import os
import wave
from pathlib import Path

import numpy as np
import pytest

from jarvis.config import Config, cargar
from jarvis.plataforma.simulada import PlataformaSimulada

DATOS = Path(__file__).parent / "datos"
MODELOS = Path(os.environ.get("JARVIS_MODELOS", Path(__file__).resolve().parents[1] / "modelos"))


def leer_wav(nombre: str) -> np.ndarray:
    with wave.open(str(DATOS / nombre)) as w:
        assert w.getframerate() == 16000
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)


@pytest.fixture
def config(tmp_path) -> Config:
    c = cargar(tmp_path / "no-existe.yaml")
    c.carpeta_modelos = MODELOS
    return c


@pytest.fixture
def plataforma() -> PlataformaSimulada:
    return PlataformaSimulada()


def hay_modelos_palabra() -> bool:
    return all((MODELOS / "palabra" / f"{n}.onnx").exists()
               for n in ("melspectrogram", "embedding_model", "hey_jarvis_v0.1"))


requiere_modelos = pytest.mark.skipif(not hay_modelos_palabra(), reason="faltan modelos: jarvis descargar")


@pytest.fixture(autouse=True)
def memoria_de_prueba(tmp_path, monkeypatch):
    """Cada prueba con su propia memoria vacía (nunca la de la laptop)."""
    monkeypatch.setenv("JARVIS_MEMORIA", str(tmp_path / "memoria.db"))


@pytest.fixture(autouse=True)
def casa_de_prueba(tmp_path, monkeypatch):
    """Ninguna prueba toca los focos ni la tele de verdad."""
    monkeypatch.setenv("JARVIS_CASA", str(tmp_path / "casa.json"))


@pytest.fixture(autouse=True)
def agenda_de_prueba(tmp_path, monkeypatch):
    """Ninguna prueba toca tus alarmas, recordatorios ni lo que te contó del minero."""
    monkeypatch.setenv("JARVIS_AGENDA", str(tmp_path / "agenda.db"))
    monkeypatch.setenv("JARVIS_MINERO", str(tmp_path / "minero.json"))
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
