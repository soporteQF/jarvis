"""Una duda de medio segundo en medio de la frase ya no la parte en dos turnos, y Jarvis no espera 3 s
cuando cree que faltaba algo. Antes (detector a 0,3 s y espera de 3 s): 7 de 15 frases partidas y una
espera peor de 3,5 s."""

import pytest
from conftest import MODELOS

hay_kokoro = (MODELOS / "kokoro" / "kokoro-v1.0.onnx").exists()


@pytest.mark.skipif(not hay_kokoro, reason="falta Kokoro para generar la voz de prueba")
async def test_frases_con_duda_no_se_parten_y_no_hay_esperas_largas():
    from evaluacion.turnos import medir

    from jarvis.asistente import PARAMETROS_VAD
    from jarvis.voz.turnos import estrategias_de_turno

    r = await medir(PARAMETROS_VAD, estrategias_de_turno, frases=[
        "Abre Chrome | y busca vuelos baratos a Cusco.", "Apaga las luces | de la sala.", "¿Qué hora es?",
        "Cierra Spotify.",
    ])
    assert r["cortes"] == 0, r["filas"]
    assert r["sin_turno"] == 0
    assert r["peor"] < 2.4, r["filas"]
