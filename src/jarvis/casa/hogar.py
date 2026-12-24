"""Todo lo de tu casa en un lugar: qué focos y qué tele hay, cómo se llaman y cómo están.

Los nombres de cuartos que pusiste en la app WiZ viven en la nube de WiZ y no se pueden leer
desde tu wifi, así que aquí los pones tú una vez (en el panel Casa) y se guardan en
``datos/casa.json``.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import os
import threading
from pathlib import Path

from loguru import logger
from rapidfuzz import fuzz, process

from ..config import RAIZ
from ..texto import normalizar
from . import firetv as fire
from . import tele as tv
from . import wiz

TODAS = {"", "todas", "todos", "todo", "casa", "la casa", "toda la casa", "las luces", "luces", "focos"}


def ruta_por_defecto() -> Path:
    return Path(os.environ.get("JARVIS_CASA") or RAIZ / "datos" / "casa.json")


class Hogar:
    def __init__(self, ruta: Path | None = None, cliente_wiz: wiz.Wiz | None = None, buscar_teles=None,
                 fabrica_tv=None, fabrica_fire=None, barrer_red=None):
        self.ruta = ruta or ruta_por_defecto()
        self.wiz = cliente_wiz or wiz.Wiz()
        self._buscar_teles = buscar_teles or tv.buscar_teles
        # Plan B para la tele y el Fire TV: dirección por dirección (solo en la red de verdad)
        self._barrer_red = barrer_red if barrer_red is not None else (tv.barrer_red if buscar_teles is None else None)
        self._fabrica_tv = fabrica_tv
        self.focos: dict[str, wiz.Foco] = {}
        self.nombres: dict[str, dict] = {}  # mac -> {"nombre": ..., "cuarto": ...}
        self.tele: tv.Tele | None = None
        self._control: tv.ControlGoogleTV | None = None
        self.firetv: tv.Tele | None = None
        self._fabrica_fire = fabrica_fire
        self._control_fire: fire.ControlFireTV | None = None
        self._lock = threading.Lock()
        self._buscando: asyncio.Lock | None = None
        self.oyentes: list = []
        self._cargar()

    # ------------------------------------------------------------ guardar
    def _cargar(self) -> None:
        if not self.ruta.exists():
            return
        try:
            datos = json.loads(self.ruta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for f in datos.get("focos", []):
            self.focos[f["mac"]] = wiz.Foco(ip=f["ip"], mac=f["mac"], modulo=f.get("modulo", ""),
                                            cuarto_id=f.get("cuarto_id"))
        self.nombres = datos.get("nombres", {})
        if datos.get("tele"):
            self.tele = tv.Tele(**datos["tele"])
        if datos.get("firetv"):
            self.firetv = tv.Tele(**datos["firetv"])

    def _guardar(self) -> None:
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        datos = {
            "focos": [{"ip": f.ip, "mac": f.mac, "modulo": f.modulo, "cuarto_id": f.cuarto_id} for f in self.focos.values()],
            "nombres": self.nombres,
            "tele": self.tele.para_guardar() if self.tele else None,
            "firetv": self.firetv.para_guardar() if self.firetv else None,
        }
        with self._lock:
            self.ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")

    def _avisar(self) -> None:
        for f in list(self.oyentes):
            try:
                f()
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------ nombres
    def cuarto_de(self, foco: wiz.Foco) -> str:
        propio = self.nombres.get(foco.mac, {}).get("cuarto")
        if propio:
            return propio
        ids = {f.cuarto_id for f in self.focos.values() if f.cuarto_id}
        if len(ids) <= 1:
            return "Casa"
        orden = sorted(ids)
        return f"Cuarto {orden.index(foco.cuarto_id) + 1}" if foco.cuarto_id in orden else "Casa"

    def nombre_de(self, foco: wiz.Foco) -> str:
        propio = self.nombres.get(foco.mac, {}).get("nombre")
        if propio:
            return propio
        iguales = [f for f in self.focos.values() if self.cuarto_de(f) == self.cuarto_de(foco)]
        return f"Foco {iguales.index(foco) + 1}" if len(iguales) > 1 else "Foco"

    def renombrar(self, mac: str, nombre: str | None = None, cuarto: str | None = None) -> None:
        if mac not in self.focos:
            raise KeyError(mac)
        datos = self.nombres.setdefault(mac, {})
        for clave, valor in (("nombre", nombre), ("cuarto", cuarto)):
            if valor is not None:
                valor = " ".join(valor.split())[:40]
                if valor:
                    datos[clave] = valor
                else:
                    datos.pop(clave, None)
        self._guardar()
        self._avisar()

    def cuartos(self) -> list[str]:
        vistos: list[str] = []
        for f in self.focos.values():
            c = self.cuarto_de(f)
            if c not in vistos:
                vistos.append(c)
        return vistos

    def elegir(self, donde: str | None) -> list[wiz.Foco]:
        """Los focos de un cuarto, uno por su nombre, o todos."""
        if donde in self.focos:  # un foco exacto (desde el panel)
            return [self.focos[donde]]
        d = normalizar(donde or "").strip()
        for prefijo in ("de la ", "del ", "de ", "en la ", "en el ", "la ", "el ", "los ", "las "):
            if d.startswith(prefijo):
                d = d[len(prefijo):]
        if d in TODAS:
            return list(self.focos.values())
        opciones: dict[str, list[wiz.Foco]] = {}
        for f in self.focos.values():
            opciones.setdefault(normalizar(self.cuarto_de(f)), []).append(f)
            opciones.setdefault(normalizar(self.nombre_de(f)), []).append(f)
            opciones.setdefault(normalizar(f"{self.nombre_de(f)} de {self.cuarto_de(f)}"), []).append(f)
        mejor = process.extractOne(d, list(opciones), scorer=fuzz.WRatio, score_cutoff=80)
        return opciones[mejor[0]] if mejor else []

    # ------------------------------------------------------------ buscar
    async def buscar(self) -> dict:
        if self._buscando is None:
            self._buscando = asyncio.Lock()
        async with self._buscando:
            focos, teles = await asyncio.gather(self.wiz.descubrir(), self._buscar_teles(), return_exceptions=True)
            if isinstance(focos, BaseException):
                logger.warning(f"No pude buscar focos: {focos}")
                focos = []
            if isinstance(teles, BaseException):
                logger.warning(f"No pude buscar la tele: {teles}")
                teles = []
            for f in focos:
                self.focos[f.mac] = f
            faltan_fire = not any(fire.es_firetv(t) for t in teles)
            faltan_tele = not any(not fire.es_firetv(t) for t in teles)
            if self._barrer_red is not None and (faltan_fire or faltan_tele):
                try:
                    extra = await self._barrer_red()
                except Exception as e:  # noqa: BLE001
                    logger.warning(f"No pude recorrer la red: {e}")
                    extra = []
                conocidas = {t.ip for t in teles}
                for t in extra:
                    es_fire = t.sistema == "firetv"
                    if t.ip not in conocidas and ((es_fire and faltan_fire) or (not es_fire and faltan_tele)):
                        teles.append(t)
            fires = [t for t in teles if fire.es_firetv(t)]
            teles = [t for t in teles if not fire.es_firetv(t)]
            if fires:
                nuevo = fires[0]
                nuevo.sistema = "firetv"
                nuevo.emparejada = bool(self.firetv and self.firetv.ip == nuevo.ip and self.firetv.emparejada)
                if self._control_fire and self._control_fire.tele.ip != nuevo.ip:
                    self._control_fire.cerrar()
                    self._control_fire = None
                self.firetv = nuevo
            hisense = [t for t in teles if "hisense" in f"{t.fabricante} {t.nombre} {t.modelo}".lower()]
            elegida = (hisense or teles or [None])[0]
            if elegida is not None:
                emparejada = bool(self.tele and self.tele.ip == elegida.ip and self.tele.emparejada)
                elegida.emparejada = emparejada
                if self._control and self._control.tele.ip != elegida.ip:
                    self._control.cerrar()
                    self._control = None
                self.tele = elegida
            self._guardar()
            self._avisar()
            return {"focos": len(focos), "tele": elegida.nombre if elegida else None,
                    "firetv": self.firetv.nombre if self.firetv else None}

    async def agregar_foco(self, ip: str) -> tuple[str, bool]:
        """Plan B si un foco no aparece al buscar: con la IP que muestra la app WiZ."""
        try:
            direccion = ipaddress.IPv4Address(ip.strip())
        except ValueError:
            return "Esa no parece una IP. En la app WiZ está en el foco, Ajustes, Información del dispositivo.", False
        if not direccion.is_private:
            return "Esa IP no es de tu wifi de casa.", False
        try:
            foco = await self.wiz.por_ip(str(direccion))
        except Exception as e:  # noqa: BLE001
            logger.info(f"Foco por IP {ip}: {e}")
            return (f"No respondió ningún foco WiZ en {direccion}. Revisa que esté prendido y que la IP sea la de "
                    "la app WiZ."), False
        nuevo = foco.mac not in self.focos
        self.focos[foco.mac] = foco
        self._guardar()
        self._avisar()
        return ("Listo, agregué el foco." if nuevo else "Ese foco ya estaba; actualicé su dirección."), True

    async def _con_reintento(self, foco: wiz.Foco, **params) -> None:
        try:
            await self.wiz.poner(foco, **params)
        except TimeoutError:
            # Quizá el router le dio otra dirección: se busca de nuevo y se reintenta una vez.
            await self.buscar()
            nuevo = self.focos.get(foco.mac, foco)
            await self.wiz.poner(nuevo, **params)

    # ------------------------------------------------------------ luces
    async def luces(self, accion: str = "prender", donde: str | None = None, brillo: int | None = None,
                    color: str | None = None, escena: str | None = None) -> tuple[str, bool]:
        if not self.focos:
            await self.buscar()
        if not self.focos:
            return ("No encontré focos WiZ en tu wifi. Revisa que estén prendidos y que la laptop esté en la "
                    "misma red, o que Windows deje a Jarvis usar la red privada."), False
        elegidos = self.elegir(donde)
        if not elegidos:
            lista = ", ".join(self.cuartos())
            return f"No sé cuál es {donde}. Tengo: {lista}. Puedes ponerles nombre en el panel Casa.", False
        if accion == "alternar":
            accion = "apagar" if any(f.encendido for f in elegidos) else "prender"
        try:
            params = wiz.parametros(accion, brillo, color, escena)
        except ValueError as e:
            return str(e) + ".", False
        resultados = await asyncio.gather(*(self._con_reintento(f, **params) for f in elegidos), return_exceptions=True)
        fallidos = [f for f, r in zip(elegidos, resultados) if isinstance(r, BaseException)]
        self._avisar()
        lugar = "" if normalizar(donde or "") in TODAS else f" de {self.cuarto_de(elegidos[0])}"
        if len(fallidos) == len(elegidos):
            return f"Los focos{lugar} no respondieron. ¿Están conectados a la corriente?", False
        aviso = f" Uno no respondió: {self.nombre_de(fallidos[0])}." if fallidos else ""
        if accion == "apagar":
            return f"Apagué las luces{lugar}.{aviso}", True
        if escena:
            return f"Luces{lugar} en modo {escena}.{aviso}", True
        if color:
            return f"Luces{lugar} en {color}.{aviso}", True
        if brillo is not None:
            return f"Luces{lugar} al {params.get('dimming', brillo)} por ciento.{aviso}", True
        return f"Prendí las luces{lugar}.{aviso}", True

    # ------------------------------------------------------------ tele
    def _control_tv(self) -> tv.ControlGoogleTV:
        if self._control is None:
            self._control = tv.ControlGoogleTV(self.tele, self.ruta.parent / "tele", self._fabrica_tv)
        return self._control

    async def tele_accion(self, accion: str, app: str | None = None, cantidad: int | None = None) -> tuple[str, bool]:
        if self.tele is None:
            await self.buscar()
        if self.tele is None:
            return "No encontré la tele en tu wifi. Préndela y revisa que esté en la misma red.", False
        t = self.tele
        if t.sistema == "googletv":
            if not t.emparejada:
                return ("Primero hay que enlazar la tele una sola vez: abre el panel Casa y toca Enlazar; "
                        "la tele te mostrará un código."), False
            control = self._control_tv()
            try:
                return await self._google(control, accion, app, cantidad)
            except Exception as e:  # noqa: BLE001
                logger.warning(f"La tele no respondió: {e}")
                if accion == "prender" and t.mac and tv.despertar(t.mac):
                    return "Le mandé la señal para prender a la tele.", True
                return "La tele no respondió. ¿Está conectada al wifi?", False
        if t.sistema == "vidaa":
            if accion == "prender":
                ok = bool(t.mac) and tv.despertar(t.mac)
                return ("Prendiendo la tele.", True) if ok else ("No pude prender la tele: no sé su dirección física. "
                                                                  "Préndela una vez y toca Buscar en el panel Casa.", False)
            if accion == "abrir" and app:
                if await tv.abrir_por_dial(t, app):
                    return f"Abriendo {app} en la tele.", True
                return f"Tu tele VIDAA no me dejó abrir {app}. Con VIDAA puedo abrir Netflix y YouTube.", False
            return ("Tu tele es VIDAA y Hisense no deja apagarla ni cambiar el volumen desde otros equipos sin su "
                    "app. Sí puedo prenderla y abrir Netflix o YouTube."), False
        return "Encontré la tele, pero no reconozco su sistema todavía.", False

    async def _google(self, control: tv.ControlGoogleTV, accion: str, app: str | None, cantidad: int | None):
        await control.conectar()
        if accion in ("prender", "apagar"):
            encendida = control.encendida
            if (accion == "prender" and encendida) or (accion == "apagar" and encendida is False):
                return ("La tele ya está prendida." if accion == "prender" else "La tele ya está apagada."), True
            await control.tecla("KEYCODE_POWER")
            return ("Prendiendo la tele." if accion == "prender" else "Apagué la tele."), True
        if accion == "abrir" and app:
            if await control.abrir(app):
                return f"Abriendo {app} en la tele.", True
            return f"No sé abrir {app} en la tele todavía.", False
        if accion == "silenciar":
            await control.tecla("KEYCODE_VOLUME_MUTE")
            return "Silencié la tele.", True
        if accion in ("subir", "bajar"):
            await control.tecla("KEYCODE_VOLUME_UP" if accion == "subir" else "KEYCODE_VOLUME_DOWN", cantidad or 3)
            return ("Subí el volumen de la tele." if accion == "subir" else "Bajé el volumen de la tele."), True
        if accion == "volumen" and cantidad is not None:
            info = control.volumen or {}
            actual, maximo = info.get("level"), info.get("max") or 100
            if actual is None:
                return "No pude leer el volumen de la tele.", False
            objetivo = max(0, min(int(maximo), int(cantidad)))
            diferencia = objetivo - int(actual)
            if diferencia:
                await control.tecla("KEYCODE_VOLUME_UP" if diferencia > 0 else "KEYCODE_VOLUME_DOWN", abs(diferencia))
            return f"Volumen de la tele en {objetivo}.", True
        teclas = {"inicio": "KEYCODE_HOME", "atras": "KEYCODE_BACK", "pausa": "KEYCODE_MEDIA_PLAY_PAUSE",
                  "play": "KEYCODE_MEDIA_PLAY_PAUSE", "siguiente": "KEYCODE_MEDIA_NEXT", "anterior": "KEYCODE_MEDIA_PREVIOUS",
                  "hdmi 1": "KEYCODE_TV_INPUT_HDMI_1", "hdmi 2": "KEYCODE_TV_INPUT_HDMI_2", "hdmi 3": "KEYCODE_TV_INPUT_HDMI_3",
                  "entrada": "KEYCODE_TV_INPUT"}
        if accion in teclas:
            await control.tecla(teclas[accion])
            return "Hecho.", True
        return "No sé hacer eso con la tele todavía.", False

    async def emparejar(self, codigo: str | None = None) -> tuple[str, bool]:
        if self.tele is None or self.tele.sistema != "googletv":
            return "Solo las teles Google TV necesitan enlazarse.", False
        control = self._control_tv()
        try:
            if not codigo:
                await control.empezar_emparejado()
                return "Mira la tele: muestra un código de 6 letras y números. Escríbelo aquí.", True
            await control.terminar_emparejado(codigo)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"Enlazar la tele falló: {e}")
            return "No se pudo enlazar. Vuelve a intentarlo con el código nuevo que muestre la tele.", False
        self.tele.emparejada = True
        self._guardar()
        self._avisar()
        return "¡Listo! La tele quedó enlazada.", True

    # ------------------------------------------------------------ Fire TV
    def _fire(self) -> fire.ControlFireTV:
        if self._control_fire is None:
            self._control_fire = fire.ControlFireTV(self.firetv, self.ruta.parent / "firetv", self._fabrica_fire)
        return self._control_fire

    PASOS_FIRE = ("En el Fire TV entra a Configuración, Mi Fire TV, Opciones para desarrolladores y activa "
                  "Depuración ADB. Si no ves Opciones para desarrolladores, entra a Acerca de y toca 7 veces el "
                  "nombre de tu Fire TV. Luego toca Conectar en el panel Casa y acepta el aviso en la tele.")

    async def conectar_firetv(self) -> tuple[str, bool]:
        if self.firetv is None:
            await self.buscar()
        if self.firetv is None:
            return "No encontré el Fire TV en tu wifi. Préndelo y toca Buscar en el panel Casa.", False
        try:
            await self._fire().conectar(espera_permiso=30)
        except Exception as e:  # noqa: BLE001
            logger.info(f"Fire TV no conectó: {e}")
            self._control_fire = None
            return ("No pude conectarme al Fire TV. " + self.PASOS_FIRE + " Si salió el aviso, marca "
                    "Permitir siempre y acepta."), False
        self.firetv.emparejada = True
        self._guardar()
        self._avisar()
        return "¡Listo! El Fire TV quedó conectado.", True

    async def firetv_accion(self, accion: str, app: str | None = None, cantidad: int | None = None) -> tuple[str, bool]:
        if self.firetv is None:
            await self.buscar()
        if self.firetv is None:
            return "No encontré el Fire TV en tu wifi. Préndelo y revisa que esté en la misma red.", False
        if not self.firetv.emparejada:
            return "Primero hay que conectar el Fire TV una sola vez. " + self.PASOS_FIRE, False
        control = self._fire()
        try:
            if accion == "abrir" and app:
                if accion == "abrir" and await control.abrir(app):
                    return f"Abriendo {app} en el Fire TV.", True
                return f"No encontré {app} en el Fire TV. ¿Está instalada?", False
            if accion in ("subir", "bajar"):
                await control.tecla(accion, cantidad or 3)
                return ("Subí" if accion == "subir" else "Bajé") + " el volumen del Fire TV.", True
            if accion == "volumen":
                return "El Fire TV no me dice en qué volumen está; puedo subirlo o bajarlo.", False
            if accion not in fire.TECLAS:
                return "No sé hacer eso con el Fire TV todavía.", False
            await control.tecla(accion)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"El Fire TV no respondió: {e}")
            return "El Fire TV no respondió. ¿Está prendido y en el wifi?", False
        dichos = {"prender": "Prendiendo el Fire TV.", "apagar": "Apagué el Fire TV.", "silenciar": "Silencié el Fire TV.",
                  "pausa": "Listo.", "play": "Listo."}
        return dichos.get(accion, "Hecho."), True

    # ------------------------------------------------------------ panel
    async def refrescar(self) -> None:
        await asyncio.gather(*(self.wiz.estado(f) for f in self.focos.values()), return_exceptions=True)

    def resumen(self) -> dict:
        t = self.tele
        control = self._control
        return {
            "focos": [
                {"mac": f.mac, "ip": f.ip.split(":")[0], "nombre": self.nombre_de(f), "cuarto": self.cuarto_de(f),
                 "encendido": f.encendido, "brillo": f.brillo, "color": f.color, "temperatura": f.temperatura,
                 "escena": f.escena, "tiene_color": f.tiene_color}
                for f in self.focos.values()
            ],
            "cuartos": self.cuartos(),
            "tele": None if t is None else {
                "nombre": t.nombre, "modelo": t.modelo, "sistema": t.sistema, "emparejada": t.emparejada,
                "encendida": control.encendida if control else None,
                "apps": sorted(tv.APPS_DIAL if t.sistema == "vidaa" else tv.APPS_ANDROID)[:8],
            },
            "firetv": None if self.firetv is None else {
                "nombre": self.firetv.nombre, "modelo": self.firetv.modelo, "conectado": self.firetv.emparejada,
                "apps": ["netflix", "youtube", "prime video", "disney", "max", "spotify", "twitch", "plex"],
                "pasos": self.PASOS_FIRE,
            },
            "escenas": ["cine", "relajar", "concentracion", "fiesta", "romantico", "atardecer", "chimenea", "noche",
                        "luz de dia", "velas"],
            "colores": {k: v for k, v in wiz.COLORES.items() if k in ("rojo", "naranja", "amarillo", "verde", "celeste",
                                                                      "azul", "morado", "rosado")},
        }


_hogar: dict[Path, Hogar] = {}


def abrir(ruta: Path | None = None) -> Hogar:
    clave = (ruta or ruta_por_defecto()).resolve()
    if clave not in _hogar:
        _hogar[clave] = Hogar(clave)
    return _hogar[clave]
