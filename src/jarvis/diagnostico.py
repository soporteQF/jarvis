"""Diagnóstico de cada turno, para saber por qué uno falló sin adivinar.

Por cada vez que hablas se guarda en datos/diagnostico.jsonl (solo en tu PC, nunca se envía solo):
lo que oyó y con qué oído, si lo resolvió un atajo o la IA, qué herramientas usó y si salieron bien, los
errores, cuánto tardó cada etapa y cuánto cupo gratis le queda en la nube. "Copiar diagnóstico" en Ajustes
(o ``jarvis diagnostico``) lo junta en un texto para pegarlo donde quieras. Las llaves nunca se guardan.
"""

from __future__ import annotations

import json
import re
import time
from collections import deque
from datetime import datetime
from pathlib import Path

from pipecat.frames.frames import (
    BotStoppedSpeakingFrame,
    ErrorFrame,
    FunctionCallResultFrame,
    FunctionCallsStartedFrame,
    LLMTextFrame,
    TranscriptionFrame,
    TTSSpeakFrame,
)
from pipecat.observers.base_observer import BaseObserver, FramePushed

_LLAVES = re.compile(r"\b(gsk_|sk-|sk_|AIza|xai-)[A-Za-z0-9_\-]{8,}")
MAX_BYTES = 1_000_000


def sin_llaves(texto: str) -> str:
    return _LLAVES.sub("[llave oculta]", texto)


class Diagnostico:
    def __init__(self, archivo: Path | None, maximo: int = 60):
        self.archivo = archivo
        self.turnos: deque[dict] = deque(maxlen=maximo)
        self.cupo: dict[str, str] = {}
        self._actual: dict | None = None
        if archivo is not None and archivo.exists():
            try:
                for linea in archivo.read_text(encoding="utf-8").splitlines()[-maximo:]:
                    self.turnos.append(json.loads(linea))
            except Exception:  # noqa: BLE001
                pass

    # ---------------------------------------------------------------- lo que llega
    def _turno(self) -> dict:
        if self._actual is None:
            self._actual = {"hora": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "oido": [], "ruta": "",
                            "herramientas": [], "errores": [], "dijo": [], "tiempos": {}, "_t": time.monotonic()}
        return self._actual

    def oyo(self, texto: str, origen: str = "") -> None:
        self._turno()["oido"].append(f"{texto}" + (f" [{origen}]" if origen else ""))

    def atajo(self, habilidad: str, ok: bool) -> None:
        self._turno()["ruta"] = f"atajo:{habilidad}" + ("" if ok else " (falló)")

    def herramienta(self, nombre: str) -> None:
        t = self._turno()
        t["ruta"] = t["ruta"] or "ia"
        t["herramientas"].append(nombre)

    def resultado(self, nombre: str, resultado) -> None:
        ok = resultado.get("ok") if isinstance(resultado, dict) else None
        if ok is False:
            self._turno()["herramientas"].append(f"{nombre}: falló ({str(resultado.get('resultado', ''))[:80]})")

    def error(self, texto: str) -> None:
        self._turno()["errores"].append(texto[:240])

    def dijo(self, texto: str) -> None:
        if texto.strip():
            self._turno()["dijo"].append(texto.strip()[:200])

    def tiempos(self, etapas: dict[str, float]) -> None:
        self._turno()["tiempos"] = {k: round(v, 2) for k, v in etapas.items()}

    def nuevo_cupo(self, cabeceras: dict[str, str]) -> None:
        self.cupo = {k.removeprefix("x-ratelimit-"): v for k, v in cabeceras.items()}

    def cerrar(self) -> None:
        t, self._actual = self._actual, None
        if not t or not (t["oido"] or t["dijo"] or t["errores"]):
            return
        t.pop("_t", None)
        t["ruta"] = t["ruta"] or ("ia" if t["dijo"] else "nada")
        if self.cupo:
            t["cupo"] = dict(self.cupo)
        self.turnos.append(t)
        if self.archivo is None:
            return
        try:
            self.archivo.parent.mkdir(parents=True, exist_ok=True)
            if self.archivo.exists() and self.archivo.stat().st_size > MAX_BYTES:
                lineas = self.archivo.read_text(encoding="utf-8").splitlines()[-200:]
                self.archivo.write_text("\n".join(lineas) + "\n", encoding="utf-8")
            with self.archivo.open("a", encoding="utf-8") as f:
                f.write(sin_llaves(json.dumps(t, ensure_ascii=False)) + "\n")
        except Exception:  # noqa: BLE001
            pass

    # ---------------------------------------------------------------- para compartir
    def texto(self, cuantos: int = 20) -> str:
        lineas = [f"Diagnóstico de Jarvis ({datetime.now():%Y-%m-%d %H:%M}), últimos {min(cuantos, len(self.turnos))} turnos:"]
        for t in list(self.turnos)[-cuantos:]:
            tiempos = " ".join(f"{k} {v}s" for k, v in t.get("tiempos", {}).items())
            lineas.append(f"\n[{t.get('hora')}] oyó: {' / '.join(t.get('oido', [])) or '(nada)'}")
            lineas.append(f"  ruta: {t.get('ruta')}" + (f" · herramientas: {', '.join(t['herramientas'])}" if t.get("herramientas") else ""))
            if t.get("dijo"):
                lineas.append(f"  dijo: {' '.join(t['dijo'])[:240]}")
            if t.get("errores"):
                lineas.append(f"  errores: {' | '.join(t['errores'])}")
            if tiempos:
                lineas.append(f"  tiempos: {tiempos}")
            if t.get("cupo"):
                c = t["cupo"]
                lineas.append("  cupo restante: " + ", ".join(f"{k} {v}" for k, v in c.items() if k.startswith("remaining")))
        return sin_llaves("\n".join(lineas))


class ObservadorDiagnostico(BaseObserver):
    """Mira la tubería y le cuenta al diagnóstico lo que pasa en cada turno."""

    def __init__(self, diagnostico: Diagnostico, oido=None, **kwargs):
        super().__init__(**kwargs)
        self.d = diagnostico
        self._oido = oido
        self._partes: list[str] = []

    async def on_push_frame(self, data: FramePushed):
        if not data.first_push:
            return
        f = data.frame
        if isinstance(f, TranscriptionFrame):
            self.d.oyo(f.text, getattr(self._oido, "ultimo_origen", ""))
        elif isinstance(f, FunctionCallsStartedFrame):
            for llamada in f.function_calls:
                self.d.herramienta(llamada.function_name)
        elif isinstance(f, FunctionCallResultFrame):
            self.d.resultado(f.function_name, f.result)
        elif isinstance(f, ErrorFrame):
            quien = type(f.processor).__name__ if f.processor is not None else ""
            self.d.error(f"{quien}: {f.error}" if quien else str(f.error))
        elif isinstance(f, TTSSpeakFrame):
            self.d.dijo(f.text)
        elif isinstance(f, LLMTextFrame):
            self._partes.append(f.text)
        elif isinstance(f, BotStoppedSpeakingFrame):
            if self._partes:
                self.d.dijo("".join(self._partes))
                self._partes.clear()
            self.d.cerrar()


ACTUAL: Diagnostico | None = None


def archivo_por_defecto() -> Path:
    from .config import RAIZ

    return RAIZ / "datos" / "diagnostico.jsonl"


def abrir() -> Diagnostico:
    global ACTUAL
    if ACTUAL is None:
        ACTUAL = Diagnostico(archivo_por_defecto())
    return ACTUAL
