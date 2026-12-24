"""Pruebas de las acciones reales en Windows (corren en GitHub Actions, windows-latest)."""

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="solo en Windows")


def test_lista_las_apps_del_menu_inicio():
    from jarvis.plataforma.windows import PlataformaWindows

    apps = PlataformaWindows().listar_apps()
    print(f"{len(apps)} apps, por ejemplo: {[a.nombre for a in apps[:8]]}")
    assert isinstance(apps, list)


def test_abre_y_cierra_el_bloc_de_notas():
    import time

    from jarvis.plataforma.windows import PlataformaWindows

    p = PlataformaWindows()
    assert p.abrir("notepad.exe")
    time.sleep(3)
    cerradas = p.cerrar("notepad")
    print(f"ventanas cerradas: {cerradas}")
    assert isinstance(cerradas, int)


def test_abrir_algo_que_no_existe_dice_que_no():
    from jarvis.plataforma.windows import PlataformaWindows

    assert PlataformaWindows().abrir("programa-que-no-existe-jarvis.exe") is False


def test_volumen_no_explota():
    from jarvis.plataforma.windows import PlataformaWindows

    p = PlataformaWindows()
    print(f"volumen: {p.volumen()}")  # en un servidor sin tarjeta de sonido puede ser None


async def test_buscador_encuentra_apps_reales(config):
    from jarvis.habilidades.sistema import BuscadorApps
    from jarvis.plataforma.windows import PlataformaWindows

    b = BuscadorApps(config, PlataformaWindows())
    apps = await b.apps()
    if apps:
        primera = apps[0].nombre
        encontrada = await b.buscar(primera.lower())
        assert encontrada is not None


def test_librerias_de_windows_cargan():
    import comtypes  # noqa: F401
    import pyaudio  # noqa: F401
    import pycaw  # noqa: F401
    from pipecat.transports.local.audio import LocalAudioTransport  # noqa: F401


@pytest.mark.xfail(strict=False, reason="depende de que el servidor tenga un escritorio activo")
def test_manos_en_el_bloc_de_notas():
    import time

    from jarvis.plataforma.windows import PlataformaWindows

    p = PlataformaWindows()
    assert p.manos_disponibles()
    p.abrir("notepad.exe")
    time.sleep(3)
    print("ventanas:", p.ventanas()[:10])
    p.enfocar_ventana("Bloc de notas") or p.enfocar_ventana("Notepad")
    time.sleep(1)
    titulo, elementos = p.ver_pantalla()
    print("título:", titulo)
    print("\n".join(e.linea() for e in elementos[:20]))
    assert p.escribir("hola jarvis")
    time.sleep(1)
    _, elementos = p.ver_pantalla()
    texto = " ".join(e.valor + " " + e.nombre for e in elementos)
    print("después de escribir:", texto[:300])
    assert "hola jarvis" in texto.lower()
    p.teclas("ctrl+a")
    p.teclas("delete")
    p.cerrar("notepad")


def test_terminal_codificada_no_se_rompe_con_signos():
    import base64

    comando = ["claude", "arregla el login & 'quita' el bug; \"ya\" | más"]
    script = "& " + " ".join("'" + a.replace("'", "''") + "'" for a in comando)
    vuelta = base64.b64decode(base64.b64encode(script.encode("utf-16-le"))).decode("utf-16-le")
    assert vuelta == script


async def test_descargas_de_verdad_y_ultimo_archivo(config):
    """La carpeta Descargas real (Known Folder) y el último archivo, sin abrir nada de verdad."""
    import time as _t

    from jarvis.habilidades.fabrica import crear_registro
    from jarvis.plataforma.windows import PlataformaWindows

    class SinAbrir(PlataformaWindows):
        def __init__(self):
            super().__init__()
            self.abiertos = []

        def abrir_ruta(self, ruta):
            self.abiertos.append(ruta)
            return True

    plat = SinAbrir()
    descargas = plat.carpeta_conocida("descargas")
    assert descargas is not None and descargas.is_dir(), descargas
    for clave in ("documentos", "escritorio"):
        assert plat.carpeta_conocida(clave) is not None, clave
    nuevo = descargas / f"prueba_jarvis_{int(_t.time())}.txt"
    nuevo.write_text("hola")
    try:
        registro, _ = crear_registro(config, plat)
        r = await registro.ejecutar("abrir_archivo", ultimo=True, carpeta="descargas", periodo="hoy")
        assert r.ok, r.texto
        assert plat.abiertos[-1] == str(nuevo)
        r = await registro.ejecutar("abrir_carpeta", carpeta="descargas")
        assert r.ok and plat.abiertos[-1] == str(descargas)
    finally:
        nuevo.unlink()


def test_ocr_de_windows_lee_texto():
    from PIL import Image, ImageDraw, ImageFont

    from jarvis.plataforma import vista_windows as v

    img = Image.new("RGB", (900, 200), "white")
    d = ImageDraw.Draw(img)
    try:
        fuente = ImageFont.truetype("arial.ttf", 48)
    except OSError:
        fuente = ImageFont.load_default(size=48)
    d.text((40, 60), "Downloads Documents", fill="black", font=fuente)
    palabras = v.leer_texto(img)
    if palabras is None:
        pytest.skip("Este Windows no tiene OCR instalado")
    textos = [p.texto.lower() for p in palabras]
    print("OCR:", textos)
    assert any("download" in t for t in textos)
    from jarvis.habilidades.manos import buscar_texto

    x, y, _ = buscar_texto(palabras, "documents")
    assert 300 < x < 900 and 50 < y < 150


def test_clic_en_un_punto_y_captura():
    from jarvis.plataforma import vista_windows as v

    img = v.captura()
    assert img.width > 500 and img.height > 300
    v.clic_en(img.width // 2, img.height // 2, "izquierdo")
    assert v.cursor() == (img.width // 2, img.height // 2)


def test_ojos_en_el_bloc_de_notas():
    """Escribe en el Bloc de notas, lo encuentra en pantalla por OCR y maneja la ventana."""
    import subprocess
    import time as _t

    from jarvis.habilidades.manos import buscar_texto
    from jarvis.plataforma import vista_windows as v
    from jarvis.plataforma.windows import PlataformaWindows

    plat = PlataformaWindows()
    proc = subprocess.Popen(["notepad.exe"])
    try:
        for _ in range(20):
            _t.sleep(0.5)
            if plat.enfocar_ventana("Notepad") or plat.enfocar_ventana("Bloc de notas"):
                break
        _t.sleep(1)
        plat.escribir("Jarvis lee pantallas")
        _t.sleep(0.8)
        assert plat.ventana_accion("maximizar") is not None
        _t.sleep(0.8)
        palabras = plat.leer_texto(plat.captura())
        if palabras is not None:
            print("OCR bloc:", [p.texto for p in palabras][:40])
            assert buscar_texto(palabras, "lee pantallas") is not None
        assert plat.ventana_accion("minimizar") is not None
    finally:
        proc.kill()
        subprocess.run(["taskkill", "/IM", "notepad.exe", "/F"], capture_output=True)


def test_ajustes_portapapeles_y_papelera(tmp_path):
    import winreg

    from jarvis.plataforma import vista_windows as v
    from jarvis.plataforma.windows import PlataformaWindows

    plat = PlataformaWindows()
    assert plat.copiar("hola desde jarvis")
    assert plat.leer_portapapeles() == "hola desde jarvis"
    print("brillo:", plat.brillo())  # en una máquina virtual puede no haber control de brillo
    clave = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, clave) as k:
            antes = winreg.QueryValueEx(k, "AppsUseLightTheme")[0]
    except OSError:
        antes = 1
    try:
        winreg.CreateKey(winreg.HKEY_CURRENT_USER, clave).Close()
        assert plat.modo_oscuro(True)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, clave) as k:
            assert winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    finally:
        plat.modo_oscuro(antes == 0)
    archivo = tmp_path / "borrame.txt"
    archivo.write_text("x")
    assert v.a_la_papelera(str(archivo))
    assert not archivo.exists()


def test_navegadores_instalados_y_apps_registradas():
    from jarvis.plataforma.windows import PlataformaWindows

    plat = PlataformaWindows()
    lista = plat.navegadores()
    print("Navegadores:", [(n.nombre, n.predeterminado) for n in lista])
    assert any(n.nombre == "Edge" for n in lista)
    assert all(n.exe.lower().endswith(".exe") for n in lista)
    extra = PlataformaWindows._apps_registradas(set())
    print("App Paths:", [a.nombre for a in extra][:15])
    assert all(a.id.lower().endswith(".exe") for a in extra)


def test_copiar_con_atajos_en_el_bloc_de_notas():
    """Lo que usa Jarvis para saber la dirección de la pestaña: atajos que copian y portapapeles intacto."""
    import subprocess
    import time as _t

    from jarvis.plataforma.windows import PlataformaWindows

    plat = PlataformaWindows()
    plat.copiar("lo que Ana tenía copiado")
    proc = subprocess.Popen(["notepad.exe"])
    try:
        for _ in range(20):
            _t.sleep(0.5)
            if plat.enfocar_ventana("Notepad") or plat.enfocar_ventana("Bloc de notas"):
                break
        _t.sleep(1)
        plat.escribir("https://ejemplo.pe/nota")
        _t.sleep(0.5)
        copiado = plat._manos().copiar_con("ctrl+a", "ctrl+c")
        assert copiado == "https://ejemplo.pe/nota"
        assert plat.leer_portapapeles() == "lo que Ana tenía copiado"
    finally:
        proc.kill()
        subprocess.run(["taskkill", "/IM", "notepad.exe", "/F"], capture_output=True)


def test_despertar_la_laptop_para_una_alarma():
    """La tarea programada que despierta la laptop suspendida, de verdad, y luego se quita."""
    from datetime import datetime, timedelta

    from jarvis.plataforma.windows import PlataformaWindows, _powershell

    plat = PlataformaWindows()
    cuando = datetime.now() + timedelta(days=2)
    assert plat.programar_despertar("jarvis-prueba-ci", cuando, "laborables")
    try:
        datos = _powershell("(Get-ScheduledTask -TaskPath '\\Jarvis\\' -TaskName 'jarvis-prueba-ci').Settings.WakeToRun")
        assert datos.strip().lower() == "true", datos
    finally:
        assert plat.quitar_despertar("jarvis-prueba-ci")
    quedan = _powershell("Get-ScheduledTask -TaskPath '\\Jarvis\\' -TaskName 'jarvis-prueba-ci' -ErrorAction SilentlyContinue")
    assert not quedan.strip()
    assert not plat.programar_despertar("nombre raro; rm", cuando)


def test_timbre_de_alarma_suena_y_para():
    import time as _t

    from jarvis.plataforma.windows import PlataformaWindows

    plat = PlataformaWindows()
    try:
        assert plat.sonar_alarma(True)
    except RuntimeError as e:  # una máquina virtual sin tarjeta de sonido
        pytest.skip(f"sin sonido: {e}")
    _t.sleep(0.5)
    assert plat.sonar_alarma(False)
