"""Recordatorios, pendientes, alarmas, temporizadores, el minero y las rutinas (buenas noches,
resumen de la mañana)."""

from __future__ import annotations

import asyncio
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from loguru import logger

from .. import minero as mi
from ..agenda import Agenda, abrir, decir_hora, parsear_cuando
from ..config import Config
from ..plataforma import Plataforma
from ..texto import normalizar
from .registro import Habilidad, Registro, Resultado

SI_PALABRAS = ("ya", "listo", "hecho", "ok")


def registrar(registro: Registro, config: Config, plataforma: Plataforma, agenda: Agenda | None = None) -> None:
    zona = config.usuario.zona_horaria
    ag = agenda or abrir()
    registro.agenda = ag
    registro.avisador = None  # lo pone la tubería de voz cuando arranca

    def ahora() -> datetime:
        return datetime.now(ZoneInfo(zona))

    def despertar_pc(aviso) -> None:
        from ..avisador import clave_despertar

        if aviso.momento and aviso.tipo in ("alarma", "temporizador") and aviso.momento - time.time() > 120:
            try:
                plataforma.programar_despertar(clave_despertar(aviso), aviso.cuando(zona), aviso.repetir)
            except Exception as e:  # noqa: BLE001
                logger.debug(f"No pude programar el despertar de la laptop: {e}")

    def tarjeta_agenda() -> dict:
        """Tus alarmas y pendientes, para mostrarlos como tarjeta en la ventana."""
        repite = {"diario": "todos los días", "laborables": "lunes a viernes", "fines": "fines de semana"}
        alarmas, pendientes_ = [], []
        for a in ag.activos():
            if a.tipo == "recordatorio":
                pendientes_.append({"texto": a.texto, "cuando": decir_hora(a.cuando(zona), ahora()) if a.momento else ""})
            elif a.momento:
                m = a.cuando(zona)
                alarmas.append({"tipo": a.tipo, "hora": f"{m.hour}:{m.minute:02d}", "cuando": decir_hora(m, ahora()),
                                "fin": m.isoformat(), "texto": a.texto, "repite": repite.get(a.repetir, "")})
        return {"tipo": "agenda", "alarmas": alarmas[:6], "pendientes": pendientes_[:8]}

    # ------------------------------------------------------------ recordatorios
    async def recordar_algo(que: str, cuando: str = "") -> Resultado:
        """Guarda un pendiente; si dices una hora, te avisa a esa hora."""
        texto_completo = f"{que} {cuando}".strip()
        c = parsear_cuando(cuando or que, ahora())
        tarea = (que if cuando else c.texto) or que
        tarea = tarea.strip().rstrip(".") or que
        for prefijo in ("que ", "de ", "a "):
            if tarea.lower().startswith(prefijo):
                tarea = tarea[len(prefijo):]
        aviso = ag.agregar("recordatorio", tarea, c.momento, c.repetir)
        if c.momento:
            cuando_txt = decir_hora(c.momento, ahora())
            repite = {"diario": " todos los días", "laborables": " de lunes a viernes", "fines": " los fines de semana"}
            return Resultado(f"Listo, te recuerdo {tarea} {cuando_txt}{repite.get(c.repetir, '')}.",
                             datos={"id": aviso.id, "texto_original": texto_completo, "tarjeta": tarjeta_agenda()})
        return Resultado(f"Anotado en tus pendientes: {tarea}.", datos={"id": aviso.id, "tarjeta": tarjeta_agenda()})

    async def pendientes() -> Resultado:
        lista = ag.pendientes()
        if not lista:
            return Resultado("No tienes pendientes anotados.", datos={"pendientes": []})
        datos = [{"texto": a.texto, "cuando": decir_hora(a.cuando(zona), ahora()) if a.momento else ""} for a in lista]
        partes = [d["texto"] + (f" ({d['cuando']})" if d["cuando"] else "") for d in datos[:6]]
        n = len(lista)
        return Resultado(f"Tienes {n} pendiente{'s' if n > 1 else ''}: " + "; ".join(partes) +
                         (" y más." if n > 6 else "."), datos={"pendientes": datos, "tarjeta": tarjeta_agenda()})

    async def terminar_pendiente(que: str) -> Resultado:
        aviso = ag.buscar(que, "recordatorio")
        if aviso is None:
            return Resultado(f"No encontré un pendiente parecido a {que}.", ok=False)
        ag.completar(aviso.id)
        return Resultado(f"Listo, taché {aviso.texto}.", datos={"tarjeta": tarjeta_agenda()})

    async def borrar_recordatorio(que: str) -> Resultado:
        aviso = ag.buscar(que)
        if aviso is None:
            return Resultado(f"No encontré nada parecido a {que}.", ok=False)
        ag.borrar(aviso.id)
        from ..avisador import clave_despertar

        await asyncio.to_thread(plataforma.quitar_despertar, clave_despertar(aviso))
        return Resultado(f"Quité {aviso.texto or 'eso'}.")

    # ------------------------------------------------------------ alarmas
    async def poner_alarma(cuando: str, para_que: str = "") -> Resultado:
        c = parsear_cuando(cuando, ahora(), preferir_manana=True)
        if c.momento is None:
            return Resultado("¿A qué hora pongo la alarma?", ok=False)
        aviso = ag.agregar("alarma", para_que or "", c.momento, c.repetir)
        despertar_pc(aviso)
        repite = {"diario": " todos los días", "laborables": " de lunes a viernes", "fines": " los fines de semana"}
        aviso_suspension = ""
        if c.momento.timestamp() - time.time() > 3600:
            aviso_suspension = " Deja la laptop prendida o suspendida, enchufada; apagada no puede sonar."
        return Resultado(f"Alarma para {decir_hora(c.momento, ahora())}{repite.get(c.repetir, '')}.{aviso_suspension}",
                         datos={"id": aviso.id, "tarjeta": tarjeta_agenda()})

    async def temporizador(minutos: float = 0, segundos: int = 0, para_que: str = "") -> Resultado:
        total = float(minutos or 0) * 60 + int(segundos or 0)
        if total <= 0:
            return Resultado("¿De cuánto tiempo pongo el temporizador?", ok=False)
        fin = datetime.fromtimestamp(time.time() + total, ZoneInfo(zona))
        aviso = ag.agregar("temporizador", para_que or "", fin)
        despertar_pc(aviso)
        if total < 60:
            duracion = f"{int(total)} segundos"
        elif total % 60:
            duracion = f"{int(total // 60)} minutos y {int(total % 60)} segundos"
        else:
            duracion = f"{int(total // 60)} minuto{'s' if total >= 120 else ''}"
        return Resultado(f"Temporizador de {duracion}" + (f" para {para_que}" if para_que else "") + ".",
                         datos={"id": aviso.id, "tarjeta": {"tipo": "temporizador", "fin": fin.isoformat(),
                                                            "total": total, "texto": para_que or ""}})

    async def alarmas() -> Resultado:
        lista = [a for a in ag.activos() if a.tipo in ("alarma", "temporizador")]
        if not lista:
            return Resultado("No tienes alarmas ni temporizadores.", datos={"alarmas": []})
        partes = []
        for a in lista[:6]:
            momento = a.cuando(zona)
            if a.tipo == "temporizador":
                falta = int(max(0, a.momento - time.time()))
                partes.append(f"un temporizador que acaba en {falta // 60} minutos" + (f" ({a.texto})" if a.texto else ""))
            else:
                repite = {"diario": " todos los días", "laborables": " de lunes a viernes", "fines": " los fines de semana"}
                partes.append(f"alarma {decir_hora(momento, ahora())}{repite.get(a.repetir, '')}" +
                              (f" ({a.texto})" if a.texto else ""))
        return Resultado("Tienes " + "; ".join(partes) + ".", datos={"alarmas": partes, "tarjeta": tarjeta_agenda()})

    async def quitar_alarma(cual: str = "") -> Resultado:
        lista = [a for a in ag.activos() if a.tipo in ("alarma", "temporizador")]
        if not lista:
            return Resultado("No tienes alarmas puestas.", ok=False)
        from ..avisador import clave_despertar

        n = normalizar(cual)
        if n in ("", "todas", "todas las alarmas", "las alarmas"):
            elegidas = lista if n else lista[:1] if len(lista) == 1 else []
            if not elegidas:
                return Resultado("Tienes varias. ¿Cuál quito?", ok=False, datos={"alarmas": [a.texto for a in lista]})
        else:
            frase = cual if re.search(r"\ba las\b", n) else ("a " + cual if n.startswith("las ") else "a las " + cual)
            c = parsear_cuando(frase, ahora(), preferir_manana=True)
            elegidas = [a for a in lista if c.momento and a.momento and abs(a.cuando(zona).hour * 60 + a.cuando(zona).minute
                                                                            - c.momento.hour * 60 - c.momento.minute) < 1]
            if not elegidas:
                encontrada = ag.buscar(cual)
                elegidas = [encontrada] if encontrada and encontrada.tipo in ("alarma", "temporizador") else []
            if not elegidas and "temporizador" in n:
                elegidas = [a for a in lista if a.tipo == "temporizador"][:1]
        if not elegidas:
            return Resultado(f"No encontré la alarma {cual}.", ok=False)
        for a in elegidas:
            ag.borrar(a.id)
            await asyncio.to_thread(plataforma.quitar_despertar, clave_despertar(a))
        return Resultado("Listo, la quité." if len(elegidas) == 1 else f"Quité {len(elegidas)} alarmas.")

    async def apagar_alarma() -> Resultado:
        av = registro.avisador
        if av is None or av.sonando is None:
            return Resultado("No hay ninguna alarma sonando.", ok=False)
        return Resultado(await av.apagar())

    async def posponer_alarma(minutos: int = 10) -> Resultado:
        av = registro.avisador
        if av is None or av.sonando is None:
            return Resultado("No hay ninguna alarma sonando.", ok=False)
        return Resultado(await av.posponer(minutos))

    # ------------------------------------------------------------ minero
    async def _foto_minero():
        datos = await mi.bajar(config.minero_repo, config.minero_archivo)
        return mi.foto(datos)

    async def minero(que: str = "novedades") -> Resultado:
        try:
            actual = await _foto_minero()
        except PermissionError:
            return Resultado("No pude leer tu minero: Jarvis no tiene permiso en GitHub. Inicia sesión en GitHub desde "
                             "el instalador o pega una llave de solo lectura en Ajustes.", ok=False)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"Minero: {e}")
            return Resultado("No pude leer tu minero ahora. ¿Hay internet?", ok=False)
        cuenta: dict[str, int] = {}
        for e in actual["estrategias"].values():
            cuenta[mi.ESTADOS.get(e.get("estado"), e.get("estado") or "?")] = cuenta.get(
                mi.ESTADOS.get(e.get("estado"), e.get("estado") or "?"), 0) + 1
        alertas = [{"titulo": e["titulo"], "acumulado": e.get("acumulado"), "estado": e.get("diagnostico")}
                   for e in actual["estrategias"].values() if e.get("diagnostico") in ("alerta", "rota")]
        tarjeta = {"tipo": "minero", "estados": cuenta, "biblioteca": actual["biblioteca"], "alertas": alertas[:4],
                   "cartera": actual["cartera"], "nuevas": []}
        if normalizar(que).startswith(("estado", "como va", "resumen")):
            return Resultado(mi.estado(actual), datos={"cartera": actual["cartera"], "tarjeta": tarjeta})
        previa = mi.leer_visto()
        n = mi.novedades(previa, actual, zona)
        texto = mi.contar(n, actual, zona)
        mi.guardar_visto(actual)
        tarjeta["nuevas"] = [{"titulo": mi._titulo(e.get("estrategia", ""), actual), "detalle": e.get("detalle", "")}
                             for e in n["altas"][:5]]
        if n.get("hora_corrida"):
            tarjeta["corrida"] = n["hora_corrida"].strftime("%H:%M")
        return Resultado(texto, datos={"estrategias_nuevas": [e.get("estrategia") for e in n["altas"]],
                                       "tarjeta": tarjeta})

    # ------------------------------------------------------------ rutinas
    async def resumen_del_dia() -> Resultado:
        """Clima, pendientes de hoy, alarmas y lo nuevo del minero."""
        partes = []
        h = ahora()
        partes.append(f"Son las {h.hour}:{h.minute:02d}.")
        if "clima" in registro:
            clima = await registro.ejecutar("clima")
            if clima.ok:
                partes.append(clima.texto)
        lista = ag.pendientes()
        hoy = [a for a in lista if a.momento and a.cuando(zona).date() == h.date()]
        sin_hora = [a for a in lista if not a.momento]
        if hoy:
            partes.append("Hoy tienes: " + "; ".join(f"{a.texto} a las {a.cuando(zona).hour}:{a.cuando(zona).minute:02d}"
                                                   for a in hoy[:4]) + ".")
        if sin_hora:
            partes.append(f"En pendientes: " + "; ".join(a.texto for a in sin_hora[:4]) +
                          (f" y {len(sin_hora) - 4} más." if len(sin_hora) > 4 else "."))
        if not hoy and not sin_hora:
            partes.append("No tienes pendientes anotados.")
        if config.minero_repo:
            r = await registro.ejecutar("minero", que="novedades")
            if r.ok:
                partes.append(r.texto)
        return Resultado(" ".join(partes), datos={"tarjeta": tarjeta_agenda()})

    registro.resumen_del_dia = resumen_del_dia

    async def buenas_noches() -> Resultado:
        """Apaga luces, tele, Fire TV y la pantalla. La laptop solo con tu sí."""
        hechos, faltas = [], []
        if config.casa and "luces" in registro:
            r = await registro.ejecutar("luces", accion="apagar")
            (hechos if r.ok else faltas).append("las luces")
        if config.casa:
            from ..casa.hogar import abrir as abrir_casa

            casa = abrir_casa()
            if casa.tele is not None and casa.tele.emparejada:
                _, ok = await casa.tele_accion("apagar")
                (hechos if ok else faltas).append("la tele")
            if casa.firetv is not None and casa.firetv.emparejada:
                _, ok = await casa.firetv_accion("apagar")
                (hechos if ok else faltas).append("el Fire TV")
        proxima = next((a for a in ag.activos("alarma") if a.momento), None)
        texto = f"Buenas noches, {config.usuario.tratamiento}." if config.usuario.tratamiento else "Buenas noches."
        if hechos:
            texto += " Apagué " + (", ".join(hechos[:-1]) + " y " + hechos[-1] if len(hechos) > 1 else hechos[0]) + "."
        if faltas:
            texto += " No respondieron: " + ", ".join(faltas) + "."
        if proxima:
            texto += f" Tu alarma suena {decir_hora(proxima.cuando(zona), ahora())}."

        async def apagar_laptop() -> Resultado:
            ok = await asyncio.to_thread(plataforma.apagar, False, 60)
            return Resultado("La laptop se apaga en un minuto. Di cancela el apagado si te arrepientes." if ok
                             else "No pude apagar la laptop.", ok=ok)

        async def pantalla() -> None:
            await asyncio.sleep(6)  # que termine de hablar
            await asyncio.to_thread(plataforma.apagar_pantalla)

        asyncio.get_running_loop().create_task(pantalla())
        return Resultado(texto + " ¿Apago también la laptop?", confirmar=apagar_laptop,
                         datos={"apagado": hechos, "sin_respuesta": faltas})

    s = {"type": "string"}
    for h in [
        Habilidad("recordar_algo", "Anota un pendiente o un recordatorio. 'cuando' es la hora en palabras ('en 20 "
                  "minutos', 'mañana a las 9', 'todos los días a las 8'); vacío = pendiente sin hora. Úsala para "
                  "'recuérdame…'; para datos sobre el usuario usa recordar.", recordar_algo, {"que": s, "cuando": s}, ["que"]),
        Habilidad("pendientes", "Dice los pendientes y recordatorios del usuario.", pendientes),
        Habilidad("terminar_pendiente", "Tacha un pendiente que el usuario ya hizo.", terminar_pendiente, {"que": s}, ["que"]),
        Habilidad("borrar_recordatorio", "Quita un recordatorio o pendiente.", borrar_recordatorio, {"que": s}, ["que"]),
        Habilidad("poner_alarma", "Pone una alarma ('a las 7', 'mañana a las 6:30', 'de lunes a viernes a las 7').",
                  poner_alarma, {"cuando": s, "para_que": s}, ["cuando"]),
        Habilidad("temporizador", "Pone un temporizador de minutos y/o segundos.", temporizador,
                  {"minutos": {"type": "number"}, "segundos": {"type": "integer"}, "para_que": s}),
        Habilidad("alarmas", "Dice las alarmas y temporizadores puestos.", alarmas),
        Habilidad("quitar_alarma", "Quita una alarma o temporizador (por su hora o nombre, o 'todas').", quitar_alarma,
                  {"cual": s}),
        Habilidad("apagar_alarma", "Apaga la alarma que está sonando.", apagar_alarma),
        Habilidad("posponer_alarma", "Pospone la alarma que está sonando (minutos, 10 por defecto).", posponer_alarma,
                  {"minutos": {"type": "integer"}}),
        Habilidad("minero", "Lo nuevo del minero de estrategias del usuario (que='novedades', por defecto) o cómo va "
                  "(que='estado'). Solo lee.", minero, {"que": {"type": "string", "enum": ["novedades", "estado"]}}),
        Habilidad("resumen_del_dia", "El resumen del día: hora, clima, pendientes y lo nuevo del minero.", resumen_del_dia),
        Habilidad("buenas_noches", "Rutina de buenas noches: apaga luces, tele, Fire TV y pantalla, y "
                  "pregunta si apagar la laptop.", buenas_noches),
    ]:
        registro.agregar(h)
