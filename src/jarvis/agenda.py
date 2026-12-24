"""Recordatorios, pendientes, alarmas y temporizadores (en ``datos/agenda.db``, solo en tu laptop).

Entiende cómo lo dices: "a las 7", "a las seis y media de la tarde", "en 20 minutos",
"mañana a las 9", "el lunes a las 8", "todos los días", "de lunes a viernes".
"""

from __future__ import annotations

import os
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .config import RAIZ
from .texto import normalizar, numero

DIAS = {"lunes": 0, "martes": 1, "miercoles": 2, "jueves": 3, "viernes": 4, "sabado": 5, "domingo": 6}
NOMBRES_DIA = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
PALABRAS_HORA = {"una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8,
                 "nueve": 9, "diez": 10, "once": 11, "doce": 12, "mediodia": 12, "medianoche": 0}


def ruta_por_defecto() -> Path:
    return Path(os.environ.get("JARVIS_AGENDA") or RAIZ / "datos" / "agenda.db")


# ------------------------------------------------------------------ fechas
@dataclass
class Cuando:
    momento: datetime | None  # None = sin hora
    repetir: str = ""  # "", "diario", "laborables", "fines", o días "0,2,4"
    texto: str = ""  # lo que quedó del pedido sin la parte de la hora


def _hora(texto: str) -> tuple[int, int] | None:
    """'a las 7', 'a las 6:30', 'a las seis y media de la tarde', 'a las 7 y 20 pm'."""
    t = texto
    m = re.search(r"\b(\d{1,2})(?::|\.|h)(\d{2})\b", t)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        resto = t[m.end():]
    else:
        m = re.search(r"\b(\d{1,2})\b", t)
        if m:
            h = int(m.group(1))
        else:
            palabra = next((p for p in sorted(PALABRAS_HORA, key=len, reverse=True) if re.search(rf"\b{p}\b", t)), None)
            if palabra is None:
                return None
            m = re.search(rf"\b{palabra}\b", t)
            h = PALABRAS_HORA[palabra]
        mi = 0
        resto = t[m.end():]
        if re.match(r"\s+y media\b", resto):
            mi = 30
        elif re.match(r"\s+y cuarto\b", resto):
            mi = 15
        elif re.match(r"\s+menos cuarto\b", resto):
            h, mi = h - 1, 45
        else:
            m2 = re.match(r"\s+y (\d{1,2}|[a-z]+(?: y [a-z]+)?)\b", resto)
            if m2:
                n = numero(m2.group(1))
                if n is not None and 0 < n < 60:
                    mi = n
    if h > 23 or mi > 59 or h < 0:
        return None
    if re.search(r"\b(pm|p m|de la tarde|de la noche|en la tarde|en la noche|por la tarde|por la noche)\b", t) and h < 12:
        h += 12
    elif re.search(r"\b(am|a m|de la manana|en la manana|por la manana|de la madrugada)\b", t) and h == 12:
        h = 0
    return h, mi


_NUM_HORA = r"\d{1,2}(?:[:.h]\d{2})?|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce"
_MINUTOS = (r"y media|y cuarto|menos cuarto|y (?:\d{1,2}|cinco|diez|quince|veinte|veinticinco|treinta|treinta y cinco|"
            r"cuarenta|cuarenta y cinco|cincuenta|cincuenta y cinco)")
_PERIODO = (r"de la manana|de la tarde|de la noche|de la madrugada|en la manana|en la tarde|en la noche|por la manana|"
            r"por la tarde|por la noche|am|pm|a m|p m")
HORA_RE = re.compile(rf"\b(?:a las|a la|para las|como a las|tipo las|tipo)\s+(?:{_NUM_HORA})(?:\s+(?:{_MINUTOS}))?"
                     rf"(?:\s+(?:{_PERIODO}))?\b|\b(?:al mediodia|a mediodia|a medianoche)\b")


def parsear_cuando(texto: str, ahora: datetime, preferir_manana: bool = False) -> Cuando:
    """Saca la hora de un pedido. ``ahora`` debe tener zona horaria. ``preferir_manana``: para
    alarmas, "a las 7" sin decir de la tarde es de la mañana."""
    t = normalizar(texto)
    repetir = ""
    if re.search(r"\b(todos los dias|cada dia|diario|diariamente|todas las mananas|todas las noches)\b", t):
        repetir = "diario"
    elif re.search(r"\b(de lunes a viernes|dias de semana|entre semana|dias laborables|laborables)\b", t):
        repetir = "laborables"
    elif re.search(r"\b(fines de semana|los fines de semana|sabados y domingos)\b", t):
        repetir = "fines"
    resto = re.sub(r"\b(todos los dias|cada dia|diariamente|diario|todas las mananas|todas las noches|de lunes a viernes|"
                   r"dias de semana|entre semana|dias laborables|laborables|fines de semana|los fines de semana|"
                   r"sabados y domingos)\b", " ", t)

    # "en 20 minutos", "dentro de una hora y media"
    m = re.search(r"\b(en|dentro de)\s+(?P<n>[\w ]+?)\s+(?P<u>segundos?|minutos?|horas?)(?P<media> y media)?\b", resto)
    if m:
        n = numero(m.group("n"))
        if n is None and normalizar(m.group("n")) in ("un", "una"):
            n = 1
        if n is None and normalizar(m.group("n")) in ("media",):
            n = 0.5
        if n is not None:
            unidad = m.group("u")
            segundos = n * (1 if unidad.startswith("seg") else 60 if unidad.startswith("min") else 3600)
            if m.group("media"):
                segundos += 1800 if unidad.startswith("hora") else 30
            sobrante = (resto[:m.start()] + " " + resto[m.end():]).strip()
            return Cuando(ahora + timedelta(seconds=segundos), repetir, sobrante)
    m = re.search(r"\ben (media hora|un rato|un ratito)\b", resto)
    if m:
        minutos = 30 if "media" in m.group(1) else 15
        return Cuando(ahora + timedelta(minutes=minutos), repetir, (resto[:m.start()] + resto[m.end():]).strip())

    dia = ahora.date()
    dia_fijado = False
    pm = False
    m = re.search(r"(?<!de la )(?<!en la )(?<!por la )\b(pasado manana|manana|hoy|esta noche|esta tarde)\b", resto)
    if m:
        palabra = m.group(1)
        dia = dia + timedelta(days=2 if palabra == "pasado manana" else 1 if palabra == "manana" else 0)
        dia_fijado = True
        resto = resto[:m.start()] + " " + resto[m.end():]
        pm = palabra in ("esta noche", "esta tarde")
    m = re.search(r"\b(el |este |el proximo )?(lunes|martes|miercoles|jueves|viernes|sabado|domingo)\b", resto)
    if m:
        objetivo = DIAS[m.group(2)]
        diferencia = (objetivo - ahora.weekday()) % 7 or 7
        dia = ahora.date() + timedelta(days=diferencia)
        dia_fijado = True
        resto = resto[:m.start()] + " " + resto[m.end():]

    m = HORA_RE.search(resto)
    hora = None
    if m:
        trozo = m.group(0)
        hora = _hora(trozo.replace("al mediodia", "12").replace("a mediodia", "12").replace("a medianoche", "0"))
        resto = (resto[:m.start()] + " " + resto[m.end():]).strip()
    if hora is None:
        if dia_fijado:  # "mañana" sin hora: a las 9 de la mañana
            hora = (9, 0)
        else:
            return Cuando(None, repetir, " ".join(resto.split()))
    resto = re.sub(rf"\b({_PERIODO})\b", " ", resto)
    h, mi = hora
    if pm and h < 12:
        h += 12
    zona = ahora.tzinfo
    momento = datetime(dia.year, dia.month, dia.day, h, mi, tzinfo=zona)
    texto_hora = m.group(0) if m else ""
    ambigua = not re.search(r"(pm|am|tarde|noche|manana|madrugada|mediodia|medianoche)", texto_hora) and h < 12
    if ambigua and preferir_manana and 4 <= h <= 10:
        if momento <= ahora:
            momento += timedelta(days=1)
        return Cuando(momento, repetir, " ".join(resto.split()))
    if momento <= ahora:
        if ambigua and not dia_fijado and (momento + timedelta(hours=12)) > ahora:
            momento += timedelta(hours=12)  # "a las 3" dicho a las 2 de la tarde = 3 de la tarde
        elif not dia_fijado:
            momento += timedelta(days=1)
    return Cuando(momento, repetir, " ".join(resto.split()))


def decir_hora(momento: datetime, ahora: datetime) -> str:
    hora = f"{momento.hour}:{momento.minute:02d}"
    dias = (momento.date() - ahora.date()).days
    if dias == 0:
        return f"hoy a las {hora}"
    if dias == 1:
        return f"mañana a las {hora}"
    if 1 < dias < 7:
        return f"el {NOMBRES_DIA[momento.weekday()]} a las {hora}"
    return f"el {momento.day}/{momento.month} a las {hora}"


def siguiente(momento: datetime, repetir: str) -> datetime:
    """La próxima vez de una alarma que se repite."""
    dias = {"diario": set(range(7)), "laborables": {0, 1, 2, 3, 4}, "fines": {5, 6}}.get(repetir)
    if dias is None and repetir:
        dias = {int(x) for x in repetir.split(",") if x.strip().isdigit()}
    nuevo = momento + timedelta(days=1)
    for _ in range(8):
        if not dias or nuevo.weekday() in dias:
            return nuevo
        nuevo += timedelta(days=1)
    return nuevo


# ------------------------------------------------------------------ guardado
@dataclass
class Aviso:
    id: int
    tipo: str  # recordatorio | alarma | temporizador
    texto: str
    momento: float | None  # timestamp, None = pendiente sin hora
    repetir: str = ""
    hecho: bool = False
    creado: float = 0.0
    pospuesto: int = 0

    def cuando(self, zona: str) -> datetime | None:
        return datetime.fromtimestamp(self.momento, ZoneInfo(zona)) if self.momento else None


class Agenda:
    def __init__(self, ruta: Path | None = None):
        self.ruta = ruta or ruta_por_defecto()
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.ruta, check_same_thread=False)
        self._db.execute("""CREATE TABLE IF NOT EXISTS avisos (
            id INTEGER PRIMARY KEY, tipo TEXT, texto TEXT, momento REAL, repetir TEXT DEFAULT '',
            hecho INTEGER DEFAULT 0, creado REAL, pospuesto INTEGER DEFAULT 0)""")
        self._db.commit()
        self.al_cambiar: list = []

    def _avisar(self) -> None:
        for f in list(self.al_cambiar):
            try:
                f()
            except Exception:  # noqa: BLE001
                pass

    def _fila(self, f) -> Aviso:
        return Aviso(f[0], f[1], f[2], f[3], f[4] or "", bool(f[5]), f[6] or 0.0, f[7] or 0)

    def agregar(self, tipo: str, texto: str, momento: datetime | None = None, repetir: str = "") -> Aviso:
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO avisos (tipo, texto, momento, repetir, creado) VALUES (?, ?, ?, ?, ?)",
                (tipo, texto.strip(), momento.timestamp() if momento else None, repetir, time.time()))
            self._db.commit()
            nuevo = self.obtener(cur.lastrowid)
        self._avisar()
        return nuevo

    def obtener(self, id_: int) -> Aviso | None:
        f = self._db.execute("SELECT * FROM avisos WHERE id=?", (id_,)).fetchone()
        return self._fila(f) if f else None

    def activos(self, tipo: str | None = None) -> list[Aviso]:
        consulta = "SELECT * FROM avisos WHERE hecho=0" + (" AND tipo=?" if tipo else "")
        filas = self._db.execute(consulta + " ORDER BY momento IS NULL, momento, id", (tipo,) if tipo else ()).fetchall()
        return [self._fila(f) for f in filas]

    def pendientes(self) -> list[Aviso]:
        """Recordatorios sin hacer (con y sin hora)."""
        return self.activos("recordatorio")

    def vencidos(self, ahora: float | None = None) -> list[Aviso]:
        ahora = ahora or time.time()
        filas = self._db.execute("SELECT * FROM avisos WHERE hecho=0 AND momento IS NOT NULL AND momento<=? "
                                 "ORDER BY momento", (ahora,)).fetchall()
        return [self._fila(f) for f in filas]

    def completar(self, id_: int) -> None:
        with self._lock:
            self._db.execute("UPDATE avisos SET hecho=1 WHERE id=?", (id_,))
            self._db.commit()
        self._avisar()

    def mover(self, id_: int, momento: datetime | float, pospuesto: bool = False) -> None:
        ts = momento.timestamp() if isinstance(momento, datetime) else momento
        with self._lock:
            self._db.execute("UPDATE avisos SET momento=?, pospuesto=pospuesto+? WHERE id=?",
                             (ts, 1 if pospuesto else 0, id_))
            self._db.commit()
        self._avisar()

    def avisado(self, aviso: Aviso, zona: str) -> None:
        """Tras sonar: se repite o se da por hecho. Un recordatorio con hora queda en pendientes
        hasta que digas que lo hiciste, pero ya no vuelve a sonar."""
        if aviso.repetir and aviso.momento:
            base = aviso.cuando(zona)
            proxima = siguiente(base, aviso.repetir)
            while proxima.timestamp() <= time.time():
                proxima = siguiente(proxima, aviso.repetir)
            self.mover(aviso.id, proxima)
            with self._lock:
                self._db.execute("UPDATE avisos SET pospuesto=0 WHERE id=?", (aviso.id,))
                self._db.commit()
        elif aviso.tipo == "recordatorio":
            with self._lock:
                self._db.execute("UPDATE avisos SET momento=NULL WHERE id=?", (aviso.id,))
                self._db.commit()
            self._avisar()
        else:
            self.completar(aviso.id)

    def borrar(self, id_: int) -> None:
        with self._lock:
            self._db.execute("DELETE FROM avisos WHERE id=?", (id_,))
            self._db.commit()
        self._avisar()

    def buscar(self, texto: str, tipo: str | None = None) -> Aviso | None:
        from rapidfuzz import fuzz, process

        candidatos = self.activos(tipo)
        if not candidatos:
            return None
        mejor = process.extractOne(normalizar(texto), [normalizar(a.texto) for a in candidatos], scorer=fuzz.WRatio,
                                   score_cutoff=70)
        return candidatos[mejor[2]] if mejor else None


_agendas: dict[Path, Agenda] = {}


def abrir(ruta: Path | None = None) -> Agenda:
    clave = (ruta or ruta_por_defecto()).resolve()
    if clave not in _agendas:
        _agendas[clave] = Agenda(clave)
    return _agendas[clave]
