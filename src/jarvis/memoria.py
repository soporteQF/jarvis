"""La memoria de Jarvis: lo que le cuentas y lo que conversaron, guardado solo en tu laptop.

Dos cosas, en un archivo SQLite (``datos/memoria.db``):
  - recuerdos: datos que vale la pena saber siempre ("mi hija se llama Ana",
    "prefiero respuestas cortas", "estoy armando mi tienda online"). Van al cerebro en cada respuesta.
  - historial: lo que dijiste y lo que respondió, para poder preguntar "¿qué te pedí ayer?".
    Se borra solo a los 60 días.

Nunca guarda contraseñas, llaves ni números de tarjeta.
"""

from __future__ import annotations

import os
import re
import sqlite3
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from rapidfuzz import fuzz, process

from .config import RAIZ
from .texto import normalizar

TIPOS = {
    "dato": "Sobre ti",
    "gusto": "Gustos y preferencias",
    "proyecto": "Proyectos y trabajo",
    "persona": "Personas",
    "pendiente": "Pendientes",
}
DIAS_HISTORIAL = 60
_SECRETO = re.compile(
    r"contrase|password|passwd|\bclave\b|token|\bpin\b|api[_ ]?key|\bsk-|gsk_|cvv|\b\d[\d -]{11,}\d\b",
    re.IGNORECASE,
)


_VACIAS = set(
    "a al algo con de del el ella ellos en es eso esa ese esta este la las le les lo los me mi mis "
    "o para por que se si sobre su sus te tu un una uno y ya cosa tema dato recuerdo olvida olvidate "
    "borra memoria dije te dije acuerdas".split()
)


def _clave(texto: str) -> str:
    """Las palabras con contenido, para comparar temas ("lo del café" -> "cafe")."""
    return " ".join(p for p in normalizar(texto).split() if p not in _VACIAS)


class NoSeGuarda(ValueError):
    """Ese texto no se puede recordar (vacío o con algo secreto)."""


@dataclass
class Recuerdo:
    id: int
    texto: str
    tipo: str
    creado: float
    actualizado: float

    def para_ventana(self) -> dict:
        return asdict(self)


def ruta_por_defecto() -> Path:
    return Path(os.environ.get("JARVIS_MEMORIA") or RAIZ / "datos" / "memoria.db")


class Memoria:
    def __init__(self, ruta: Path | str | None = None):
        self.ruta = Path(ruta) if ruta else ruta_por_defecto()
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(self.ruta, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self._oyentes: list = []
        self.version = 0
        with self._lock, self._db:
            self._db.executescript(
                """
                CREATE TABLE IF NOT EXISTS recuerdos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    texto TEXT NOT NULL,
                    tipo TEXT NOT NULL DEFAULT 'dato',
                    creado REAL NOT NULL,
                    actualizado REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS historial (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    t REAL NOT NULL,
                    rol TEXT NOT NULL,
                    texto TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS historial_t ON historial(t);
                """
            )
            self._db.execute("DELETE FROM historial WHERE t < ?", (time.time() - DIAS_HISTORIAL * 86400,))

    # ------------------------------------------------------------ avisos
    def al_cambiar(self, funcion) -> None:
        self._oyentes.append(funcion)

    def _cambio(self, accion: str, recuerdo: Recuerdo | None = None) -> None:
        self.version += 1
        for f in list(self._oyentes):
            try:
                f(accion, recuerdo)
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------ recuerdos
    def listar(self) -> list[Recuerdo]:
        with self._lock:
            filas = self._db.execute("SELECT * FROM recuerdos ORDER BY actualizado DESC").fetchall()
        return [Recuerdo(**dict(f)) for f in filas]

    def obtener(self, ident: int) -> Recuerdo | None:
        with self._lock:
            f = self._db.execute("SELECT * FROM recuerdos WHERE id = ?", (ident,)).fetchone()
        return Recuerdo(**dict(f)) if f else None

    @staticmethod
    def _validar(texto: str, tipo: str) -> tuple[str, str]:
        texto = " ".join((texto or "").split()).strip()
        if len(texto) < 3:
            raise NoSeGuarda("No hay nada que recordar.")
        if len(texto) > 400:
            texto = texto[:400].rstrip() + "…"
        if _SECRETO.search(texto):
            raise NoSeGuarda("Por seguridad no guardo contraseñas, llaves ni números de tarjeta.")
        return texto, tipo if tipo in TIPOS else "dato"

    def recordar(self, texto: str, tipo: str = "dato") -> Recuerdo:
        """Guarda un recuerdo. Si ya había uno casi igual, lo actualiza en vez de repetirlo."""
        texto, tipo = self._validar(texto, tipo)
        ahora = time.time()
        parecido = self._mas_parecido(texto, corte=92, scorer=fuzz.ratio)  # casi la misma frase
        with self._lock, self._db:
            if parecido is not None:
                self._db.execute("UPDATE recuerdos SET texto = ?, tipo = ?, actualizado = ? WHERE id = ?",
                                 (texto, tipo, ahora, parecido.id))
                ident = parecido.id
            else:
                ident = self._db.execute(
                    "INSERT INTO recuerdos (texto, tipo, creado, actualizado) VALUES (?, ?, ?, ?)",
                    (texto, tipo, ahora, ahora),
                ).lastrowid
        recuerdo = self.obtener(ident)
        self._cambio("recordar", recuerdo)
        return recuerdo

    def editar(self, ident: int, texto: str, tipo: str | None = None) -> Recuerdo:
        actual = self.obtener(ident)
        if actual is None:
            raise KeyError(ident)
        texto, tipo = self._validar(texto, tipo or actual.tipo)
        with self._lock, self._db:
            self._db.execute("UPDATE recuerdos SET texto = ?, tipo = ?, actualizado = ? WHERE id = ?",
                             (texto, tipo, time.time(), ident))
        recuerdo = self.obtener(ident)
        self._cambio("editar", recuerdo)
        return recuerdo

    def borrar(self, ident: int) -> Recuerdo | None:
        recuerdo = self.obtener(ident)
        if recuerdo is None:
            return None
        with self._lock, self._db:
            self._db.execute("DELETE FROM recuerdos WHERE id = ?", (ident,))
        self._cambio("olvidar", recuerdo)
        return recuerdo

    def borrar_todo(self) -> int:
        with self._lock, self._db:
            n = self._db.execute("DELETE FROM recuerdos").rowcount
        self._cambio("olvidar_todo")
        return n

    def _mas_parecido(self, consulta: str, corte: int, scorer=None) -> Recuerdo | None:
        recuerdos = self.listar()
        if not recuerdos:
            return None
        if scorer is None:  # por tema
            consulta, textos, scorer = _clave(consulta), [_clave(r.texto) for r in recuerdos], fuzz.token_set_ratio
            if not consulta:
                return None
        else:
            consulta, textos = normalizar(consulta), [normalizar(r.texto) for r in recuerdos]
        mejor = process.extractOne(consulta, textos, scorer=scorer, score_cutoff=corte)
        return recuerdos[mejor[2]] if mejor else None

    def buscar(self, consulta: str, limite: int = 5, corte: int = 60) -> list[Recuerdo]:
        recuerdos = self.listar()
        clave = _clave(consulta)
        if not recuerdos or not clave:
            return []
        textos = [_clave(r.texto) for r in recuerdos]
        hallados = process.extract(clave, textos, scorer=fuzz.token_set_ratio, limit=limite, score_cutoff=corte)
        return [recuerdos[i] for _, _, i in hallados]

    def olvidar(self, consulta: str) -> Recuerdo | None:
        """Borra el recuerdo que mejor coincide con lo que dijiste."""
        recuerdo = self._mas_parecido(consulta, corte=70)
        return self.borrar(recuerdo.id) if recuerdo else None

    def ultimo(self, minutos: float = 15) -> Recuerdo | None:
        """El último recuerdo guardado o cambiado hace poco (para "olvida eso")."""
        with self._lock:
            f = self._db.execute(
                "SELECT * FROM recuerdos WHERE actualizado > ? ORDER BY actualizado DESC LIMIT 1",
                (time.time() - minutos * 60,),
            ).fetchone()
        return Recuerdo(**dict(f)) if f else None

    def para_ia(self, maximo_caracteres: int = 3000) -> str:
        """Los recuerdos como texto para el cerebro, agrupados y sin pasarse de largo."""
        grupos: dict[str, list[str]] = {}
        usados = 0
        for r in self.listar():  # los más recientes primero
            linea = f"- {r.texto}"
            if usados + len(linea) > maximo_caracteres:
                break
            usados += len(linea) + 1
            grupos.setdefault(r.tipo, []).append(linea)
        partes = []
        for tipo, titulo in TIPOS.items():
            if grupos.get(tipo):
                partes.append(f"{titulo}:\n" + "\n".join(grupos[tipo]))
        return "\n".join(partes)

    # ------------------------------------------------------------ historial
    def anotar(self, rol: str, texto: str) -> None:
        texto = " ".join((texto or "").split())
        if not texto:
            return
        with self._lock, self._db:
            self._db.execute("INSERT INTO historial (t, rol, texto) VALUES (?, ?, ?)", (time.time(), rol, texto[:2000]))

    def historial(self, dias: float = 3, limite: int = 300) -> list[dict]:
        with self._lock:
            filas = self._db.execute(
                "SELECT t, rol, texto FROM historial WHERE t > ? ORDER BY t DESC LIMIT ?",
                (time.time() - dias * 86400, limite),
            ).fetchall()
        return [dict(f) for f in reversed(filas)]

    def buscar_historial(self, consulta: str, dias: float = 14, limite: int = 6) -> list[dict]:
        filas = [f for f in self.historial(dias, 2000) if f["rol"] == "tu"]
        if not consulta.strip():
            return filas[-limite:]
        clave = _clave(consulta)
        if not clave:
            return filas[-limite:]
        textos = [_clave(f["texto"]) for f in filas]
        hallados = process.extract(clave, textos, scorer=fuzz.token_set_ratio, limit=limite, score_cutoff=60)
        return sorted((filas[i] for _, _, i in hallados), key=lambda f: f["t"])

    def borrar_historial(self) -> int:
        with self._lock, self._db:
            return self._db.execute("DELETE FROM historial").rowcount

    def cerrar(self) -> None:
        with self._lock:
            self._db.close()


_abiertas: dict[Path, Memoria] = {}
_lock_abiertas = threading.Lock()


def abrir(ruta: Path | str | None = None) -> Memoria:
    """La misma memoria para el motor y la ventana (una por archivo)."""
    clave = Path(ruta).resolve() if ruta else ruta_por_defecto().resolve()
    with _lock_abiertas:
        if clave not in _abiertas:
            _abiertas[clave] = Memoria(clave)
        return _abiertas[clave]
