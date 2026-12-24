import pytest

from jarvis.enrutador import es_si, interpretar

CASOS = [
    ("Hey Jarvis, abre Spotify", "abrir", {"nombre": "spotify"}),
    ("Ábreme Visual Studio Code por favor", "abrir", {"nombre": "visual studio code"}),
    ("Oye Jarvis, ¿puedes abrir WhatsApp?", "abrir", {"nombre": "whatsapp"}),
    ("Entra a YouTube", "abrir", {"nombre": "youtube"}),
    ("Cierra Chrome", "cerrar_app", {"nombre": "chrome"}),
    ("¿Qué hora es en Nueva York?", "hora", {"lugar": "nueva york"}),
    ("Qué hora es", "hora", {"lugar": None}),
    ("Qué día es hoy", "fecha", {}),
    ("¿Cuánto falta para la apertura?", "mercado", {}),
    ("¿A qué hora abre el mercado?", "mercado", {}),
    ("Sube el volumen", "volumen", {"accion": "subir", "nivel": 10}),
    ("Súbele un poco", "volumen", {"accion": "subir", "nivel": 5}),
    ("sube el volumen 20", "volumen", {"accion": "subir", "nivel": 20}),
    ("Baja el volumen a 30", "volumen", {"accion": "poner", "nivel": 30}),
    ("Pon el volumen al cincuenta por ciento", "volumen", {"accion": "poner", "nivel": 50}),
    ("Me puedes poner el volumen al máximo", "volumen", {"accion": "poner", "nivel": 100}),
    ("Silencia", "volumen", {"accion": "silenciar"}),
    ("Pausa la música", "multimedia", {"accion": "play_pausa"}),
    ("Siguiente canción", "multimedia", {"accion": "siguiente"}),
    ("Canción anterior", "multimedia", {"accion": "anterior"}),
    ("Pon lofi hip hop en YouTube", "buscar_youtube", {"consulta": "lofi hip hop", "reproducir": True}),
    ("Busca precio del oro en Google", "buscar_google", {"consulta": "precio del oro"}),
    ("Qué clima hace en Lima", "clima", {"ciudad": "lima"}),
    ("¿Va a llover hoy?", "clima", {"ciudad": None}),
    ("Bloquea la computadora", "bloquear_pc", {}),
    ("Apaga la computadora", "apagar_pc", {"reiniciar": False}),
    ("Reinicia la laptop", "apagar_pc", {"reiniciar": True}),
    ("Cancela el apagado", "cancelar_apagado", {}),
    ("Gracias Jarvis", "dormir", {}),
    ("Eso es todo", "dormir", {}),
    ("Para", "callar", {}),
]


@pytest.mark.parametrize("frase,habilidad,argumentos", CASOS)
def test_entiende(frase, habilidad, argumentos):
    i = interpretar(frase)
    assert i is not None, frase
    assert i.habilidad == habilidad
    assert i.argumentos == argumentos


@pytest.mark.parametrize("frase", [
    "¿Quién ganó el partido de ayer?",
    "Explícame qué es el VWAP",
    "Dame una idea para un reel de Orion",
    "baja el archivo del drive",
    "",
])
def test_lo_demas_va_a_la_ia(frase):
    assert interpretar(frase) is None


def test_si():
    assert es_si("Sí, hazlo")
    assert es_si("dale")
    assert not es_si("no")
    assert not es_si("mejor no")
