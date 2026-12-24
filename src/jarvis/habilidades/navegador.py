"""El navegador: usar cualquiera de los instalados, abrir resultados, leer o resumir la
página abierta y moverse dentro de ella (atrás, pestañas, buscar en la página…)."""

from __future__ import annotations

import asyncio
import re
from urllib.parse import quote_plus

import httpx
from loguru import logger
from rapidfuzz import fuzz, process

from ..config import Config
from ..plataforma import Navegador, Plataforma
from ..texto import normalizar
from .registro import Habilidad, Registro, Resultado

# Cómo termina el título de la ventana de cada navegador.
TITULOS = ["Google Chrome", "Microsoft Edge", "Microsoft​ Edge", "Mozilla Firefox", "Brave", "Opera", "Vivaldi",
           "Arc", "Zen", "LibreWolf", "Chromium"]
ALIAS = {"google chrome": "chrome", "google": "chrome", "microsoft edge": "edge", "mozilla": "firefox",
         "mozilla firefox": "firefox", "opera gx": "opera gx", "brave browser": "brave"}
NAVEGAR = {
    "atras": "alt+izquierda", "volver": "alt+izquierda", "adelante": "alt+derecha", "recargar": "f5",
    "actualizar": "f5", "nueva_pestana": "ctrl+t", "cerrar_pestana": "ctrl+w", "siguiente_pestana": "ctrl+tab",
    "anterior_pestana": "ctrl+shift+tab", "reabrir_pestana": "ctrl+shift+t", "inicio_pagina": "inicio",
    "final_pagina": "fin", "acercar": "ctrl+mas", "alejar": "ctrl+menos", "zoom_normal": "ctrl+0",
    "pantalla_completa": "f11", "nueva_ventana": "ctrl+n", "incognito": "ctrl+shift+n", "historial": "ctrl+h",
    "descargas": "ctrl+j", "favorito": "ctrl+d",
}
MAX_LECTURA = 9000


def extraer_texto(html: str, url: str = "") -> tuple[str, str]:
    """(título, texto principal) de una página, sin menús ni publicidad."""
    titulo = ""
    m = re.search(r"<title[^>]*>(.*?)</title>", html or "", re.S | re.I)
    if m:
        titulo = re.sub(r"\s+", " ", m.group(1)).strip()
    texto = ""
    try:
        import trafilatura

        texto = trafilatura.extract(html, url=url or None, include_comments=False, include_tables=True,
                                    favor_recall=True) or ""
        meta = trafilatura.extract_metadata(html)
        if meta is not None and meta.title:
            titulo = meta.title
    except Exception as e:  # noqa: BLE001
        logger.debug(f"trafilatura no pudo: {e}")
    if not texto:
        sin = re.sub(r"(?is)<(script|style|nav|footer|header|noscript).*?</\1>", " ", html or "")
        texto = re.sub(r"\s+", " ", re.sub(r"(?s)<[^>]+>", " ", sin)).strip()
    return titulo, texto.strip()


def recortar(texto: str, maximo: int = MAX_LECTURA) -> str:
    if len(texto) <= maximo:
        return texto
    corte = texto.rfind(". ", 0, maximo)
    return texto[: corte + 1 if corte > maximo * 0.6 else maximo]


def registrar(registro: Registro, config: Config, plataforma: Plataforma) -> None:
    def elegir(nombre: str = "") -> Navegador | None:
        """El navegador que nombras, o el de Ajustes, o el predeterminado de Windows (None)."""
        lista = plataforma.navegadores()
        buscado = normalizar(nombre or config.navegador or "")
        buscado = ALIAS.get(buscado, buscado)
        if not buscado or not lista:
            return None
        nombres = [normalizar(n.nombre) for n in lista]
        if buscado in nombres:
            return lista[nombres.index(buscado)]
        mejor = process.extractOne(buscado, nombres, scorer=fuzz.WRatio, score_cutoff=80)
        return lista[mejor[2]] if mejor else None

    registro.navegador = elegir  # lo usan las habilidades de internet

    async def abrir_web(url: str, navegador: str = "") -> tuple[bool, str]:
        elegido = await asyncio.to_thread(elegir, navegador)
        if navegador and elegido is None:
            return False, f"No encontré {navegador} instalado."
        ok = await asyncio.to_thread(plataforma.abrir_url_en, url, elegido)
        return ok, f" en {elegido.nombre}" if elegido else ""

    registro.abrir_web = abrir_web

    async def navegadores() -> Resultado:
        lista = await asyncio.to_thread(plataforma.navegadores)
        if not lista:
            return Resultado("No pude ver qué navegadores tienes.", ok=False)
        defecto = next((n.nombre for n in lista if n.predeterminado), None)
        texto = "Tienes " + ", ".join(n.nombre for n in lista) + "."
        if defecto:
            texto += f" El predeterminado es {defecto}."
        if config.navegador:
            texto += f" Yo uso {config.navegador}."
        return Resultado(texto, datos={"navegadores": [n.nombre for n in lista], "predeterminado": defecto})

    async def abrir_en_navegador(que: str, navegador: str = "") -> Resultado:
        """Abre una dirección o busca algo en el navegador que digas."""
        t = que.strip()
        n = normalizar(t)
        if re.match(r"https?://", t):
            url = t
        elif re.fullmatch(r"[\w-]+(\.[\w-]+)+(/\S*)?", t.replace(" punto ", ".")):
            url = "https://" + t.replace(" punto ", ".")
        else:
            sitio = config.habilidades.sitios.get(n) or next(
                (v for k, v in config.habilidades.sitios.items() if normalizar(k) == n), None)
            url = sitio or "https://www.google.com/search?q=" + quote_plus(t)
        ok, en = await abrir_web(url, navegador)
        if not ok:
            return Resultado(en or "No pude abrir el navegador.", ok=False)
        return Resultado(f"Abriendo {t}{en}.", datos={"url": url})

    async def abrir_resultado(numero: int = 1, navegador: str = "") -> Resultado:
        """Abre uno de los resultados de la última búsqueda en internet."""
        resultados = getattr(registro, "ultimos_resultados", None) or []
        if not resultados:
            return Resultado("Primero busco algo en internet: dime qué buscar.", ok=False)
        i = max(1, min(int(numero or 1), len(resultados))) - 1
        r = resultados[i]
        ok, en = await abrir_web(r["fuente"], navegador)
        return Resultado(f"Abriendo {r['titulo'] or r['fuente']}{en}." if ok else "No pude abrirlo.", ok=ok,
                         datos={"url": r["fuente"]})

    async def _descargar(url: str) -> tuple[str, str]:
        async with httpx.AsyncClient(timeout=12, follow_redirects=True, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                          "Chrome/131.0 Safari/537.36", "Accept-Language": "es-PE,es;q=0.9,en;q=0.6"}) as c:
            r = await c.get(url)
            r.raise_for_status()
            return await asyncio.to_thread(extraer_texto, r.text, str(r.url))

    async def leer_pagina(url: str = "", modo: str = "resumen") -> Resultado:
        """Lee la página abierta en el navegador (o una dirección) para resumirla o leerla en voz alta."""
        if not url:
            await asyncio.to_thread(_al_navegador)
            url = await asyncio.to_thread(plataforma.url_activa) or ""
            url = url.strip() if re.match(r"https?://", url.strip()) else ""
        titulo, texto = "", ""
        if url:
            try:
                titulo, texto = await _descargar(url)
            except Exception as e:  # noqa: BLE001
                logger.info(f"No pude descargar {url}: {e}")
        if len(texto) < 400:
            # Páginas con tu sesión (correo, redes) o que no dejan descargarse: se copia el texto de la pestaña.
            copiado = await asyncio.to_thread(plataforma.copiar_pagina)
            if len(copiado) > len(texto):
                texto = re.sub(r"\n{3,}", "\n\n", copiado).strip()
        if len(texto) < 80:
            imagen = await asyncio.to_thread(plataforma.captura)
            palabras = await asyncio.to_thread(plataforma.leer_texto, imagen) if imagen is not None else None
            texto = " ".join(p.texto for p in palabras or [])
        if not texto:
            return Resultado("No pude leer la página.", ok=False)
        completo = normalizar(modo).startswith(("comp", "ente", "todo", "leer"))
        cuerpo = recortar(texto, MAX_LECTURA if completo else 7000)
        datos = {"titulo": titulo, "url": url, "texto": cuerpo, "recortado": len(cuerpo) < len(texto)}
        if completo:
            datos.pop("texto")
            datos["instruccion"] = "Léelo en voz alta tal cual, en orden, sin resumir ni comentar."
            return Resultado((titulo + ". " if titulo else "") + cuerpo, datos=datos)
        datos["instruccion"] = "Resúmelo en voz, en 3 a 5 frases claras, o responde lo que el usuario preguntó."
        return Resultado(f"Leí {titulo or 'la página'}.", datos=datos)

    def _al_navegador() -> bool:
        """Si adelante no hay un navegador, trae el último que usaste."""
        titulo = plataforma.titulo_activo()
        if any(t in titulo for t in TITULOS):
            return True
        for nombre in TITULOS:
            if plataforma.enfocar_ventana(nombre):
                return True
        return False

    async def navegar(accion: str, texto: str = "", numero: int = 0) -> Resultado:
        """Se mueve dentro del navegador: atrás, pestañas, buscar en la página, ir a una dirección…"""
        a = normalizar(accion).replace(" ", "_").replace("pestaña", "pestana")
        if not await asyncio.to_thread(_al_navegador):
            return Resultado("No veo ningún navegador abierto.", ok=False)
        if a in ("bajar", "subir"):
            ok = await asyncio.to_thread(plataforma.desplazar, "abajo" if a == "bajar" else "arriba", numero or 5)
        elif a == "ir_a_pestana":
            n = max(1, min(int(numero or 1), 9))
            ok = await asyncio.to_thread(plataforma.teclas, f"ctrl+{n}")
        elif a == "buscar_en_pagina":
            ok = await asyncio.to_thread(plataforma.teclas, "ctrl+f")
            await asyncio.sleep(0.3)
            ok = ok and await asyncio.to_thread(plataforma.escribir, texto, True)
        elif a == "ir_a":
            ok = await asyncio.to_thread(plataforma.teclas, "ctrl+l")
            await asyncio.sleep(0.2)
            ok = ok and await asyncio.to_thread(plataforma.escribir, texto, True)
        elif a in NAVEGAR:
            ok = await asyncio.to_thread(plataforma.teclas, NAVEGAR[a])
        else:
            return Resultado(f"No sé hacer {accion} en el navegador.", ok=False)
        await asyncio.sleep(0.4)
        return Resultado("Listo." if ok else "No pude.", ok=ok,
                         datos={"ventana_ahora": await asyncio.to_thread(plataforma.titulo_activo)})

    nav = {"type": "string", "description": "Opcional: Chrome, Edge, Firefox, Brave, Opera… (vacío = el de siempre)."}
    registro.agregar(Habilidad("navegadores", "Dice qué navegadores tiene instalados el usuario y cuál es el predeterminado.",
                               navegadores))
    registro.agregar(Habilidad(
        "abrir_en_navegador", "Abre una dirección, un sitio o una búsqueda de Google en el navegador que diga el usuario.",
        abrir_en_navegador, {"que": {"type": "string"}, "navegador": nav}, ["que"]))
    registro.agregar(Habilidad(
        "abrir_resultado", "Abre en el navegador uno de los resultados de la última búsqueda en internet (1 = primero).",
        abrir_resultado, {"numero": {"type": "integer"}, "navegador": nav}))
    registro.agregar(Habilidad(
        "leer_pagina", "Lee el texto de la página abierta en el navegador (o de una dirección) para resumirla, "
        "responder sobre ella o leerla completa en voz alta (modo completo).", leer_pagina,
        {"url": {"type": "string", "description": "Vacío = la pestaña abierta."},
         "modo": {"type": "string", "enum": ["resumen", "completo"]}}))
    registro.agregar(Habilidad(
        "navegar", "Se mueve en el navegador: " + ", ".join(sorted(NAVEGAR)) + ", bajar, subir, ir_a_pestana "
        "(numero), buscar_en_pagina (texto), ir_a (texto = dirección). Para entrar a un enlace usa hacer_clic con su "
        "texto.", navegar,
        {"accion": {"type": "string"}, "texto": {"type": "string"}, "numero": {"type": "integer"}}, ["accion"]))
