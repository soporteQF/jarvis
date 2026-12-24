"""Habilidades de la computadora: abrir y cerrar apps, volumen, música, bloquear, apagar."""

from __future__ import annotations

import asyncio
import re

from rapidfuzz import fuzz, process

from ..config import Config
from ..plataforma import AppInstalada, Plataforma
from ..texto import normalizar
from .registro import Habilidad, Registro, Resultado

_COMANDO = re.compile(r"(\.exe$|^[a-z0-9-]+:$|^[a-z0-9-]+:|[\\/])", re.IGNORECASE)


class BuscadorApps:
    """Encuentra la app que dices aunque no digas el nombre exacto."""

    def __init__(self, config: Config, plataforma: Plataforma):
        self._plataforma = plataforma
        self._alias = {normalizar(k): v for k, v in config.habilidades.apps.items()}
        self._apps: list[AppInstalada] | None = None
        self._cargando: asyncio.Task | None = None
        self._recargado = 0.0

    async def precargar(self) -> None:
        if self._apps is None:
            self._apps = await asyncio.to_thread(self._plataforma.listar_apps)

    async def apps(self) -> list[AppInstalada]:
        await self.precargar()
        return self._apps or []

    async def buscar(self, dicho: str) -> AppInstalada | str | None:
        """Devuelve una app instalada, un comando para abrir, o None."""
        hallado = await self._buscar(dicho)
        if isinstance(hallado, AppInstalada) or (hallado and _COMANDO.search(hallado)):
            return hallado
        # Quizá la instalaste hace poco: vuelve a leer el menú Inicio (como mucho una vez por minuto).
        import time

        if time.monotonic() - self._recargado > 60:
            self._recargado = time.monotonic()
            self._apps = await asyncio.to_thread(self._plataforma.listar_apps)
            return await self._buscar(dicho)
        return hallado

    async def _buscar(self, dicho: str) -> AppInstalada | str | None:
        nombre = normalizar(dicho)
        nombre = re.sub(r"^(la |el |los |las |mi |app |aplicacion |programa )+", "", nombre)
        nombre = re.sub(r"\b(app|aplicacion|programa)$", "", nombre).strip()
        if not nombre:
            return None
        objetivo = self._alias.get(nombre)
        if objetivo is None:
            coincidencia = process.extractOne(
                nombre, list(self._alias), scorer=fuzz.ratio, score_cutoff=88
            )
            if coincidencia:
                objetivo = self._alias[coincidencia[0]]
        if objetivo and _COMANDO.search(objetivo):
            return objetivo  # un .exe, un protocolo o una ruta
        buscado = normalizar(objetivo) if objetivo else nombre

        apps = await self.apps()
        if not apps:
            return objetivo
        nombres = [normalizar(a.nombre) for a in apps]
        # Exacto o que empiece igual ("spotify" -> "Spotify", "excel" -> "Microsoft Excel").
        for i, n in enumerate(nombres):
            if n == buscado:
                return apps[i]
        candidatos = [i for i, n in enumerate(nombres) if re.search(rf"\b{re.escape(buscado)}\b", n)]
        if candidatos:
            return apps[min(candidatos, key=lambda i: len(nombres[i]))]
        mejor = process.extractOne(buscado, nombres, scorer=fuzz.WRatio, score_cutoff=86)
        if mejor:
            return apps[mejor[2]]
        return objetivo  # por ejemplo "chrome": Windows sabe abrirlo por su nombre


def registrar(registro: Registro, config: Config, plataforma: Plataforma) -> BuscadorApps:
    buscador = BuscadorApps(config, plataforma)
    pedir_si = config.habilidades.confirmar_riesgosas

    async def abrir_app(nombre: str) -> Resultado:
        """Abre una aplicación de la computadora."""
        encontrado = await buscador.buscar(nombre)
        if encontrado is None:
            return Resultado(f"No encontré la aplicación {nombre}.", ok=False)
        if isinstance(encontrado, AppInstalada):
            ok = await asyncio.to_thread(plataforma.abrir_app_instalada, encontrado)
            etiqueta = encontrado.nombre
        else:
            ok = await asyncio.to_thread(plataforma.abrir, encontrado)
            etiqueta = nombre
        if not ok:
            return Resultado(f"No pude abrir {etiqueta}.", ok=False)
        return Resultado(f"Abriendo {etiqueta}.", datos={"app": etiqueta})

    async def cerrar_app(nombre: str) -> Resultado:
        """Cierra una aplicación con cuidado, como si tocaras la X (te deja guardar)."""
        encontrado = await buscador.buscar(nombre)
        intentos = [nombre]
        if isinstance(encontrado, AppInstalada):
            intentos.insert(0, encontrado.nombre)
            exe = re.search(r"([\w .-]+)\.exe$", encontrado.id, re.IGNORECASE)
            if exe:
                intentos.append(exe.group(1))
        elif isinstance(encontrado, str):
            exe = re.search(r"([\w .-]+)\.exe$", encontrado, re.IGNORECASE)
            intentos.append(exe.group(1) if exe else encontrado)
        for candidato in dict.fromkeys(i for i in intentos if i and ":" not in i):
            cerradas = await asyncio.to_thread(plataforma.cerrar, candidato)
            if cerradas:
                return Resultado(f"Cerré {nombre}.")
        return Resultado(f"No vi ninguna ventana abierta de {nombre}.", ok=False)

    async def volumen(accion: str, nivel: int | None = None) -> Resultado:
        """Controla el volumen. accion: subir, bajar, poner, silenciar, activar."""
        accion = normalizar(accion)
        if accion in ("silenciar", "mute"):
            ok = await asyncio.to_thread(plataforma.silenciar, True)
            return Resultado("Silenciado." if ok else "No pude silenciar.", ok=ok)
        if accion in ("activar", "quitar silencio", "desilenciar"):
            ok = await asyncio.to_thread(plataforma.silenciar, False)
            return Resultado("Sonido activado." if ok else "No pude activar el sonido.", ok=ok)
        if accion == "poner" and nivel is not None:
            ok = await asyncio.to_thread(plataforma.poner_volumen, int(nivel))
            return Resultado(f"Volumen al {int(nivel)} por ciento." if ok else "No pude cambiar el volumen.", ok=ok)
        paso = int(nivel) if nivel else 10
        delta = paso if accion == "subir" else -paso
        ok = await asyncio.to_thread(plataforma.cambiar_volumen, delta)
        actual = await asyncio.to_thread(plataforma.volumen)
        if not ok:
            return Resultado("No pude cambiar el volumen.", ok=False)
        if actual is not None:
            return Resultado(f"Volumen al {actual} por ciento.", datos={"volumen": actual})
        return Resultado("Listo, " + ("más fuerte." if delta > 0 else "más bajo."))

    async def multimedia(accion: str) -> Resultado:
        """Controla la música o el video que suena. accion: play_pausa, siguiente, anterior, detener."""
        ok = await asyncio.to_thread(plataforma.tecla_multimedia, accion)
        textos = {
            "play_pausa": "Hecho.",
            "siguiente": "Siguiente.",
            "anterior": "Anterior.",
            "detener": "Detenido.",
        }
        return Resultado(textos.get(accion, "Hecho.") if ok else "No pude hacerlo.", ok=ok)

    async def bloquear_pc() -> Resultado:
        """Bloquea la computadora (pide la contraseña para volver)."""
        ok = await asyncio.to_thread(plataforma.bloquear)
        return Resultado("Bloqueando la computadora." if ok else "No pude bloquearla.", ok=ok)

    async def apagar_pc(reiniciar: bool = False) -> Resultado:
        verbo = "reinicio" if reiniciar else "apago"

        async def hacerlo() -> Resultado:
            ok = await asyncio.to_thread(plataforma.apagar, reiniciar, 30)
            if not ok:
                return Resultado("No pude programarlo.", ok=False)
            accion = "reinicia" if reiniciar else "se apaga"
            return Resultado(f"La computadora {accion} en 30 segundos. Di 'cancela el apagado' si cambias de idea.")

        if pedir_si:
            return Resultado(f"¿Seguro que {verbo} la computadora?", confirmar=hacerlo)
        return await hacerlo()

    async def cancelar_apagado() -> Resultado:
        ok = await asyncio.to_thread(plataforma.cancelar_apagado)
        return Resultado("Cancelado, no se apaga." if ok else "No había nada que cancelar.", ok=ok)

    registro.agregar(Habilidad(
        "abrir_app", "Abre una aplicación de la computadora del usuario.", abrir_app,
        {"nombre": {"type": "string", "description": "Nombre de la app, por ejemplo Spotify o Visual Studio Code"}},
        ["nombre"],
    ))
    registro.agregar(Habilidad(
        "cerrar_app", "Cierra una aplicación con cuidado, dejando guardar.", cerrar_app,
        {"nombre": {"type": "string", "description": "Nombre de la app"}}, ["nombre"],
    ))
    registro.agregar(Habilidad(
        "volumen", "Sube, baja, pone un nivel exacto o silencia el volumen de la computadora.", volumen,
        {
            "accion": {"type": "string", "enum": ["subir", "bajar", "poner", "silenciar", "activar"]},
            "nivel": {"type": "integer", "description": "Porcentaje 0-100 para 'poner', o cuánto subir o bajar"},
        },
        ["accion"],
    ))
    registro.agregar(Habilidad(
        "multimedia", "Pausa, reanuda o cambia la canción o el video que suena.", multimedia,
        {"accion": {"type": "string", "enum": ["play_pausa", "siguiente", "anterior", "detener"]}},
        ["accion"],
    ))
    async def apps_instaladas(filtro: str = "") -> Resultado:
        """Lista las apps instaladas (todas o las que contienen una palabra)."""
        apps = await buscador.apps()
        f = normalizar(filtro)
        nombres = sorted({a.nombre for a in apps if not f or f in normalizar(a.nombre)}, key=str.lower)
        if not nombres:
            return Resultado(f"No veo apps con {filtro}." if f else "No pude leer tus apps.", ok=False)
        return Resultado(f"Tienes {len(nombres)} apps" + (f" con {filtro}." if f else " instaladas."),
                         datos={"apps": nombres[:150]})

    registro.agregar(Habilidad(
        "apps_instaladas", "Lista las apps instaladas en la laptop (todas, o filtradas por una palabra) para saber "
        "con qué hacer algo: editar video, ver PDF, programar…", apps_instaladas, {"filtro": {"type": "string"}}))
    registro.agregar(Habilidad("bloquear_pc", "Bloquea la computadora.", bloquear_pc))
    registro.agregar(Habilidad(
        "apagar_pc", "Apaga o reinicia la computadora.", apagar_pc,
        {"reiniciar": {"type": "boolean"}}, riesgosa=True,
    ))
    registro.agregar(Habilidad("cancelar_apagado", "Cancela un apagado programado.", cancelar_apagado))
    return buscador
