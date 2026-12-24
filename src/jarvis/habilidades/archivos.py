"""Archivos y carpetas, sin mirar la pantalla: Jarvis va directo a la carpeta en el disco.

"Abre Descargas", "abre el último archivo que descargué hoy", "¿qué bajé hoy?",
"busca el PDF del contrato", "abre la carpeta Facturas de Documentos".
"""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from rapidfuzz import fuzz, process

from ..config import Config
from ..plataforma import Plataforma
from ..texto import normalizar
from .registro import Habilidad, Registro, Resultado

CONOCIDAS = {
    "descargas": "descargas", "download": "descargas", "downloads": "descargas", "bajadas": "descargas",
    "documentos": "documentos", "documents": "documentos", "mis documentos": "documentos",
    "escritorio": "escritorio", "desktop": "escritorio",
    "imagenes": "imagenes", "fotos": "imagenes", "pictures": "imagenes",
    "musica": "musica", "music": "musica", "videos": "videos", "video": "videos",
}
NOMBRES = {"descargas": "Descargas", "documentos": "Documentos", "escritorio": "Escritorio",
           "imagenes": "Imágenes", "musica": "Música", "videos": "Videos"}
# Archivos a medio bajar o del sistema: no cuentan como "lo último que descargaste".
IGNORAR = {".crdownload", ".part", ".tmp", ".download", ".partial", ".opdownload"}
OCULTOS = {"desktop.ini", "thumbs.db", ".ds_store"}
# Abrir estos ejecuta un programa: piden tu sí antes.
EJECUTABLES = {".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".scr", ".com",
               ".lnk", ".reg", ".hta", ".msix", ".appx", ".appxbundle", ".jar", ".cpl", ".pif"}
TIPOS = {
    "pdf": {".pdf"},
    "imagen": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".bmp", ".svg"},
    "foto": {".jpg", ".jpeg", ".png", ".heic", ".webp"},
    "video": {".mp4", ".mov", ".mkv", ".avi", ".webm"},
    "audio": {".mp3", ".wav", ".m4a", ".ogg", ".flac"},
    "word": {".doc", ".docx"}, "documento": {".doc", ".docx", ".pdf", ".txt", ".odt", ".rtf"},
    "excel": {".xls", ".xlsx", ".csv"}, "hoja": {".xls", ".xlsx", ".csv"},
    "powerpoint": {".ppt", ".pptx"}, "presentacion": {".ppt", ".pptx"},
    "zip": {".zip", ".rar", ".7z"}, "comprimido": {".zip", ".rar", ".7z"},
    "instalador": {".exe", ".msi"}, "programa": {".exe", ".msi"},
}
SALTAR_CARPETAS = {"node_modules", ".git", "appdata", "$recycle.bin", "venv", ".venv", "__pycache__"}


@dataclass
class Archivo:
    ruta: Path
    cuando: float  # cuándo llegó a la carpeta (creación) o se cambió, lo más reciente

    @property
    def nombre(self) -> str:
        return self.ruta.name


def _cuando(ruta: Path) -> float:
    st = ruta.stat()
    creado = getattr(st, "st_birthtime", None)
    if creado is None and os.name == "nt":
        creado = st.st_ctime  # en Windows, st_ctime es la creación
    return max(st.st_mtime, creado or 0)


def _listar(carpeta: Path) -> list[Archivo]:
    archivos = []
    try:
        for ruta in carpeta.iterdir():
            n = ruta.name.lower()
            if n in OCULTOS or n.startswith("~$") or ruta.suffix.lower() in IGNORAR:
                continue
            try:
                if ruta.is_file():
                    archivos.append(Archivo(ruta, _cuando(ruta)))
            except OSError:
                continue
    except OSError:
        return []
    return sorted(archivos, key=lambda a: a.cuando, reverse=True)


def _desde(periodo: str, zona: str) -> float:
    ahora = datetime.now(ZoneInfo(zona))
    inicio_hoy = ahora.replace(hour=0, minute=0, second=0, microsecond=0)
    p = normalizar(periodo or "")
    if p in ("hoy", "de hoy"):
        return inicio_hoy.timestamp()
    if p in ("ayer", "desde ayer"):
        return (inicio_hoy - timedelta(days=1)).timestamp()
    if "semana" in p:
        return (ahora - timedelta(days=7)).timestamp()
    if "mes" in p:
        return (ahora - timedelta(days=30)).timestamp()
    return 0.0


def _hace(t: float, zona: str) -> str:
    d = datetime.fromtimestamp(t, ZoneInfo(zona))
    hoy = datetime.now(ZoneInfo(zona)).date()
    dias = (hoy - d.date()).days
    hora = f"{d.hour}:{d.minute:02d}"
    if dias == 0:
        return f"hoy a las {hora}"
    if dias == 1:
        return f"ayer a las {hora}"
    return f"hace {dias} días"


def _hablado(nombre: str) -> str:
    """El nombre del archivo para decirlo en voz alta (sin extensión rara ni guiones bajos)."""
    base, punto, ext = nombre.rpartition(".")
    base = (base or nombre).replace("_", " ").replace("-", " ")
    return f"{base} ({ext.upper()})" if punto and len(ext) <= 5 else base


def registrar(registro: Registro, config: Config, plataforma: Plataforma) -> None:
    zona = config.usuario.zona_horaria

    def raices() -> dict[str, Path]:
        hallado = {}
        for clave in NOMBRES:
            ruta = plataforma.carpeta_conocida(clave)
            if ruta is not None:
                hallado[clave] = Path(ruta)
        return hallado

    def resolver_carpeta(nombre: str) -> tuple[Path | None, str]:
        """'descargas', 'mis documentos', 'la carpeta facturas', 'facturas en documentos' o una ruta."""
        n = normalizar(nombre or "descargas").strip()
        for prefijo in ("la carpeta de ", "la carpeta ", "carpeta de ", "carpeta ", "mis ", "mi ", "la ", "el ", "los "):
            if n.startswith(prefijo):
                n = n[len(prefijo):]
        if n in ("explorador", "explorador de archivos", "explorador de windows", "inicio", "mi pc", "este equipo"):
            return Path.home(), "el Explorador"
        disco = re.fullmatch(r"(?:disco |unidad )?([a-z])(?::| :)?(?:\\|/)?", n)
        if disco and (n.startswith(("disco", "unidad")) or ":" in (nombre or "")):
            ruta = Path(f"{disco.group(1).upper()}:\\")
            if ruta.is_dir():
                return ruta, f"el disco {disco.group(1).upper()}"
        if Path(nombre).expanduser().is_dir():
            return Path(nombre).expanduser(), Path(nombre).name
        conocidas = raices()
        if n in CONOCIDAS and CONOCIDAS[n] in conocidas:
            clave = CONOCIDAS[n]
            return conocidas[clave], NOMBRES[clave]
        # "facturas en documentos": busca dentro de esa carpeta primero
        dentro = None
        for sep in (" en ", " de ", " dentro de "):
            if sep in n:
                izq, der = n.rsplit(sep, 1)
                if CONOCIDAS.get(der.strip()) in conocidas:
                    n, dentro = izq.strip(), conocidas[CONOCIDAS[der.strip()]]
                    break
        bases = [dentro] if dentro else list(conocidas.values())
        candidatas: dict[str, Path] = {}
        for base in bases:
            for raiz, dirs, _ in os.walk(base):
                profundidad = Path(raiz).relative_to(base).parts
                dirs[:] = [d for d in dirs if d.lower() not in SALTAR_CARPETAS and not d.startswith(".")]
                if len(profundidad) >= 2:
                    dirs[:] = []
                for d in dirs:
                    candidatas.setdefault(normalizar(d), Path(raiz) / d)
        mejor = process.extractOne(n, list(candidatas), scorer=fuzz.WRatio, score_cutoff=85)
        if mejor:
            ruta = candidatas[mejor[0]]
            return ruta, ruta.name
        return None, nombre

    async def abrir_carpeta(carpeta: str = "descargas") -> Resultado:
        ruta, nombre = await asyncio.to_thread(resolver_carpeta, carpeta)
        if ruta is None:
            return Resultado(f"No encontré la carpeta {carpeta}.", ok=False)
        ok = await asyncio.to_thread(plataforma.abrir_ruta, str(ruta))
        return Resultado(f"Abriendo {nombre}." if ok else f"No pude abrir {nombre}.", ok=ok, datos={"ruta": str(ruta)})

    def _filtrar(archivos: list[Archivo], desde: float, tipo: str) -> list[Archivo]:
        exts = TIPOS.get(normalizar(tipo or "").strip()) if tipo else None
        return [a for a in archivos if a.cuando >= desde and (exts is None or a.ruta.suffix.lower() in exts)]

    async def archivos_recientes(carpeta: str = "descargas", periodo: str = "", tipo: str = "",
                                 cantidad: int = 5) -> Resultado:
        ruta, nombre = await asyncio.to_thread(resolver_carpeta, carpeta)
        if ruta is None:
            return Resultado(f"No encontré la carpeta {carpeta}.", ok=False)
        archivos = _filtrar(await asyncio.to_thread(_listar, ruta), _desde(periodo, zona), tipo)
        if not archivos:
            cuando = f" {periodo}" if periodo else ""
            return Resultado(f"No hay archivos nuevos en {nombre}{cuando}.", ok=True, datos={"archivos": []})
        lista = archivos[: max(1, min(int(cantidad or 5), 15))]
        datos = [{"nombre": a.nombre, "cuando": _hace(a.cuando, zona)} for a in lista]
        if len(archivos) == 1:
            texto = f"En {nombre} hay uno: {_hablado(archivos[0].nombre)}, {_hace(archivos[0].cuando, zona)}."
        else:
            texto = f"En {nombre} hay {len(archivos)}. El último es {_hablado(lista[0].nombre)}, {_hace(lista[0].cuando, zona)}."
        return Resultado(texto, datos={"archivos": datos, "carpeta": str(ruta)})

    async def _abrir(archivo: Archivo) -> Resultado:
        dicho = _hablado(archivo.nombre)
        if archivo.ruta.suffix.lower() in EJECUTABLES:
            async def confirmar() -> Resultado:
                ok = await asyncio.to_thread(plataforma.abrir_ruta, str(archivo.ruta))
                return Resultado(f"Abriendo {dicho}." if ok else f"No pude abrir {dicho}.", ok=ok)

            return Resultado(
                f"{dicho} es un programa o instalador; abrirlo lo ejecuta. ¿Lo abro?",
                confirmar=confirmar, datos={"archivo": archivo.nombre, "necesita_confirmacion": True},
            )
        ok = await asyncio.to_thread(plataforma.abrir_ruta, str(archivo.ruta))
        return Resultado(f"Abriendo {dicho}." if ok else f"No pude abrir {dicho}.", ok=ok,
                         datos={"archivo": archivo.nombre, "ruta": str(archivo.ruta)})

    async def abrir_archivo(nombre: str = "", carpeta: str = "descargas", ultimo: bool = False,
                            periodo: str = "", tipo: str = "") -> Resultado:
        """Abre un archivo por su nombre, o el último de una carpeta (por defecto Descargas)."""
        if nombre.strip() and not ultimo:
            encontrados = await asyncio.to_thread(_buscar, nombre, carpeta if carpeta != "descargas" else "", tipo)
            if not encontrados:
                return Resultado(f"No encontré ningún archivo que se llame parecido a {nombre}.", ok=False)
            return await _abrir(encontrados[0])
        ruta, nombre_carpeta = await asyncio.to_thread(resolver_carpeta, carpeta)
        if ruta is None:
            return Resultado(f"No encontré la carpeta {carpeta}.", ok=False)
        todos = await asyncio.to_thread(_listar, ruta)
        archivos = _filtrar(todos, _desde(periodo, zona), tipo)
        if not archivos:
            previo = _filtrar(todos, 0, tipo)
            if previo:
                return Resultado(
                    f"No hay nada nuevo {periodo} en {nombre_carpeta}. Lo último fue {_hablado(previo[0].nombre)}, "
                    f"{_hace(previo[0].cuando, zona)}. ¿Abro ese?", ok=False,
                    datos={"ultimo": previo[0].nombre},
                )
            return Resultado(f"{nombre_carpeta} está vacía.", ok=False)
        return await _abrir(archivos[0])

    def _buscar(nombre: str, carpeta: str = "", tipo: str = "", limite: int = 5) -> list[Archivo]:
        bases = []
        if carpeta:
            ruta, _ = resolver_carpeta(carpeta)
            if ruta is not None:
                bases = [ruta]
        if not bases:
            bases = list(raices().values())
        exts = TIPOS.get(normalizar(tipo or "").strip()) if tipo else None
        candidatos: list[Path] = []
        limite_total = time.monotonic() + 4  # no se queda buscando para siempre
        for base in bases:
            for raiz, dirs, archivos in os.walk(base):
                dirs[:] = [d for d in dirs if d.lower() not in SALTAR_CARPETAS and not d.startswith(".")]
                if len(Path(raiz).relative_to(base).parts) >= 4:
                    dirs[:] = []
                for a in archivos:
                    ruta = Path(raiz) / a
                    if a.lower() in OCULTOS or ruta.suffix.lower() in IGNORAR:
                        continue
                    if exts is None or ruta.suffix.lower() in exts:
                        candidatos.append(ruta)
                if time.monotonic() > limite_total or len(candidatos) > 30000:
                    break
        if not candidatos:
            return []
        buscado = normalizar(nombre).replace("_", " ").replace("-", " ")
        claves = [normalizar(c.stem).replace("_", " ").replace("-", " ") for c in candidatos]
        hallados = process.extract(buscado, claves, scorer=fuzz.WRatio, limit=limite * 3, score_cutoff=70)
        mejores = [Archivo(candidatos[i], _cuando(candidatos[i])) for _, _, i in hallados]
        # Entre los igual de parecidos, el más reciente primero
        puntaje = {i: p for _, p, i in hallados}
        mejores.sort(key=lambda a: (-round(puntaje[candidatos.index(a.ruta)] / 5), -a.cuando))
        return mejores[:limite]

    async def buscar_archivo(nombre: str, carpeta: str = "", tipo: str = "") -> Resultado:
        encontrados = await asyncio.to_thread(_buscar, nombre, carpeta, tipo)
        if not encontrados:
            return Resultado(f"No encontré archivos parecidos a {nombre}.", ok=False)
        datos = [{"nombre": a.nombre, "carpeta": str(a.ruta.parent), "cuando": _hace(a.cuando, zona)} for a in encontrados]
        return Resultado(f"Encontré {_hablado(encontrados[0].nombre)}" +
                         (f" y {len(encontrados) - 1} más." if len(encontrados) > 1 else "."), datos={"archivos": datos})

    async def mostrar_archivo(nombre: str = "", carpeta: str = "descargas") -> Resultado:
        """Abre la carpeta con el archivo seleccionado."""
        if nombre:
            encontrados = await asyncio.to_thread(_buscar, nombre, carpeta, "")
            archivo = encontrados[0] if encontrados else None
        else:
            ruta, _ = await asyncio.to_thread(resolver_carpeta, carpeta)
            lista = await asyncio.to_thread(_listar, ruta) if ruta else []
            archivo = lista[0] if lista else None
        if archivo is None:
            return Resultado("No encontré ese archivo.", ok=False)
        ok = await asyncio.to_thread(plataforma.mostrar_en_explorador, str(archivo.ruta))
        if not ok:
            ok = await asyncio.to_thread(plataforma.abrir_ruta, str(archivo.ruta.parent))
        return Resultado(f"Ahí está {_hablado(archivo.nombre)}." if ok else "No pude mostrarlo.", ok=ok)

    async def _un_archivo(nombre: str, carpeta: str) -> Archivo | None:
        if nombre and Path(nombre).expanduser().is_file():
            ruta = Path(nombre).expanduser()
            return Archivo(ruta, _cuando(ruta))
        if normalizar(nombre or "") in ("", "ultimo", "el ultimo", "lo ultimo", "el ultimo archivo", "ultimo archivo"):
            ruta, _ = await asyncio.to_thread(resolver_carpeta, carpeta or "descargas")
            lista = await asyncio.to_thread(_listar, ruta) if ruta else []
            return lista[0] if lista else None
        hallados = await asyncio.to_thread(_buscar, nombre, carpeta, "")
        return hallados[0] if hallados else None

    async def listar_carpeta(carpeta: str = "descargas", cantidad: int = 15) -> Resultado:
        ruta, nombre = await asyncio.to_thread(resolver_carpeta, carpeta)
        if ruta is None:
            return Resultado(f"No encontré la carpeta {carpeta}.", ok=False)

        def leer():
            carpetas = sorted(d.name for d in ruta.iterdir() if d.is_dir() and not d.name.startswith((".", "$")))
            return carpetas, _listar(ruta)

        try:
            carpetas, archivos = await asyncio.to_thread(leer)
        except OSError:
            return Resultado(f"No pude leer {nombre}.", ok=False)
        n = max(1, min(int(cantidad or 15), 40))
        return Resultado(
            f"{nombre} tiene {len(carpetas)} carpetas y {len(archivos)} archivos.",
            datos={"ruta": str(ruta), "carpetas": carpetas[:n],
                   "archivos": [{"nombre": a.nombre, "cuando": _hace(a.cuando, zona)} for a in archivos[:n]]},
        )

    async def crear_carpeta(nombre: str, dentro: str = "escritorio") -> Resultado:
        base, donde = await asyncio.to_thread(resolver_carpeta, dentro)
        if base is None:
            return Resultado(f"No encontré la carpeta {dentro}.", ok=False)
        limpio = re.sub(r'[<>:"/\\|?*]', "", nombre).strip().rstrip(".")
        if not limpio:
            return Resultado("Ese nombre no sirve para una carpeta.", ok=False)
        nueva = base / limpio
        if nueva.exists():
            return Resultado(f"Ya existe {limpio} en {donde}.", datos={"ruta": str(nueva)})
        await asyncio.to_thread(nueva.mkdir, parents=True)
        return Resultado(f"Creé la carpeta {limpio} en {donde}.", datos={"ruta": str(nueva)})

    async def mover_archivo(archivo: str, destino: str, copiar: bool = False, carpeta: str = "") -> Resultado:
        """Mueve o copia un archivo a otra carpeta; si destino no es una carpeta, lo renombra."""
        origen = await _un_archivo(archivo, carpeta)
        if origen is None:
            return Resultado(f"No encontré el archivo {archivo}.", ok=False)
        carpeta_destino, nombre_destino = await asyncio.to_thread(resolver_carpeta, destino)
        if carpeta_destino is not None:
            final = carpeta_destino / origen.nombre
            dicho = f"a {nombre_destino}"
        else:
            nuevo = re.sub(r'[<>:"/\\|?*]', "", destino).strip()
            if not nuevo:
                return Resultado("No entendí a dónde va.", ok=False)
            if not Path(nuevo).suffix:
                nuevo += origen.ruta.suffix
            final = origen.ruta.with_name(nuevo)
            dicho = f"como {nuevo}"
            if copiar:
                return Resultado(f"No encontré la carpeta {destino}.", ok=False)
        if final.exists():
            return Resultado(f"Ya hay un archivo {final.name} ahí; no lo reemplazo.", ok=False)
        if copiar:
            await asyncio.to_thread(shutil.copy2, origen.ruta, final)
            return Resultado(f"Copié {_hablado(origen.nombre)} {dicho}.", datos={"ruta": str(final)})
        await asyncio.to_thread(shutil.move, str(origen.ruta), str(final))
        verbo = "Renombré" if carpeta_destino is None else "Moví"
        return Resultado(f"{verbo} {_hablado(origen.nombre)} {dicho}.", datos={"ruta": str(final), "antes": str(origen.ruta)})

    async def borrar_archivo(archivo: str, carpeta: str = "") -> Resultado:
        """Manda un archivo a la papelera de reciclaje; siempre pide el sí del usuario."""
        origen = await _un_archivo(archivo, carpeta)
        if origen is None:
            return Resultado(f"No encontré el archivo {archivo}.", ok=False)

        async def hacerlo() -> Resultado:
            ok = await asyncio.to_thread(plataforma.a_la_papelera, str(origen.ruta))
            return Resultado(f"Listo, {_hablado(origen.nombre)} está en la papelera." if ok else "No pude borrarlo.",
                             ok=ok)

        return Resultado(f"¿Mando {_hablado(origen.nombre)} a la papelera? Está en {origen.ruta.parent.name}.",
                         confirmar=hacerlo, datos={"archivo": str(origen.ruta)})

    carpeta_desc = {"type": "string", "description": "descargas, documentos, escritorio, imagenes, musica, videos, "
                    "el nombre de una subcarpeta (por ejemplo 'facturas en documentos') o una ruta. Por defecto descargas."}
    periodo_desc = {"type": "string", "description": "hoy, ayer, esta semana, este mes o vacío para cualquier fecha."}
    tipo_desc = {"type": "string", "description": "Opcional: " + ", ".join(TIPOS) + "."}

    registro.agregar(Habilidad(
        "abrir_carpeta",
        "Abre una carpeta en el Explorador de Windows: Descargas, Documentos, Escritorio, Imágenes o cualquier "
        "subcarpeta por su nombre. No necesitas mirar la pantalla.",
        abrir_carpeta, {"carpeta": carpeta_desc}, ["carpeta"],
    ))
    registro.agregar(Habilidad(
        "abrir_archivo",
        "Abre un archivo con su programa: por su nombre, o el último (ultimo=true) de una carpeta, por ejemplo "
        "'el último que descargué hoy' = ultimo true, carpeta descargas, periodo hoy. No necesitas mirar la pantalla.",
        abrir_archivo,
        {"nombre": {"type": "string", "description": "Parte del nombre del archivo (vacío si es el último)."},
         "carpeta": carpeta_desc, "ultimo": {"type": "boolean"}, "periodo": periodo_desc, "tipo": tipo_desc},
    ))
    registro.agregar(Habilidad(
        "archivos_recientes",
        "Dice qué archivos llegaron a una carpeta (por defecto Descargas), por ejemplo '¿qué descargué hoy?'.",
        archivos_recientes,
        {"carpeta": carpeta_desc, "periodo": periodo_desc, "tipo": tipo_desc, "cantidad": {"type": "integer"}},
    ))
    registro.agregar(Habilidad(
        "buscar_archivo", "Busca un archivo por su nombre en Descargas, Documentos, Escritorio y demás.",
        buscar_archivo, {"nombre": {"type": "string"}, "carpeta": carpeta_desc, "tipo": tipo_desc}, ["nombre"],
    ))
    registro.agregar(Habilidad(
        "listar_carpeta", "Dice qué carpetas y archivos hay dentro de una carpeta (cualquier carpeta o disco).",
        listar_carpeta, {"carpeta": carpeta_desc, "cantidad": {"type": "integer"}}, ["carpeta"],
    ))
    registro.agregar(Habilidad(
        "crear_carpeta", "Crea una carpeta nueva (por defecto en el Escritorio).", crear_carpeta,
        {"nombre": {"type": "string"}, "dentro": carpeta_desc}, ["nombre"],
    ))
    registro.agregar(Habilidad(
        "mover_archivo", "Mueve un archivo a otra carpeta, lo copia (copiar=true) o lo renombra (destino = nombre "
        "nuevo). archivo puede ser parte del nombre o 'ultimo' para el último de la carpeta. Nunca reemplaza otro.",
        mover_archivo,
        {"archivo": {"type": "string"}, "destino": {"type": "string"}, "copiar": {"type": "boolean"},
         "carpeta": carpeta_desc}, ["archivo", "destino"],
    ))
    registro.agregar(Habilidad(
        "borrar_archivo", "Manda un archivo a la papelera de reciclaje (pide confirmación al usuario antes).",
        borrar_archivo, {"archivo": {"type": "string"}, "carpeta": carpeta_desc}, ["archivo"], riesgosa=True,
    ))
    registro.agregar(Habilidad(
        "mostrar_archivo", "Abre la carpeta con un archivo ya seleccionado (por defecto el último de Descargas).",
        mostrar_archivo, {"nombre": {"type": "string"}, "carpeta": carpeta_desc},
    ))
