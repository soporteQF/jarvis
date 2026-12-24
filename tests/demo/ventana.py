"""Abre la ventana de verdad (pywebview + icono junto al reloj) con una conversación de
ejemplo, revisa que la interfaz funcione y saca capturas. Lo corre GitHub Actions en Windows.

  python tests/demo/ventana.py carpeta_de_capturas
"""

import asyncio
import json
import os
import math
import sys
import time
from pathlib import Path

from jarvis.voz.compuerta import Estado

SALIDA = Path(sys.argv[1] if len(sys.argv) > 1 else "capturas")
SALIDA.mkdir(parents=True, exist_ok=True)
resultado = {"ok": False, "detalles": []}


def preparar_casa():
    import json as _json
    import tempfile

    ruta = Path(tempfile.mkdtemp()) / "casa.json"
    ruta.write_text(_json.dumps({
        "focos": [{"ip": "127.0.0.1:9", "mac": f"a8bb5000000{i}", "modulo": "ESP01_SHRGB1C_31", "cuarto_id": c}
                  for i, c in ((1, 1), (2, 1), (3, 2))],
        "nombres": {"a8bb50000001": {"cuarto": "Sala", "nombre": "Lámpara"}, "a8bb50000002": {"cuarto": "Sala"},
                    "a8bb50000003": {"cuarto": "Dormitorio"}},
        "tele": {"ip": "127.0.0.1", "nombre": "Hisense 55A6", "modelo": "55A6K", "sistema": "googletv",
                 "emparejada": True, "fabricante": "Hisense", "mac": "", "dial": ""},
    }), encoding="utf-8")
    os.environ["JARVIS_CASA"] = str(ruta)


def preparar_memoria():
    import tempfile

    os.environ["JARVIS_MEMORIA"] = str(Path(tempfile.mkdtemp()) / "memoria.db")
    from jarvis.memoria import abrir

    m = abrir()
    for texto, tipo in [("Sigue el MNQ y piensa en hora de Nueva York", "dato"),
                        ("Prefiere respuestas cortas y directas", "gusto"),
                        ("Está construyendo Atlas y Nebula", "proyecto"),
                        ("Quiere terminar su curso de inglés este mes", "pendiente")]:
        m.recordar(texto, tipo)
    m.anotar("tu", "Jarvis, ¿cuánto falta para la apertura de Nueva York?")
    m.anotar("jarvis", "Faltan 42 minutos para la apertura de Nueva York, Ana.")


async def demo(config, consola, controles):
    consola.cerebro("groq", "openai/gpt-oss-120b")
    consola.oido("Groq · Whisper grande")
    consola.bus.publicar("voz", texto="es-PE-AlexNeural")
    consola.estado(Estado.DORMIDO)
    await asyncio.sleep(0.6)
    consola.estado(Estado.ESCUCHANDO)
    import numpy as np

    grabado = consola.guardar_audio((np.sin(np.linspace(0, 2000, 16000)) * 4000).astype(np.int16).tobytes(), 16000)
    consola.tu("Jarvis, ¿cuánto falta para la apertura de Nueva York?", audio=grabado)
    consola.estado(Estado.PENSANDO)
    respuesta = "Faltan 42 minutos para la apertura de Nueva York, Ana. El MNQ viene tranquilo en premercado."
    for i in range(1, len(respuesta) + 1, 6):
        consola.jarvis_parcial(respuesta[:i])
        await asyncio.sleep(0.02)
    consola.jarvis(respuesta)
    consola.tiempos({"oído": 0.32, "turno": 0.18, "cerebro": 0.41, "voz": 0.38, "total": 1.29})
    consola.tu("Abre el proyecto nebula en VS Code")
    consola.jarvis("Abriendo Nebula en Visual Studio Code.")
    consola.atajo("", type("R", (), {"ok": True})(), 84)
    consola.tiempos({"oído": 0.3, "turno": 0.2, "cerebro": 0.0, "voz": 0.25, "total": 0.75})
    consola.estado(Estado.HABLANDO)
    t = 0.0
    while True:
        try:
            orden, valor = controles.cola.get_nowait()
            if orden == "detener":
                return
            if orden == "texto":
                consola.tu(valor)
                consola.jarvis(f"Recibido: {valor}")
        except asyncio.QueueEmpty:
            pass
        t += 0.033
        consola.niveles(voz=0.55 + 0.4 * math.sin(t * 9) * math.sin(t * 2.3))
        await asyncio.sleep(0.033)


def captura(nombre: str) -> None:
    try:
        from PIL import ImageGrab

        img = ImageGrab.grab()
        img.save(SALIDA / nombre)
        resultado["detalles"].append(f"captura {nombre}")
        if os.environ.get("GITHUB_ACTIONS"):  # también en el registro, para revisarla sin bajar archivos
            import base64
            import io

            buf = io.BytesIO()
            img.convert("RGB").save(buf, "JPEG", quality=82)
            datos = base64.b64encode(buf.getvalue()).decode()
            for i in range(0, len(datos), 4000):
                print(f"CAPTURA {nombre} {datos[i:i + 4000]}", flush=True)
    except Exception as e:  # noqa: BLE001
        resultado["detalles"].append(f"sin captura {nombre}: {e}")


def _tarjeta(js, datos) -> None:
    js(f"window.__jarvis.evento({{tipo:'tarjeta', tarjeta:{json.dumps(datos, ensure_ascii=False)}}})")


def _serie(base: float, n: int = 78) -> list[float]:
    return [round(base + 38 * math.sin(i / 9) + 22 * math.sin(i / 3.3) + i * 1.6, 2) for i in range(n)]


def nivel2(js) -> None:
    """Rediseño: orbe 3D, ventana sin marco, tarjetas, subtítulos, despertar, temas y modo mini."""
    from datetime import datetime, timedelta, timezone

    detalles = resultado["detalles"]
    paso = lambda t: print(f"PASO {t}", flush=True)  # noqa: E731  para ver en el registro dónde se quedó
    paso("nivel 2")
    detalles.append(f"orbe {js('document.body.dataset.orbe')}, vidrio {js('document.body.classList.contains(\"vidrio\")')}, "
                    f"sin marco {js('document.body.classList.contains(\"sin-marco\")')}")
    assert js("document.body.dataset.orbe") in ("3d", "2d"), "el orbe no arrancó"
    assert js("document.body.classList.contains('sin-marco')"), "la ventana no está sin marco"
    assert js("!document.getElementById('ventanaBotones').hidden"), "faltan los botones propios de la ventana"

    # Despertar: barrido de luz y subtítulo de lo que dijiste.
    js("window.__jarvis.evento({tipo:'estado', estado:'dormido'})")
    time.sleep(1.2)
    js("window.__jarvis.evento({tipo:'estado', estado:'escuchando'})")
    js("window.__jarvis.evento({tipo:'tu', texto:'Jarvis, ¿cómo va el MNQ y cuánto falta para la apertura?'})")
    time.sleep(0.45)
    assert js("document.getElementById('estela').classList.contains('activa')"), "no hubo barrido al despertar"
    assert js("document.getElementById('subtitulo').classList.contains('visible')"), "no salió el subtítulo"
    paso('captura("7-despertar')
    captura("7-despertar-y-subtitulo.png")

    ahora = datetime.now(timezone.utc)
    js("document.querySelectorAll('.msg, .nota').forEach(n => n.remove())")
    _tarjeta(js, {"tipo": "precio", "simbolo": "MNQ", "nombre": "Micro Nasdaq", "precio": 21487.25, "cambio_pct": 0.84,
                  "previo": 21308.5, "max": 21512.0, "min": 21290.75, "serie": _serie(21310), "hora": "10:42 NY"})
    _tarjeta(js, {"tipo": "apertura", "abierto": False, "objetivo": (ahora + timedelta(minutes=42, seconds=17)).isoformat(),
                  "etiqueta": "Apertura de Nueva York", "hora_local": "8:30 a. m."})
    js("window.__jarvis.evento({tipo:'estado', estado:'hablando'})")
    js("window.__jarvis.evento({tipo:'jarvis_parcial', texto:'El MNQ va en 21 487, sube 0,84 % y faltan 42 minutos para la apertura.'})")
    time.sleep(2.2)
    assert js("document.querySelectorAll('.tarjeta-v').length") == 2, "no se dibujaron las tarjetas del mercado"
    paso('captura("8-')
    captura("8-tarjetas-mercado.png")

    js("document.querySelectorAll('.msg, .nota').forEach(n => n.remove())")
    _tarjeta(js, {"tipo": "clima", "ciudad": "Cusco", "temp": 22, "sensacion": 21, "estado": "Parcialmente nublado",
                  "codigo": 2, "min": 11, "max": 24, "lluvia": 10})
    _tarjeta(js, {"tipo": "agenda", "alarmas": [
        {"tipo": "alarma", "hora": "6:00", "cuando": "mañana", "fin": None, "texto": "", "repite": "lun a vie"},
        {"tipo": "temporizador", "hora": "9:24", "cuando": "hoy", "fin": None, "texto": "café", "repite": ""}],
        "pendientes": [{"texto": "Revisar el presupuesto del mes", "cuando": "hoy 7 p. m."},
                       {"texto": "Llamar al contador", "cuando": ""}]})
    _tarjeta(js, {"tipo": "temporizador", "fin": (ahora + timedelta(minutes=7, seconds=12)).isoformat(), "total": 600,
                  "texto": "café"})
    time.sleep(1.5)
    paso('captura("9-')
    captura("9-tarjetas-dia.png")

    js("document.querySelectorAll('.msg, .nota').forEach(n => n.remove())")
    _tarjeta(js, {"tipo": "minero", "estados": {"aprobadas": 3, "en prueba": 12}, "biblioteca": 148,
                  "nuevas": [{"titulo": "Estrategia de ejemplo A"}, {"titulo": "Estrategia de ejemplo B"}],
                  "alertas": [{"titulo": "Momentum de prueba", "acumulado": -1240}],
                  "cartera": {"pf": 1.62, "sharpe": 1.9, "dd": -2310}, "corrida": "anoche 2:10 a. m."})
    time.sleep(1.2)
    assert js("document.querySelectorAll('.tarjeta-v').length") == 1, "no se dibujó la tarjeta del minero"
    paso('captura("10-')
    captura("10-tarjeta-minero.png")

    # Temas: día y trading con el botón de la barra.
    js("document.getElementById('bTema').click()")
    time.sleep(1.5)
    assert js("document.body.dataset.tema") == "dia", "no cambió al tema día"
    paso('captura("11-')
    captura("11-tema-dia.png")
    js("document.getElementById('bTema').click()")
    for _ in range(24):  # la cinta pide MNQ y MES a internet
        time.sleep(0.5)
        if js("document.querySelector('#cintaMNQ span').textContent") != "—":
            break
    cinta = js("document.querySelector('#cintaMNQ span').textContent")
    detalles.append(f"cinta MNQ {cinta}")
    assert js("document.body.dataset.tema") == "trading", "no cambió al tema trading"
    assert js("!document.getElementById('cinta').hidden"), "no salió la cinta del mercado"
    paso('captura("12-')
    captura("12-tema-trading.png")
    js("document.getElementById('bTema').click()")
    time.sleep(0.8)

    paso('# Modo mini')
    # Modo mini: solo el orbe, flotando en la esquina.
    js("document.getElementById('bMini').click()")
    time.sleep(2.5)
    assert js("document.body.classList.contains('mini')"), "no entró al modo mini"
    ancho = js("window.innerWidth")
    detalles.append(f"mini {ancho}x{js('window.innerHeight')}")
    caja = js("JSON.stringify(document.getElementById('orbeCaja').getBoundingClientRect())")
    detalles.append(f"orbe en mini {caja}")
    assert ancho < 400, f"el modo mini quedó de {ancho} px"
    assert json.loads(caja)["top"] >= 0, "el orbe se sale por arriba en el modo mini"
    paso('captura("13-')
    captura("13-modo-mini.png")
    paso('js("document.getElementById(\'b')
    js("document.getElementById('bSalirMini').click()")
    time.sleep(2)
    paso("fuera del mini")
    assert js("window.innerWidth") > 700, "no volvió del modo mini"
    paso("listo nivel 2")


def prueba(ventana, motor, salir):
    try:
        ventana.move(0, 0)
        ventana.on_top = True
        time.sleep(6)
        js = lambda c: ventana.evaluate_js(c)  # noqa: E731
        assert js("!!(window.__jarvis && window.__jarvis.listo)"), "la interfaz no cargó"
        mensajes = js("document.querySelectorAll('.msg').length")
        assert mensajes >= 4, f"solo hay {mensajes} mensajes"
        assert "Groq" in js("document.getElementById('pCerebro').textContent")
        assert js("document.getElementById('estadoTitulo').textContent") == "Hablando"
        assert js("!document.getElementById('tiempo').hidden")
        assert js("document.querySelectorAll('.escuchar').length") >= 1, "falta el botón para oír"
        assert js("document.getElementById('desconectado').hidden"), "dice reconectando estando conectado"
        time.sleep(1)
        captura("1-conversacion.png")
        js("document.getElementById('entrada').value='¿Qué hora es?';"
           "document.getElementById('redactar').requestSubmit()")
        time.sleep(1)
        assert "Recibido: ¿Qué hora es?" in js("document.getElementById('mensajes').textContent"), "no llegó lo escrito"
        js("document.getElementById('bAjustes').click()")
        for _ in range(20):  # en una máquina lenta los ajustes pueden tardar en llegar
            time.sleep(0.5)
            if js("document.querySelectorAll('#ajustesCuerpo .campo').length") > 10:
                break
        assert js("document.querySelectorAll('#ajustesCuerpo .campo').length") > 10, "ajustes vacíos"
        assert js("document.getElementById('c-audio-microfono').options.length") >= 1, "falta elegir micrófono"
        captura("2-ajustes.png")
        js("document.getElementById('bCerrarAjustes').click()")
        time.sleep(0.5)
        js("document.getElementById('bMemoria').click()")
        time.sleep(2)
        assert js("document.querySelectorAll('.recuerdo').length") >= 4, "la memoria no muestra los recuerdos"
        captura("5-memoria.png")
        js("document.getElementById('bCerrarMemoria').click()")
        time.sleep(0.5)
        js("document.getElementById('bCasa').click()")
        time.sleep(4)
        assert js("document.querySelectorAll('.cuarto').length") == 2, "el panel Casa no muestra los cuartos"
        assert js("!!document.querySelector('.tele')"), "el panel Casa no muestra la tele"
        captura("6-casa.png")
        js("document.getElementById('bCerrarCasa').click()")
        js("window.__jarvis.evento({tipo:'estado', estado:'escuchando'})")
        time.sleep(2)
        captura("3-escuchando.png")
        js("window.__jarvis.evento({tipo:'estado', estado:'pensando'})")
        time.sleep(1.5)
        captura("4-pensando.png")
        nivel2(js)
        print("PASO ocultar", flush=True)
        ventana.hide()
        time.sleep(1)
        ventana.show()
        print("PASO mostrar", flush=True)
        resultado["ok"] = True
    except Exception as e:  # noqa: BLE001
        resultado["detalles"].append(f"FALLÓ: {e!r}")
        captura("error.png")
    finally:
        salir()


if __name__ == "__main__":
    from jarvis.app.programa import correr_programa

    preparar_memoria()
    preparar_casa()
    inicio = time.time()
    correr_programa(correr=demo, prueba=prueba, tam=(1000, 690))
    resultado["segundos"] = round(time.time() - inicio, 1)
    print(json.dumps(resultado, ensure_ascii=False, indent=2))
    sys.exit(0 if resultado["ok"] else 1)
