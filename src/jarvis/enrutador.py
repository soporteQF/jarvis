"""Enrutador rápido: entiende los pedidos comunes en español sin esperar a la IA.

Idea tomada del jarvis de Nilanjan (MIT): lo simple (abrir apps, volumen, hora,
música) se resuelve en milisegundos con reglas; solo lo demás va al cerebro.
Las reglas trabajan sobre texto normalizado: sin tildes, en minúsculas.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .texto import normalizar, numero, sin_tildes


@dataclass
class Intencion:
    habilidad: str
    argumentos: dict[str, Any] = field(default_factory=dict)


_NOMBRES = "jarvis"


def _armar_prefijos() -> tuple[re.Pattern, re.Pattern]:
    prefijos = re.compile(
        r"^((eh+|este|ya|a ver|bueno|mira|oye|ok|okay)\s+)*"
        rf"((hey|hei|ey|oye|ok|okay|hola|buenas)\s+)?(({_NOMBRES})\s*)?"
        r"((por favor|porfa|porfavor)\s+)?"
        r"((me )?(puedes|podrias|podras)\s+|quiero que\s+|necesito que\s+)?"
        r"((por favor|porfa)\s+)?"
    )
    sufijos = re.compile(rf"\s+(por favor|porfa|porfavor|{_NOMBRES}|gracias)$")
    return prefijos, sufijos


_PREFIJOS, _SUFIJOS = _armar_prefijos()


def poner_nombre(nombre: str) -> None:
    """Si le cambias el nombre al asistente, también se quita de los pedidos ("Nova, abre Spotify")."""
    global _NOMBRES, _PREFIJOS, _SUFIJOS
    propio = normalizar(nombre).strip()
    _NOMBRES = "|".join(sorted({re.escape(propio), "jarvis"} - {""}, key=len, reverse=True))
    _PREFIJOS, _SUFIJOS = _armar_prefijos()

_COMPU = r"(la |el |mi )?(computadora|compu|pc|laptop|maquina|equipo|ordenador)"
_SI = {"si", "si hazlo", "si dale", "dale", "claro", "hazlo", "confirmo", "adelante", "ok",
       "okay", "si por favor", "si claro", "correcto", "afirmativo", "de una", "ya"}


# "¿me puedes prender la luz?" -> "prende la luz"; Whisper a veces escribe "habre".
_INFINITIVOS = {
    "prender": "prende", "encender": "enciende", "apagar": "apaga", "abrir": "abre", "cerrar": "cierra",
    "poner": "pon", "subir": "sube", "bajar": "baja", "buscar": "busca", "silenciar": "silencia",
    "pausar": "pausa", "minimizar": "minimiza", "maximizar": "maximiza", "bloquear": "bloquea",
    "reiniciar": "reinicia", "tomar": "toma", "activar": "activa", "desactivar": "desactiva", "quitar": "quita",
    "habre": "abre", "havre": "abre", "abri": "abre", "pone": "pon",
}


def limpiar(texto: str) -> str:
    t = normalizar(texto)
    anterior = None
    while anterior != t:
        anterior = t
        t = _PREFIJOS.sub("", t, count=1).strip()
        t = _SUFIJOS.sub("", t).strip()
    primera, _, resto = t.partition(" ")
    if primera in _INFINITIVOS:
        t = f"{_INFINITIVOS[primera]} {resto}".strip()
    return t


_NO = {"no", "no gracias", "mejor no", "cancela", "cancelalo", "nada", "olvidalo", "no lo hagas",
       "detente", "para", "no todavia", "todavia no", "negativo"}


def es_si(texto: str) -> bool:
    return limpiar(texto) in _SI


def es_no(texto: str) -> bool:
    t = limpiar(texto)
    return t in _NO or t.startswith("no ")


def _lugar(resto: str | None) -> str | None:
    if not resto:
        return None
    resto = re.sub(r"^(en|de)\s+", "", resto.strip())
    return resto or None


def _cantidad(resto: str | None, todo: str) -> int:
    """Cuánto subir o bajar: 'un poco' = 5, 'mucho' = 20, '20' = 20, nada = 10."""
    resto = re.sub(r"\b(un poco|un poquito|poquito|mas|un|el|volumen)\b", " ", resto or "")
    n = numero(resto) if re.search(r"\w", resto) else None
    if n:
        return n
    if "poco" in todo or "poquito" in todo:
        return 5
    if "mucho" in todo:
        return 20
    return 10


_LUZ = r"(la |las |los |el )?(luz|luces|foco|focos|lampara|lamparas)"
_TELE = r"(la |el )?(tele|tv|television|televisor|smart tv)"
_APPS_TELE = r"netflix|youtube|you tube|prime video|amazon|prime|disney plus|disney|max|hbo max|hbo|spotify|crunchyroll|twitch|youtube music|plex|apple tv|paramount|star"


def _escena_o_color(valor: str) -> dict | None:
    from .casa.wiz import COLORES, ESCENAS, SINONIMOS_ESCENA, TEMPERATURAS

    v = re.sub(r"^(modo|en modo|el modo|ambiente|escena|color|de color|en)\s+", "", valor.strip())
    v = re.sub(r"\s+(por favor)$", "", v)
    if SINONIMOS_ESCENA.get(v, v) in ESCENAS:
        return {"escena": v}
    if v in COLORES or v in TEMPERATURAS:
        return {"color": v}
    n = numero(v.replace("%", " ").replace("por ciento", " "))
    if n is not None and re.search(r"\d|ciento|cien|medio|mitad|maximo", v):
        return {"brillo": n}
    return None


_CARPETAS = r"descargas|documentos|escritorio|imagenes|fotos|musica|videos"
_ABRIR = r"abre|abreme|abrir|muestrame|ensename|entra a|entra al|entra en|ve a|ve al|anda a|anda al|vamos a|ingresa a|ingresa al"
_TIPO = r"archivo|descarga|cosa|pdf|imagen|foto|video|documento|excel|word|zip"


def _archivos(t: str) -> Intencion | None:
    m = re.fullmatch(rf"({_ABRIR}) (la |el |mis |mi )?(carpeta (de )?)?(mis )?(?P<c>{_CARPETAS})", t)
    if m:
        return Intencion("abrir_carpeta", {"carpeta": m.group("c")})
    if re.fullmatch(rf"({_ABRIR}) (el )?(explorador|explorador de (archivos|windows)|este equipo|mi pc)", t):
        return Intencion("abrir_carpeta", {"carpeta": "explorador"})
    m = re.fullmatch(rf"({_ABRIR}) (la )?carpeta (?P<c>.+)", t)
    if m and _es_un_nombre(m.group("c")) and not re.search(r"\b(esta|en)\b", m.group("c")):
        return Intencion("abrir_carpeta", {"carpeta": m.group("c")})
    m = re.fullmatch(
        rf"(abre|abreme|abrir|muestrame|pon) (el |la |lo )?(ultimo|ultima|mas reciente)( (?P<tipo>{_TIPO}))?"
        rf"( (que )?(descargue|baje|descargado|bajado|descargada|bajada|llego|guarde))?( (?P<p>hoy|ayer))?"
        rf"( (en|de) (?P<c>{_CARPETAS}))?( (?P<p2>hoy|ayer))?", t)
    if m:
        tipo = m.group("tipo")
        tipo = None if tipo in (None, "archivo", "descarga", "cosa") else tipo
        return Intencion("abrir_archivo", {"ultimo": True, "carpeta": m.group("c") or "descargas",
                                           "periodo": m.group("p") or m.group("p2") or "", "tipo": tipo or ""})
    m = re.fullmatch(rf"(que|cuales) (archivos )?(descargue|baje|he descargado|llegaron)( (?P<p>hoy|ayer|esta semana))?|"
                     rf"(dime )?que hay (nuevo )?en (?P<c>{_CARPETAS})( (?P<p2>hoy|ayer))?|(dime )?que archivos hay( ahi)?", t)
    if m:
        return Intencion("archivos_recientes", {"carpeta": m.group("c") or "descargas",
                                                "periodo": m.group("p") or m.group("p2") or ""})
    return None


def interpretar_pasos(texto: str) -> list[Intencion] | None:
    """Si el pedido trae varios pasos y todos son atajos, devuelve la lista ya ordenada.

    Junta lo que sobra: "entra al explorador" seguido de "abre descargas" es una sola ventana, y
    "abre descargas" + "abre el último archivo" busca el archivo en esa carpeta.
    """
    partes = [p for p in dividir(texto) if limpiar(p)]
    if len(partes) < 2:
        return None
    pasos = [interpretar(p) for p in partes]
    if any(p is None for p in pasos):
        return None
    pasos = [p for p in pasos if p is not None]
    limpio: list[Intencion] = []
    for paso in pasos:
        previo = limpio[-1] if limpio else None
        if previo and previo.habilidad == "abrir_carpeta" and previo.argumentos.get("carpeta") == "explorador" \
                and paso.habilidad == "abrir_carpeta":
            limpio[-1] = paso
            continue
        if previo and previo.habilidad == "abrir_carpeta" and paso.habilidad in ("abrir_archivo", "archivos_recientes") \
                and paso.argumentos.get("carpeta", "descargas") == "descargas":
            paso = Intencion(paso.habilidad, {**paso.argumentos, "carpeta": previo.argumentos["carpeta"]})
        limpio.append(paso)
    return limpio


def _agenda(t: str) -> Intencion | None:
    if re.fullmatch(r"(buenas noches|noches|me voy a dormir|modo noche|apaga todo|apagalo todo|rutina de buenas noches)"
                    r"( jarvis)?", t):
        return Intencion("buenas_noches")
    if re.fullmatch(r"(buenos dias|buen dia|dame (mi|el) resumen( del dia)?|resumen del dia|que tengo (para )?hoy|"
                    r"mi resumen)", t):
        return Intencion("resumen_del_dia")
    if re.fullmatch(r"(apaga|apagala|apaga la|para|para la|quita|quitala|detén|deten)( la)? alarma|"
                    r"ya me (levante|desperte)|ya estoy despierto", t):
        return Intencion("apagar_alarma")
    m = re.fullmatch(r"(posponla|pospon|posponer|pospon la alarma|posponla por|dame|deja)( (?P<n>\w+) minutos)?( mas)?"
                     r"|(?P<n2>\w+) minutos mas", t)
    if m and (t.startswith("pospon") or m.group("n2") or (m.group("n") and t.endswith("mas"))):
        n = numero(m.group("n") or m.group("n2") or "") or 10
        return Intencion("posponer_alarma", {"minutos": n})
    m = re.fullmatch(r"(despiertame|levantame) (?P<c>.+)|(pon|ponme|programa|crea)( una| la)? alarma (para |a |de )?(?P<c2>.+)",
                     t)
    if m:
        return Intencion("poner_alarma", {"cuando": m.group("c") or m.group("c2")})
    m = re.fullmatch(r"((pon|ponme|programa|inicia)( un)? )?temporizador( de)? (?P<n>[\w ]+?) (?P<u>minutos?|segundos?|horas?)"
                     r"( (para|que) (?P<p>.+))?|avisame en (?P<n2>[\w ]+?) (?P<u2>minutos?|segundos?)", t)
    if m:
        n = numero(m.group("n") or m.group("n2") or "")
        if n is None and (m.group("n") or m.group("n2") or "").strip() in ("un", "una"):
            n = 1
        if n is not None:
            unidad = m.group("u") or m.group("u2")
            if unidad.startswith("seg"):
                return Intencion("temporizador", {"segundos": n, "para_que": m.group("p") or ""})
            return Intencion("temporizador", {"minutos": n * (60 if unidad.startswith("hora") else 1),
                                              "para_que": m.group("p") or ""})
    if re.fullmatch(r"(que alarmas tengo|mis alarmas|tengo alarmas( puestas)?|a que hora (es|suena) (mi|la) alarma)", t):
        return Intencion("alarmas")
    m = re.fullmatch(r"(quita|quitame|borra|cancela|elimina)( la| el| las| todas las)? (alarmas?|temporizador)( de| de las| para)?"
                     r"(?P<c> .+)?", t)
    if m:
        cual = (m.group("c") or "").strip()
        if "todas" in t:
            cual = "todas"
        elif "temporizador" in t and not cual:
            cual = "temporizador"
        return Intencion("quitar_alarma", {"cual": cual})
    m = re.fullmatch(r"(recuerdame|recordarme|recuerda me|anota|anotame|apunta|apuntame)( que)? (?P<q>.+)", t)
    if m and not re.match(r"(lo que|que te dije|quien|como)\b", m.group("q")):
        return Intencion("recordar_algo", {"que": m.group("q")})
    if re.fullmatch(r"(que|cuales) (tengo pendiente|pendientes tengo|son mis pendientes)|(mis )?pendientes|"
                    r"que me tenias que recordar|que tengo que hacer", t):
        return Intencion("pendientes")
    m = re.fullmatch(r"(tacha|ya hice|ya termine|marca como hecho)( lo de| el pendiente de| el pendiente)? (?P<q>.+)", t)
    if m:
        return Intencion("terminar_pendiente", {"que": m.group("q")})
    if re.fullmatch(r"(que|que cosa|que hay de nuevo|que novedades hay|que hay nuevo) (encontro|hizo|hay en|del|en el|de)( el)? "
                    r"minero( anoche| hoy)?|novedades del minero|que encontro el minero( anoche| hoy)?|"
                    r"(que tal|como va|como esta) (el|mi) minero", t):
        return Intencion("minero", {"que": "estado" if re.search(r"como va|como esta|que tal", t) else "novedades"})
    return None


_NAVEGADORES = r"chrome|google chrome|edge|microsoft edge|firefox|mozilla|brave|opera gx|opera|vivaldi|arc|zen"
_ORDINALES = {"primer": 1, "primero": 1, "1": 1, "uno": 1, "segundo": 2, "2": 2, "dos": 2, "tercer": 3, "tercero": 3,
              "3": 3, "tres": 3, "cuarto": 4, "4": 4, "cuatro": 4, "ultimo": 4}


def _navegador(t: str) -> Intencion | None:
    m = re.fullmatch(rf"(abre|abreme|entra a|pon|busca|buscame) (?P<q>.+?) (en|con) (el )?(?P<n>{_NAVEGADORES})", t)
    if m:
        q = m.group("q")
        return Intencion("abrir_en_navegador", {"que": q, "navegador": m.group("n")})
    m = re.fullmatch(r"(abre|abreme|entra a|entra al|muestrame) (el )?(?P<o>\w+) (resultado|link|enlace)( de la busqueda)?",
                     t)
    if m and m.group("o") in _ORDINALES:
        return Intencion("abrir_resultado", {"numero": _ORDINALES[m.group("o")]})
    if re.fullmatch(r"(leeme|lee|puedes leerme|leelo|leemelo)( toda| todo)?( esta| la| esa| el| este)? (pagina|articulo|nota|noticia|web)"
                    r"( completa| completo| entera| entero)?|leeme lo que dice (la pagina|el articulo)", t):
        return Intencion("leer_pagina", {"modo": "completo"})
    acciones = [
        (r"(vuelve |regresa |ve )?(atras|a la pagina anterior)|regresa", "atras"),
        (r"(ve )?(adelante|a la pagina siguiente)", "adelante"),
        (r"(abre )?(una )?nueva pestana", "nueva_pestana"),
        (r"cierra (esta |la )?pestana", "cerrar_pestana"),
        (r"(ve a la |pasa a la )?(siguiente|proxima) pestana", "siguiente_pestana"),
        (r"(ve a la |vuelve a la )?pestana anterior", "anterior_pestana"),
        (r"(recarga|actualiza|refresca)( la| esta)? pagina", "recargar"),
        (r"(baja|bajale|scroll|desliza)( un poco| mas)?( la| esta)? pagina|baja un poco|baja mas", "bajar"),
        (r"(sube|subele)( un poco| mas)?( la| esta)? pagina|sube un poco( la pagina)?", "subir"),
        (r"(ve |anda )?(al )?(inicio|principio) de la pagina", "inicio_pagina"),
        (r"(ve |anda )?(al )?final de la pagina", "final_pagina"),
    ]
    for patron, accion in acciones:
        if re.fullmatch(patron, t):
            return Intencion("navegar", {"accion": accion})
    m = re.fullmatch(r"(ve a la |anda a la |abre la )pestana (?P<n>\d|uno|dos|tres|cuatro|cinco)", t)
    if m:
        n = {"uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5}.get(m.group("n")) or int(m.group("n"))
        return Intencion("navegar", {"accion": "ir_a_pestana", "numero": n})
    m = re.fullmatch(r"busca (?P<q>.+) en (la|esta) pagina", t)
    if m:
        return Intencion("navegar", {"accion": "buscar_en_pagina", "texto": m.group("q")})
    return None


def _pc(t: str) -> Intencion | None:
    m = re.fullmatch(r"(minimiza|maximiza|restaura|cierra)( esta| la)? ventana( de (?P<n>.+))?|"
                     r"(?P<a2>minimiza|maximiza) (?P<n2>.+)", t)
    if m and not (m.group("n2") and m.group("n2") in ("todo", "todas", "todas las ventanas")):
        accion = (m.group(1) or m.group("a2"))
        nombre = m.group("n") or m.group("n2") or ""
        accion = {"minimiza": "minimizar", "maximiza": "maximizar", "restaura": "restaurar", "cierra": "cerrar"}[accion]
        return Intencion("ventana", {"accion": accion, "nombre": nombre})
    if re.fullmatch(r"(muestrame |muestra |ve al |ir al |llevame al )?(el )?escritorio|minimiza todo( las ventanas)?|"
                    r"minimiza todas las ventanas", t):
        return Intencion("ventana", {"accion": "escritorio"})
    m = re.fullmatch(r"(abre |abreme |muestrame |entra a )?(la |los )?(configuracion|ajustes|opciones) (de |del |de la )?"
                     r"(?P<c>.+)", t)
    if m:
        return Intencion("abrir_ajuste", {"cual": m.group("c")})
    if re.fullmatch(r"(abre |abreme )?(la )?(configuracion|ajustes)( de windows)?", t):
        return Intencion("abrir_ajuste", {"cual": "configuracion"})
    m = re.fullmatch(r"(abre |abreme )(el |la )?(?P<c>administrador de tareas|panel de control|"
                     r"administrador de dispositivos|papelera( de reciclaje)?)", t)
    if m:
        return Intencion("abrir_ajuste", {"cual": m.group("c")})
    m = re.fullmatch(r"(sube|subele|aumenta|baja|bajale|reduce)( el| un poco el)? brillo( de la pantalla| de la laptop)?( un poco)?", t)
    if m:
        return Intencion("brillo", {"accion": "subir" if m.group(1).startswith(("sub", "aum")) else "bajar"})
    m = re.fullmatch(r"(pon |ponme )?(el )?brillo (al |a |en )?(?P<n>\d{1,3})( %| por ciento)?", t)
    if m:
        return Intencion("brillo", {"nivel": int(m.group("n"))})
    m = re.fullmatch(r"(activa|pon|ponme|cambia a|usa) (el )?modo (?P<m>oscuro|claro)|"
                     r"(desactiva|quita) (el )?modo oscuro", t)
    if m:
        return Intencion("modo_oscuro", {"activar": m.group("m") == "oscuro"})
    if re.fullmatch(r"(toma|tomame|haz|hazme|saca|sacame|guarda) (una )?captura( de pantalla)?", t):
        return Intencion("captura_pantalla")
    if re.fullmatch(r"(cuanta|que) bateria (tengo|me queda|tiene la laptop)|como esta (la pc|la laptop|la computadora)|"
                    r"estado de la (pc|laptop|computadora)|cuanta memoria (estoy usando|queda)", t):
        return Intencion("estado_pc")
    return None


def dividir(texto: str) -> list[str]:
    """Separa un pedido con varios pasos: "entra al explorador, abre descargas y abre el último archivo"."""
    t = sin_tildes(texto.lower())
    verbos = r"abre|abreme|entra|ve|anda|pon|prende|apaga|cierra|sube|baja|busca|muestrame|dime|ingresa"
    partes = re.split(rf"\s*[,;]\s*(?:y\s+|luego\s+|despues\s+)?|\.\s+|\s+(?:y luego|y despues|luego|despues|y)\s+"
                      rf"(?=(?:{verbos})\b)", t)
    return [p for p in (normalizar(x) for x in partes if x) if p]


_FIRE = r"(?:fire ?(?:tv|stick)?|firestick|amazon fire(?: ?tv)?|el amazon|amazon)"


def _casa(t: str) -> Intencion | None:
    # Código para enlazar la Google TV (6 letras y números), escrito o dicho
    m = re.fullmatch(r"(el )?(codigo|pin)( de (la tele|la television|el televisor))?( es)?:? ?(?P<c>(?:[0-9a-z] ?){6})", t)
    if m and re.search(r"\d", m.group("c")):
        return Intencion("codigo_tele", {"codigo": m.group("c").replace(" ", "").upper()})
    # Fire TV: misma forma de hablar que con la tele, pero diciendo "el Fire TV"
    if re.search(rf"\b{_FIRE}\b", t) and not re.search(r"\b(la tele|el televisor|la television)\b", t):
        cambiado = re.sub(rf"\b(en el|del|al|el|en)? ?{_FIRE}\b",
                          lambda m: {"en el": "en la tele", "en": "en la tele", "del": "de la tele", "al": "a la tele"}
                          .get((m.group(1) or "").strip(), "la tele"), t).strip()
        tele = _casa(cambiado)
        if tele is not None and tele.habilidad == "tele":
            return Intencion("fire_tv", tele.argumentos)
        m = re.fullmatch(rf"(pausa|pon pausa a|dale play a|reanuda|adelanta|retrocede)( a)? la tele", cambiado)
        if m:
            accion = {"pausa": "pausa", "pon pausa a": "pausa", "dale play a": "play", "reanuda": "play",
                      "adelanta": "adelantar", "retrocede": "retroceder"}[m.group(1)]
            return Intencion("fire_tv", {"accion": accion})
    # Tele
    m = re.fullmatch(rf"(prende|prendeme|enciende|enciendeme|apaga|apagame) {_TELE}", t)
    if m:
        return Intencion("tele", {"accion": "apagar" if t.startswith("apaga") else "prender"})
    m = re.fullmatch(rf"(pon|ponme|abre|abreme|entra a|ve a|quiero ver) (?P<app>{_APPS_TELE}) (en|a) {_TELE}|"
                     rf"(pon|ponme) {_TELE} en (?P<app2>{_APPS_TELE})", t)
    if m:
        return Intencion("tele", {"accion": "abrir", "app": m.group("app") or m.group("app2")})
    m = re.fullmatch(rf"(sube|subir|subele|baja|bajar|bajale)( el)?( volumen)?( (de|a) {_TELE})(?P<r> .*)?|"
                     rf"(sube|baja)( el)? volumen (de|a) {_TELE}(?P<r2> .*)?", t)
    if m:
        resto = (m.group("r") or m.group("r2") or "").strip()
        n = numero(resto) if re.search(r"\d", resto) else None
        return Intencion("tele", {"accion": "subir" if t.startswith("sub") else "bajar", "cantidad": n or 3})
    m = re.fullmatch(rf"(pon|deja|cambia)( el)? volumen (de|a) {_TELE} (a|al|en) (?P<n>.+)", t)
    if m and numero(m.group("n")) is not None:
        return Intencion("tele", {"accion": "volumen", "cantidad": numero(m.group("n"))})
    if re.fullmatch(rf"(silencia|mutea|quitale el sonido a) {_TELE}", t):
        return Intencion("tele", {"accion": "silenciar"})

    # Luces
    m = re.fullmatch(rf"(?P<v>prende|prendeme|enciende|enciendeme|apaga|apagame|apague) {_LUZ}( (de|del|en) (?P<d>.+))?", t)
    if m:
        return Intencion("luces", {"accion": "apagar" if m.group("v").startswith("apag") else "prender",
                                   "donde": m.group("d")})
    m = re.fullmatch(rf"(pon|ponme|cambia|deja|sube|baja)? ?{_LUZ}( (de|del) (?P<d>.+?))? (en|a|al|de) (?P<v>.+)", t)
    if m:
        extra = _escena_o_color(m.group("v"))
        if extra:
            return Intencion("luces", {"accion": "prender", "donde": m.group("d"), **extra})
    m = re.fullmatch(r"(pon |activa |ponme )?(el )?modo (?P<v>.+?)( en (?P<d>.+))?", t)
    if m:
        extra = _escena_o_color("modo " + m.group("v"))
        if extra and "escena" in extra:
            return Intencion("luces", {"accion": "prender", "donde": m.group("d"), **extra})
    return None


_CANTIDAD = re.compile(r"( (un|el|al|a|en|poco|poquito|mas|mucho|bastante|todo|\d+|%|por|ciento|"
                       r"cero|uno|dos|tres|cinco|diez|quince|veinte|treinta|cuarenta|cincuenta))*")


def _solo_cantidad(resto: str | None, nombro_volumen: bool) -> bool:
    """"súbele un poco" o "sube el volumen de la música" sí; "sube la luz" o "baja la página" no."""
    if nombro_volumen:
        return not re.search(r"\b(tele|tv|television|televisor|fire|amazon)\b", resto or "")
    return bool(_CANTIDAD.fullmatch(resto or ""))


def _es_un_nombre(x: str) -> bool:
    """Lo que viene después de "abre"/"cierra" es el nombre de una app o sitio, no otro pedido:
    "abre chrome y busca vuelos" o "abre whatsapp y mándale un mensaje" van a la IA."""
    return len(x.split()) <= 5 and not re.search(r"\b(y|que|para|con|donde|luego|despues)\b", x)


def interpretar(texto: str) -> Intencion | None:
    """Convierte lo que dijiste en una intención, o None si debe pensarlo la IA."""
    t = limpiar(texto)
    if not t:
        return None

    # --- control del propio Jarvis
    if re.fullmatch(r"(para|detente|callate|silencio|stop|basta|alto|ya basta|shh+)", t):
        return Intencion("callar")
    if re.fullmatch(
        r"(gracias|muchas gracias|eso es todo|eso seria todo|nada mas|ya esta|duermete|"
        r"a dormir|descansa|hasta luego|chao|adios|nos vemos|listo gracias|ok gracias|"
        rf"puedes descansar|ya no necesito nada)( ({_NOMBRES}))?",
        t,
    ):
        return Intencion("dormir")

    # --- memoria
    if re.fullmatch(r"(olvida|olvidate de|borra) (eso|lo que te dije|lo ultimo|eso de tu memoria|lo que acabo de decir)"
                    r"( de tu memoria)?( por favor)?", t):
        return Intencion("olvidar_eso")

    # --- apagado
    if re.fullmatch(r"(cancela|cancelar|anula|deten)( el)? (apagado|reinicio)|no (te )?apagues|no reinicies", t):
        return Intencion("cancelar_apagado")
    if re.fullmatch(rf"(apaga|apagar|apagame) {_COMPU}", t):
        return Intencion("apagar_pc", {"reiniciar": False})
    if re.fullmatch(rf"(reinicia|reiniciar|reiniciame) {_COMPU}", t):
        return Intencion("apagar_pc", {"reiniciar": True})
    if re.fullmatch(rf"(bloquea|bloquear|bloqueame) ({_COMPU}|(la )?pantalla|(la )?sesion)", t):
        return Intencion("bloquear_pc")

    # --- precios: "¿cómo va el MNQ?", "precio del oro"
    m = re.fullmatch(r"(?:(?:cual es el |dame el |dime el )?precio (?:del |de |actual del )?|(?:como|que tal) (?:va|esta|anda) "
                     r"(?:el |la )?|(?:a )?cuanto (?:esta|va|cotiza) (?:el |la )?|como abrio (?:el )?|grafico (?:del |de )?)"
                     r"(?P<s>mnq|mes|nq|es|ym|nasdaq|micro nasdaq|s&p|s p 500|s&p 500|sp500|dow|dow jones|oro|petroleo|"
                     r"bitcoin|btc|ethereum|eth|euro|dolar|vix)(?: hoy| ahora)?", t)
    if m:
        return Intencion("precio", {"simbolo": m.group("s")})

    # --- agenda: recordatorios, alarmas, minero, rutinas
    ag = _agenda(t)
    if ag is not None:
        return ag

    # --- navegador
    nav = _navegador(t)
    if nav is not None:
        return nav

    # --- la laptop: ventanas, ajustes, brillo
    pc = _pc(t)
    if pc is not None:
        return pc

    # --- archivos y carpetas
    archivo = _archivos(t)
    if archivo is not None:
        return archivo

    # --- casa: luces y tele (antes que el volumen de la laptop)
    casa = _casa(t)
    if casa is not None:
        return casa

    # --- volumen
    if re.fullmatch(rf"(silencia|mutea|mute|quita el (sonido|audio)|silencia (el )?(audio|sonido|todo)|sin sonido)( {_COMPU})?", t):
        return Intencion("volumen", {"accion": "silenciar"})
    if re.fullmatch(r"((quita|desactiva|saca) el silencio|activa el (sonido|audio)|desmutea|devuelve el sonido)", t):
        return Intencion("volumen", {"accion": "activar"})
    m = re.fullmatch(r"(pon|poner|ponme|deja|dejar|ajusta|ajustar|sube|subir|baja|bajar|cambia|cambiar)? ?(el )?(volumen|sonido)( (al|a|en))? (?P<n>.+?)( %| por ?ciento)?", t)
    relativo = bool(m) and bool(re.match(r"(sube|subir|baja|bajar)\b", t)) and not re.search(r"\b(al|a|en)\b", t)
    if m and not relativo and numero(m.group("n")) is not None and re.search(r"\d|\b(cero|diez|veinte|treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa|cien|maximo|medio|mitad)\b", m.group("n")):
        return Intencion("volumen", {"accion": "poner", "nivel": numero(m.group("n"))})
    # Subir o bajar sin decir qué: solo es el volumen si no nombra otra cosa ("sube la luz" va a la IA).
    m = re.fullmatch(r"(sube|subir|subele|subelo|aumenta|aumentar|alza)( el)?(?P<v> (volumen|sonido|audio))?(?P<r> .*)?|mas (fuerte|volumen|alto)", t)
    if m and _solo_cantidad(m.group("r"), bool(m.group("v"))):
        return Intencion("volumen", {"accion": "subir", "nivel": _cantidad(m.group("r"), t)})
    m = re.fullmatch(r"(baja|bajar|bajale|bajalo|disminuye|disminuir|reduce|reducir)( el)?(?P<v> (volumen|sonido|audio))?(?P<r> .*)?|mas (bajo|despacio)|menos (volumen|ruido)", t)
    if m and _solo_cantidad(m.group("r"), bool(m.group("v"))):
        return Intencion("volumen", {"accion": "bajar", "nivel": _cantidad(m.group("r"), t)})

    # --- música y video
    if re.fullmatch(r"(pausa|pausar|pausalo|pausala|pon pausa|deten|para)( la| el)?( (musica|cancion|video|reproduccion))?", t):
        return Intencion("multimedia", {"accion": "play_pausa"})
    if re.fullmatch(r"(reanuda|reanudar|continua|sigue|play|dale play|reproduce|quita la pausa|pon (la )?musica)( la| el)?( (musica|cancion|video))?", t):
        return Intencion("multimedia", {"accion": "play_pausa"})
    if re.fullmatch(r"(siguiente|la siguiente|pasa|salta|cambia|otra)( (la|esta|de))?( (cancion|tema|video))?|siguiente (cancion|tema|video)", t) and t not in ("pasa", "cambia"):
        return Intencion("multimedia", {"accion": "siguiente"})
    if re.fullmatch(r"((la )?(cancion|tema|video) )?anterior|regresa( la)?( (cancion|tema))?|vuelve a la (cancion )?anterior", t):
        return Intencion("multimedia", {"accion": "anterior"})

    # --- YouTube y Google
    m = re.fullmatch(r"(?P<v>pon|ponme|reproduce|busca|buscame|abre) (?P<q>.+?) en youtube", t)
    if m:
        return Intencion("buscar_youtube", {"consulta": m.group("q"), "reproducir": m.group("v") != "busca"})
    m = re.fullmatch(r"(busca|buscame) en youtube (?P<q>.+)", t)
    if m:
        return Intencion("buscar_youtube", {"consulta": m.group("q"), "reproducir": False})
    m = re.fullmatch(r"(busca|buscame|googlea|investiga) (?P<q>.+?) en (google|el navegador|chrome)|(busca|buscame) en google (?P<q2>.+)|googlea (?P<q3>.+)", t)
    if m:
        return Intencion("buscar_google", {"consulta": m.group("q") or m.group("q2") or m.group("q3")})

    # --- hora, fecha, mercado, clima
    m = re.fullmatch(r"(que hora es|que horas son|dime la hora|la hora|hora)( (?P<l>(en|de) .+))?", t)
    if m:
        return Intencion("hora", {"lugar": _lugar(m.group("l"))})
    if re.fullmatch(r"(que (dia|fecha) es( hoy)?|a cuanto estamos( hoy)?|que fecha tenemos|en que fecha estamos|dime la fecha)", t):
        return Intencion("fecha")
    if re.search(r"(falta|abre|cierra|apertura|cierre).*(mercado|bolsa|nueva york|nasdaq|wall street|sesion|apertura|futuros)", t) \
            or re.fullmatch(r"(cuanto falta para (la )?(apertura|el cierre)|esta abierto el mercado|el mercado esta abierto)", t):
        return Intencion("mercado")
    m = re.fullmatch(r"(que |como esta el |como esta )?(clima|tiempo) (hace|hay|tenemos|va a hacer)( hoy)?( (?P<l>en .+))?|(que |como esta el )?clima( de hoy)?( (?P<l2>en .+))?|(va a llover|llovera)( hoy| manana)?( (?P<l3>en .+))?|cuantos grados hace( (?P<l4>en .+))?", t)
    if m:
        lugar = m.group("l") or m.group("l2") or m.group("l3") or m.group("l4")
        return Intencion("clima", {"ciudad": _lugar(lugar)})

    # --- abrir y cerrar
    m = re.fullmatch(r"(cierra|cerrar|cierrame|cierre) (?P<x>.+)", t)
    if m and _es_un_nombre(m.group("x")) and not re.search(r"\b(pestana|pestanas|todo|todas|ventanas)\b", m.group("x")):
        return Intencion("cerrar_app", {"nombre": m.group("x")})
    m = re.fullmatch(r"(abre|abrir|abreme) (el |mi )?(proyecto|repo|repositorio|codigo de|codigo del proyecto) (?P<x>.+?)( en (vs code|visual studio code|visual))?", t)
    if m:
        return Intencion("abrir_proyecto", {"proyecto": m.group("x")})
    m = re.fullmatch(r"(abre|abrir|abreme|ejecuta|lanza|inicia|iniciame|arranca|entra a|entra en|ve a|anda a|vamos a) (?P<x>.+)", t)
    if m and _es_un_nombre(m.group("x")) and not re.search(rf"\b({_TIPO}|excel|powerpoint|correo)s? (de|del|que)\b|"
                                                         rf"\b(archivo|documento|pdf|correo)s?\b", m.group("x")):
        return Intencion("abrir", {"nombre": m.group("x")})
    return None
