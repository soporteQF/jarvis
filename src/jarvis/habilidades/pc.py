"""La laptop en sí: ventanas, ajustes de Windows, brillo, modo oscuro, portapapeles,
capturas y cómo está la PC (batería, memoria, disco)."""

from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path

from rapidfuzz import fuzz, process

from ..config import Config
from ..plataforma import Plataforma
from ..texto import normalizar
from .registro import Habilidad, Registro, Resultado

# Páginas de Configuración de Windows (ms-settings:) y programas del sistema.
AJUSTES = {
    "configuracion": "ms-settings:", "ajustes": "ms-settings:",
    "wifi": "ms-settings:network-wifi", "red": "ms-settings:network-status", "internet": "ms-settings:network-status",
    "bluetooth": "ms-settings:bluetooth", "dispositivos": "ms-settings:connecteddevices",
    "pantalla": "ms-settings:display", "monitor": "ms-settings:display", "resolucion": "ms-settings:display",
    "luz nocturna": "ms-settings:nightlight", "sonido": "ms-settings:sound", "audio": "ms-settings:sound",
    "microfono": "ms-settings:sound", "notificaciones": "ms-settings:notifications",
    "no molestar": "ms-settings:notifications", "concentracion": "ms-settings:quiethours",
    "energia": "ms-settings:powersleep", "suspension": "ms-settings:powersleep", "bateria": "ms-settings:batterysaver",
    "actualizaciones": "ms-settings:windowsupdate", "windows update": "ms-settings:windowsupdate",
    "fondo": "ms-settings:personalization-background", "fondo de pantalla": "ms-settings:personalization-background",
    "colores": "ms-settings:colors", "temas": "ms-settings:themes", "personalizacion": "ms-settings:personalization",
    "barra de tareas": "ms-settings:taskbar", "pantalla de bloqueo": "ms-settings:lockscreen",
    "aplicaciones": "ms-settings:appsfeatures", "programas": "ms-settings:appsfeatures",
    "apps de inicio": "ms-settings:startupapps", "inicio": "ms-settings:startupapps",
    "aplicaciones predeterminadas": "ms-settings:defaultapps", "almacenamiento": "ms-settings:storagesense",
    "disco": "ms-settings:storagesense", "mouse": "ms-settings:mousetouchpad", "raton": "ms-settings:mousetouchpad",
    "touchpad": "ms-settings:devices-touchpad", "teclado": "ms-settings:typing", "idioma": "ms-settings:regionlanguage",
    "region": "ms-settings:regionlanguage", "fecha y hora": "ms-settings:dateandtime", "hora": "ms-settings:dateandtime",
    "privacidad": "ms-settings:privacy", "camara": "ms-settings:privacy-webcam", "ubicacion": "ms-settings:privacy-location",
    "impresoras": "ms-settings:printers", "vpn": "ms-settings:network-vpn", "proxy": "ms-settings:network-proxy",
    "cuentas": "ms-settings:yourinfo", "accesibilidad": "ms-settings:easeofaccess", "seguridad": "windowsdefender:",
    "antivirus": "windowsdefender:", "acerca de": "ms-settings:about", "sistema": "ms-settings:about",
    "proyectar": "ms-settings:project", "multitarea": "ms-settings:multitasking",
    "administrador de tareas": "taskmgr", "panel de control": "control", "administrador de dispositivos": "devmgmt.msc",
    "papelera": "shell:RecycleBinFolder", "papelera de reciclaje": "shell:RecycleBinFolder",
}


def registrar(registro: Registro, config: Config, plataforma: Plataforma) -> None:
    async def ventana(accion: str, nombre: str = "") -> Resultado:
        a = normalizar(accion)
        a = {"minimiza": "minimizar", "maximiza": "maximizar", "cierra": "cerrar", "restaura": "restaurar",
             "mostrar escritorio": "escritorio", "ir al escritorio": "escritorio"}.get(a, a)
        hecho = await asyncio.to_thread(plataforma.ventana_accion, a, nombre)
        if not hecho:
            return Resultado(f"No encontré la ventana {nombre}." if nombre else "No pude hacerlo.", ok=False)
        dichos = {"minimizar": "Minimicé", "maximizar": "Maximicé", "restaurar": "Restauré", "cerrar": "Cerré",
                  "izquierda": "Puse a la izquierda", "derecha": "Puse a la derecha"}
        if a == "escritorio":
            return Resultado("Listo, el escritorio.")
        return Resultado(f"{dichos.get(a, 'Listo:')} {hecho}.")

    async def abrir_ajuste(cual: str) -> Resultado:
        n = normalizar(cual).replace("configuracion de ", "").replace("ajustes de ", "").strip()
        mejor = process.extractOne(n, list(AJUSTES), scorer=fuzz.WRatio, score_cutoff=80)
        if not mejor:
            return Resultado(f"No conozco el ajuste {cual}. Puedo abrir la Configuración.", ok=False)
        ok = await asyncio.to_thread(plataforma.abrir, AJUSTES[mejor[0]])
        return Resultado(f"Abriendo {mejor[0]}." if ok else "No pude abrirlo.", ok=ok)

    async def brillo(nivel: int | None = None, accion: str = "") -> Resultado:
        actual = await asyncio.to_thread(plataforma.brillo)
        a = normalizar(accion)
        if nivel is None and not a:
            return Resultado(f"El brillo está en {actual}%." if actual is not None else "No pude leer el brillo.",
                             ok=actual is not None)
        if nivel is None:
            base = actual if actual is not None else 50
            nivel = base + (20 if a.startswith(("sub", "mas", "aument")) else -20)
        nivel = max(5, min(100, int(nivel)))
        ok = await asyncio.to_thread(plataforma.poner_brillo, nivel)
        return Resultado(f"Brillo al {nivel}%." if ok else "Esta pantalla no deja cambiar el brillo desde Windows.",
                         ok=ok)

    async def modo_oscuro(activar: bool = True) -> Resultado:
        ok = await asyncio.to_thread(plataforma.modo_oscuro, bool(activar))
        return Resultado(("Modo oscuro activado." if activar else "Modo claro activado.") if ok else "No pude cambiarlo.",
                         ok=ok)

    async def leer_portapapeles() -> Resultado:
        texto = await asyncio.to_thread(plataforma.leer_portapapeles)
        if not texto.strip():
            return Resultado("El portapapeles no tiene texto.", ok=False)
        return Resultado("Esto es lo que copiaste.", datos={"texto": texto[:4000]})

    async def captura_pantalla() -> Resultado:
        imagen = await asyncio.to_thread(plataforma.captura)
        if imagen is None:
            return Resultado("No pude capturar la pantalla.", ok=False)
        base = plataforma.carpeta_conocida("imagenes") or Path.home()
        carpeta = Path(base) / "Capturas de Jarvis"
        carpeta.mkdir(parents=True, exist_ok=True)
        ruta = carpeta / f"captura {datetime.now():%Y-%m-%d %H.%M.%S}.png"
        await asyncio.to_thread(imagen.save, ruta)
        return Resultado("Guardé la captura en Imágenes, Capturas de Jarvis.", datos={"ruta": str(ruta)})

    async def estado_pc() -> Resultado:
        try:
            import psutil
        except ImportError:
            return Resultado("No puedo leer el estado de la PC.", ok=False)

        def leer():
            datos = {"cpu": psutil.cpu_percent(interval=0.5), "memoria": psutil.virtual_memory().percent}
            bateria = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
            if bateria:
                datos["bateria"] = round(bateria.percent)
                datos["cargando"] = bool(bateria.power_plugged)
            disco = psutil.disk_usage(str(Path.home().anchor or "/"))
            datos["disco_libre_gb"] = round(disco.free / 1e9)
            procesos = []
            for p in psutil.process_iter(["name", "memory_info"]):
                try:
                    procesos.append((p.info["memory_info"].rss, p.info["name"]))
                except Exception:  # noqa: BLE001
                    continue
            agrupado: dict[str, int] = {}
            for rss, nombre in procesos:
                agrupado[nombre] = agrupado.get(nombre, 0) + rss
            datos["mas_memoria"] = [f"{n} ({r / 1e9:.1f} GB)" for n, r in
                                    sorted(agrupado.items(), key=lambda x: -x[1])[:3]]
            return datos

        d = await asyncio.to_thread(leer)
        partes = []
        if "bateria" in d:
            partes.append(f"batería al {d['bateria']}%" + (" cargando" if d["cargando"] else ""))
        partes.append(f"memoria al {d['memoria']:.0f}%")
        partes.append(f"procesador al {d['cpu']:.0f}%")
        partes.append(f"{d['disco_libre_gb']} GB libres en el disco")
        return Resultado("Tienes " + ", ".join(partes) + ".", datos=d)

    s = {"type": "string"}
    registro.agregar(Habilidad(
        "ventana", "Maneja ventanas: minimizar, maximizar, restaurar, cerrar, izquierda, derecha (la acomoda en media "
        "pantalla) o escritorio (minimiza todo). Sin nombre actúa sobre la ventana activa.", ventana,
        {"accion": {"type": "string", "enum": ["minimizar", "maximizar", "restaurar", "cerrar", "izquierda",
                                               "derecha", "escritorio"]}, "nombre": s}, ["accion"]))
    registro.agregar(Habilidad(
        "abrir_ajuste", "Abre una página de la Configuración de Windows: wifi, bluetooth, pantalla, sonido, "
        "notificaciones, batería, actualizaciones, fondo, temas, aplicaciones, almacenamiento, mouse, teclado, idioma, "
        "fecha y hora, privacidad, impresoras, seguridad; o el administrador de tareas, el panel de control, la papelera.",
        abrir_ajuste, {"cual": s}, ["cual"]))
    registro.agregar(Habilidad(
        "brillo", "Lee o cambia el brillo de la pantalla: nivel 0-100, o accion subir/bajar.", brillo,
        {"nivel": {"type": "integer"}, "accion": {"type": "string", "enum": ["subir", "bajar"]}}))
    registro.agregar(Habilidad("modo_oscuro", "Activa (true) o desactiva (false) el modo oscuro de Windows.",
                               modo_oscuro, {"activar": {"type": "boolean"}}, ["activar"]))
    registro.agregar(Habilidad("leer_portapapeles", "Lee el texto que el usuario copió (para resumirlo, traducirlo, etc.).",
                               leer_portapapeles))
    registro.agregar(Habilidad("captura_pantalla", "Guarda una captura de la pantalla en Imágenes.", captura_pantalla))
    registro.agregar(Habilidad("estado_pc", "Dice la batería, memoria, procesador, disco libre y qué consume más.",
                               estado_pc))


__all__ = ["registrar", "AJUSTES"]
