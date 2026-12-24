from jarvis.texto import normalizar, numero, para_voz


def test_normalizar():
    assert normalizar("¡Ábreme SPOTIFY, por favor!") == "abreme spotify por favor"
    assert normalizar("volumen al 50%") == "volumen al 50%"


def test_numero():
    assert numero("al 70%") == 70
    assert numero("cincuenta") == 50
    assert numero("treinta y cinco") == 35
    assert numero("al máximo") == 100
    assert numero("nada") is None


def test_para_voz_quita_formato():
    assert para_voz("**Hola** 😀 mira https://x.com") == "Hola mira"
