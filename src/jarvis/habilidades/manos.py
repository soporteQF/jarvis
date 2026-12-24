"""Habilidades para manejar cualquier app: ver la ventana, hacer clic, escribir, atajos.

La IA las encadena sola: abre la app, mira qué hay en la ventana, toca lo que
corresponde y escribe. Ejecutar comandos de PowerShell siempre pide tu "sí".
"""

from __future__ import annotations

import asyncio

from loguru import logger
from rapidfuzz import fuzz

from ..config import Config, llave
from ..plataforma import Plataforma
from ..texto import normalizar
from .registro import Habilidad, Registro, Resultado


def crear_ojos(config: Config):
    """La IA con visión (Groq), si hay llave y está activada."""
    clave = llave("GROQ_API_KEY")
    if not (config.ojos and clave):
        return None
    from ..vision import Ojos

    return Ojos(clave, config.modelo_ojos)


def buscar_texto(palabras, objetivo: str):
    """Busca una frase entre las palabras que leyó el OCR. Devuelve (x, y, texto) del centro."""
    buscado = normalizar(objetivo)
    if not palabras or not buscado:
        return None
    n = len(buscado.split())
    mejor = None
    for largo in {max(1, n - 1), n, n + 1}:
        for i in range(len(palabras) - largo + 1):
            grupo = palabras[i:i + largo]
            # Que estén en la misma línea
            if max(p.y for p in grupo) - min(p.y for p in grupo) > max(p.alto for p in grupo):
                continue
            texto = normalizar(" ".join(p.texto for p in grupo))
            if not texto:
                continue
            puntaje = fuzz.ratio(texto, buscado)
            if puntaje < (92 if len(buscado) <= 5 else 85):
                continue
            if mejor is None or puntaje > mejor[0]:
                x0 = min(p.x for p in grupo)
                y0 = min(p.y for p in grupo)
                x1 = max(p.x + p.ancho for p in grupo)
                y1 = max(p.y + p.alto for p in grupo)
                mejor = (puntaje, (x0 + x1) // 2, (y0 + y1) // 2, " ".join(p.texto for p in grupo))
    return mejor[1:] if mejor else None


def registrar(registro: Registro, config: Config, plataforma: Plataforma) -> None:
    ojos = crear_ojos(config)

    async def _ahora() -> str:
        await asyncio.sleep(0.5)  # que la app alcance a reaccionar
        return await asyncio.to_thread(plataforma.titulo_activo)

    async def _ubicar(objetivo: str):
        """Busca algo en la pantalla: primero el texto (OCR local), luego la IA con visión."""
        imagen = await asyncio.to_thread(plataforma.captura)
        if imagen is None:
            return None
        palabras = await asyncio.to_thread(plataforma.leer_texto, imagen)
        hallado = buscar_texto(palabras, objetivo)
        if hallado:
            return hallado[0], hallado[1], hallado[2], "texto"
        if ojos is not None:
            try:
                punto = await ojos.ubicar(imagen, objetivo)
            except Exception as e:  # noqa: BLE001
                logger.warning(f"Los ojos fallaron: {e}")
                punto = None
            if punto:
                return punto[0], punto[1], punto[2], "visión"
        return None
    async def ver_pantalla() -> Resultado:
        """Lista lo que se puede tocar en la ventana activa, con un número cada cosa."""
        titulo, elementos = await asyncio.to_thread(plataforma.ver_pantalla)
        if not titulo and not elementos:
            return Resultado("No pude leer la ventana activa.", ok=False)
        return Resultado(
            f"Ventana activa: {titulo}",
            datos={"ventana": titulo, "elementos": [e.linea() for e in elementos]},
        )

    async def ventanas_abiertas() -> Resultado:
        """Lista las ventanas abiertas."""
        lista = await asyncio.to_thread(plataforma.ventanas)
        return Resultado(f"Hay {len(lista)} ventanas abiertas.", datos={"ventanas": lista})

    async def cambiar_ventana(nombre: str) -> Resultado:
        """Trae al frente una ventana abierta por su nombre."""
        ventana = await asyncio.to_thread(plataforma.enfocar_ventana, nombre)
        if not ventana:
            return Resultado(f"No encontré una ventana de {nombre}.", ok=False)
        return Resultado(f"Cambié a {ventana}.")

    async def hacer_clic(elemento: str, doble: bool = False, derecho: bool = False) -> Resultado:
        """Hace clic en algo de la pantalla: por su número de ver_pantalla, su nombre o una descripción.

        Prueba en orden: los botones que la app expone, el texto que se ve en pantalla (OCR) y,
        si nada de eso sirve, una IA con visión que mira la captura.
        """
        elemento = str(elemento).strip()
        if not (doble or derecho):
            tocado = await asyncio.to_thread(plataforma.clic, elemento)
            if tocado:
                return Resultado(f"Hice clic en {tocado}.", datos={"ventana_ahora": await _ahora()})
        if elemento.isdigit():
            return Resultado(f"El número {elemento} ya no está en la ventana; usa ver_pantalla otra vez o "
                             "di el nombre del elemento.", ok=False)
        punto = await _ubicar(elemento)
        if punto is None:
            return Resultado(f"No veo '{elemento}' en la pantalla. Prueba con mirar_pantalla para ver qué hay.",
                             ok=False)
        x, y, que, como = punto
        ok = await asyncio.to_thread(plataforma.clic_en, x, y, "derecho" if derecho else "izquierdo", bool(doble))
        return Resultado(f"Hice clic en {que}." if ok else "No pude hacer clic.", ok=ok,
                         datos={"como": como, "punto": [x, y], "ventana_ahora": await _ahora()})

    async def mirar_pantalla(pregunta: str = "") -> Resultado:
        """Mira la pantalla y responde qué hay (o una pregunta sobre ella)."""
        imagen = await asyncio.to_thread(plataforma.captura)
        if imagen is None:
            return Resultado("No pude capturar la pantalla.", ok=False)
        if ojos is not None:
            try:
                return Resultado(await ojos.describir(imagen, pregunta),
                                 datos={"ventana_activa": await asyncio.to_thread(plataforma.titulo_activo)})
            except Exception as e:  # noqa: BLE001
                logger.warning(f"Los ojos fallaron: {e}")
        palabras = await asyncio.to_thread(plataforma.leer_texto, imagen) or []
        texto = " ".join(p.texto for p in palabras)[:1800]
        if not texto:
            return Resultado("No pude ver la pantalla: falta la llave de Groq para la visión.", ok=False)
        return Resultado("Esto es el texto que se ve en pantalla.", datos={"texto": texto})

    async def escribir_en(campo: str, texto: str, enter: bool = False) -> Resultado:
        """Hace clic en un campo (por su nombre o lo que dice) y escribe en él."""
        clic = await hacer_clic(campo)
        if not clic.ok:
            return clic
        await asyncio.sleep(0.2)
        ok = await asyncio.to_thread(plataforma.escribir, texto, bool(enter))
        return Resultado(f"Escribí en {campo}." if ok else "No pude escribir.", ok=ok,
                         datos={"ventana_ahora": await _ahora()})

    async def escribir_texto(texto: str, enter: bool = False) -> Resultado:
        """Escribe texto donde esté el cursor. enter=true presiona Enter al final."""
        ok = await asyncio.to_thread(plataforma.escribir, texto, bool(enter))
        return Resultado("Escrito." if ok else "No pude escribir.", ok=ok)

    async def presionar_teclas(teclas: str) -> Resultado:
        """Presiona un atajo de teclado, por ejemplo ctrl+s, alt+tab, win+d, enter, esc."""
        try:
            ok = await asyncio.to_thread(plataforma.teclas, teclas)
        except ValueError as e:
            return Resultado(str(e), ok=False)
        return Resultado(f"Presioné {teclas}." if ok else "No pude presionar las teclas.", ok=ok)

    async def desplazar(direccion: str = "abajo", veces: int = 3) -> Resultado:
        """Desplaza la ventana activa hacia arriba o abajo."""
        ok = await asyncio.to_thread(plataforma.desplazar, direccion, int(veces))
        return Resultado("Listo." if ok else "No pude desplazar.", ok=ok)

    async def ejecutar_comando(comando: str, para_que: str = "") -> Resultado:
        """Ejecuta un comando de PowerShell en la computadora. Siempre pide confirmación."""

        async def hacerlo() -> Resultado:
            ok, salida = await asyncio.to_thread(plataforma.powershell, comando)
            return Resultado("Listo." if ok else "El comando falló.", ok=ok, datos={"salida": salida})

        motivo = f" para {para_que}" if para_que else ""
        return Resultado(f"¿Ejecuto este comando{motivo}? {comando}", confirmar=hacerlo)

    p = {"type": "string"}
    for h in [
        Habilidad("ver_pantalla", "Lista los botones, campos, menús y enlaces de la ventana activa, numerados. "
                  "Úsala antes de hacer clic o escribir en una app. Para carpetas y archivos usa "
                  "abrir_carpeta o abrir_archivo, no esta.", ver_pantalla),
        Habilidad("ventanas_abiertas", "Lista las ventanas abiertas.", ventanas_abiertas),
        Habilidad("cambiar_ventana", "Trae al frente una ventana abierta.", cambiar_ventana,
                  {"nombre": p}, ["nombre"]),
        Habilidad("hacer_clic", "Hace clic en algo de la pantalla: número de ver_pantalla, el texto que muestra o una "
                  "descripción ('el botón azul de enviar', 'la carpeta Descargas'). Si la app no expone sus botones, "
                  "lee el texto de la pantalla o la mira con visión. doble=true doble clic, derecho=true clic derecho.",
                  hacer_clic, {"elemento": p, "doble": {"type": "boolean"}, "derecho": {"type": "boolean"}},
                  ["elemento"]),
        Habilidad("mirar_pantalla", "Mira la pantalla con visión y dice qué hay, o responde una pregunta sobre ella "
                  "('¿se abrió?', '¿qué dice el error?'). Úsala para comprobar que un paso salió bien.",
                  mirar_pantalla, {"pregunta": p}),
        Habilidad("escribir_en", "Hace clic en un campo (por su nombre o lo que dice) y escribe en él.",
                  escribir_en, {"campo": p, "texto": p, "enter": {"type": "boolean"}}, ["campo", "texto"]),
        Habilidad("escribir_texto", "Escribe texto donde está el cursor; enter=true lo envía o confirma.",
                  escribir_texto, {"texto": p, "enter": {"type": "boolean"}}, ["texto"]),
        Habilidad("presionar_teclas", "Presiona un atajo de teclado: ctrl+s, ctrl+t, alt+tab, win+d, enter, esc, f5...",
                  presionar_teclas, {"teclas": p}, ["teclas"]),
        Habilidad("desplazar", "Desplaza la ventana activa.", desplazar,
                  {"direccion": {"type": "string", "enum": ["arriba", "abajo"]}, "veces": {"type": "integer"}}),
        Habilidad("ejecutar_comando", "Ejecuta un comando de PowerShell (pide confirmación al usuario antes). "
                  "Úsalo solo si ninguna otra herramienta sirve.", ejecutar_comando,
                  {"comando": p, "para_que": {"type": "string", "description": "en pocas palabras, para qué"}},
                  ["comando"], riesgosa=True),
    ]:
        registro.agregar(h)
