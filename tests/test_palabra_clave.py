from conftest import MODELOS, leer_wav, requiere_modelos

import numpy as np


def _puntaje(detector, audio):
    silencio = np.zeros(16000, dtype=np.int16)
    audio = np.concatenate([silencio, audio, silencio])
    mejor = 0.0
    for i in range(0, len(audio), 512):  # 32 ms, como llega del micrófono
        mejor = max(mejor, detector.procesar(audio[i : i + 512].tobytes()).puntaje)
    return mejor


@requiere_modelos
def test_detecta_hey_jarvis():
    from jarvis.voz.palabra_clave import DetectorPalabraClave

    d = DetectorPalabraClave(MODELOS / "palabra")
    assert _puntaje(d, leer_wav("hey_jarvis.wav")) > 0.8


@requiere_modelos
def test_no_se_activa_con_otra_frase():
    from jarvis.voz.palabra_clave import DetectorPalabraClave

    d = DetectorPalabraClave(MODELOS / "palabra")
    assert _puntaje(d, leer_wav("frase_normal.wav")) < 0.2


@requiere_modelos
def test_es_liviano():
    import time

    from jarvis.voz.palabra_clave import DetectorPalabraClave

    d = DetectorPalabraClave(MODELOS / "palabra")
    audio = np.zeros(16000 * 5, dtype=np.int16)
    inicio = time.perf_counter()
    d.procesar(audio.tobytes())
    por_segundo = (time.perf_counter() - inicio) / 5
    assert por_segundo < 0.25  # menos de un 25% de un núcleo, en la nube suele ser ~3%
