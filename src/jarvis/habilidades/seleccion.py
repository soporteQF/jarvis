"""Qué herramientas mandarle a la IA en cada turno.

Las 70 herramientas juntas pesan unos 7 500 tokens por pedido y el plan gratis de Groq deja pocos tokens
por minuto: con todo en cada pedido, el cerebro se quedaba sin cupo y respondía con error. Se mandan los
grupos que tocan con lo que dijiste (y los que se usaron hace poco), más un núcleo pequeño.
"""

from __future__ import annotations

import re

from ..texto import normalizar

# Siempre van: abrir/cerrar apps, buscar en internet, la hora y la memoria.
NUCLEO = {"sistema", "web", "tiempo", "memoria", "general"}

PALABRAS = {
    "agenda": r"recuerd|recordar|recordatorio|pendiente|alarma|despert|temporizador|timer|minuto|avisa|agenda|"
              r"manana|tarea|minero|estrategia|resumen|buenas noches|a las \d|posp|lunes|martes|miercoles|jueves|"
              r"viernes|sabado|domingo|semana|tengo algo|cita|reunion",
    "casa": r"luz|luces|foco|lampara|tele|televisor|television|fire|netflix|youtube en|prende|apaga|enciende|"
            r"escena|color|cuarto|sala|dormitorio|cocina|brillo de|dispositivo|casa",
    "archivos": r"archivo|carpeta|descarg|baje|bajado|documento|escritorio|pdf|excel|word|foto|imagen|video|mueve|copia|"
                r"renombra|borra|elimina|papelera|guarda|onedrive|disco",
    "pc": r"ventana|cierra todo|cierrame todo|todo cerrado|ajuste|configuracion|brillo|oscuro|claro|portapapeles|copiado|captura|pantallazo|bateria|"
          r"memoria ram|cpu|procesador|disco|wifi|bluetooth|pantalla",
    "navegador": r"navegador|chrome|edge|firefox|brave|opera|pagina|pestana|web|link|enlace|resultado|leeme|"
                 r"lee|resume|atras|adelante|baja|sube|busca|receta|noticia|correo|gmail",
    "manos": r"clic|click|presiona|toca|escribe|teclea|boton|pantalla|mira|ves|ventana|desplaza|scroll|"
             r"comando|powershell|terminal|selecciona|marca|pega|copia|spotify|whatsapp|mensaje|manda|envia|"
             r"chat|dentro de",
    "codigo": r"codigo|proyecto|repo|repositorio|vs code|visual studio|claude|programa|bug|commit",
    "mercado": r"precio|mnq|mes\b|nasdaq|s&p|sp500|dow|oro|petroleo|bitcoin|btc|eth|dolar|euro|vix|futuro|"
               r"mercado|bolsa|cotiza|grafico",
}
_COMPILADAS = {g: re.compile(p) for g, p in PALABRAS.items()}


def grupos_para(textos: list[str]) -> set[str]:
    elegidos = set(NUCLEO)
    for texto in textos:
        t = normalizar(texto or "")
        for grupo, patron in _COMPILADAS.items():
            if patron.search(t):
                elegidos.add(grupo)
    return elegidos


def usadas_hace_poco(mensajes: list, cuantos: int = 8) -> set[str]:
    """Nombres de herramientas que la IA llamó en los últimos mensajes."""
    nombres: set[str] = set()
    for m in mensajes[-cuantos:]:
        if not isinstance(m, dict):
            continue
        for llamada in m.get("tool_calls") or []:
            funcion = llamada.get("function") if isinstance(llamada, dict) else None
            if isinstance(funcion, dict) and funcion.get("name"):
                nombres.add(funcion["name"])
    return nombres


def textos_del_usuario(mensajes: list, cuantos: int = 2) -> list[str]:
    textos = []
    for m in reversed(mensajes):
        if isinstance(m, dict) and m.get("role") == "user":
            c = m.get("content")
            if isinstance(c, list):
                c = " ".join(p.get("text", "") for p in c if isinstance(p, dict))
            textos.append(c if isinstance(c, str) else "")
            if len(textos) >= cuantos:
                break
    return textos


def elegir(registro, mensajes: list) -> set[str]:
    grupos = grupos_para(textos_del_usuario(mensajes))
    nombres = {n for n in registro.nombres() if registro.grupos.get(n, "general") in grupos}
    return nombres | (usadas_hace_poco(mensajes) & set(registro.nombres()))
