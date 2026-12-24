"""Detector de la palabra de activación ("Hey Jarvis").

Implementa en pocas líneas la inferencia de openWakeWord (Apache-2.0) usando solo
onnxruntime y numpy: espectrograma mel -> embedding de voz de Google -> clasificador
"hey_jarvis". Así evitamos dependencias pesadas (scipy, scikit-learn, tflite) que
complican la instalación en Windows.

El audio de entrada es PCM de 16 bits, mono, a 16 kHz.
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import numpy as np

FRAGMENTO = 1280  # 80 ms a 16 kHz: la unidad con la que trabaja openWakeWord
VENTANA_MEL = 76  # cuadros mel que mira el modelo de embeddings
PASO_MEL = 8  # cuadros mel nuevos por cada fragmento de 80 ms


@dataclass
class Deteccion:
    """Resultado de procesar audio."""

    puntaje: float
    detectado: bool


class DetectorPalabraClave:
    """Detecta "Hey Jarvis" (u otro modelo de openWakeWord) en audio continuo.

    Args:
        carpeta_modelos: carpeta con ``melspectrogram.onnx``, ``embedding_model.onnx``
            y el modelo de la palabra (por defecto ``hey_jarvis_v0.1.onnx``).
        modelo: nombre del archivo del clasificador, sin extensión.
        umbral: puntaje (0 a 1) desde el que cuenta como detección.
        pausa_s: tiempo mínimo entre dos detecciones, para no disparar dos veces.
        hilos: hilos de CPU para onnxruntime (1 basta y deja libre el resto).
    """

    def __init__(
        self,
        carpeta_modelos: str | Path,
        modelo: str = "hey_jarvis_v0.1",
        umbral: float = 0.5,
        pausa_s: float = 1.5,
        hilos: int = 1,
    ):
        import onnxruntime as ort

        carpeta = Path(carpeta_modelos)
        opciones = ort.SessionOptions()
        opciones.inter_op_num_threads = hilos
        opciones.intra_op_num_threads = hilos
        opciones.log_severity_level = 3
        proveedores = ["CPUExecutionProvider"]

        def sesion(nombre: str):
            ruta = carpeta / nombre
            if not ruta.exists():
                raise FileNotFoundError(
                    f"Falta el modelo {ruta}. Ejecuta: python -m jarvis descargar"
                )
            return ort.InferenceSession(str(ruta), sess_options=opciones, providers=proveedores)

        self._mel = sesion("melspectrogram.onnx")
        self._emb = sesion("embedding_model.onnx")
        self._clf = sesion(f"{modelo}.onnx")
        self._clf_entrada = self._clf.get_inputs()[0].name
        self._n_cuadros = int(self._clf.get_inputs()[0].shape[1])  # normalmente 16

        self.umbral = umbral
        self.pausa_s = pausa_s
        self.reiniciar()

    # ------------------------------------------------------------------ internos
    def _melspectrograma(self, audio: np.ndarray) -> np.ndarray:
        x = audio.astype(np.float32)[None, :]
        spec = np.squeeze(self._mel.run(None, {"input": x})[0])
        return spec / 10.0 + 2.0  # misma transformación que openWakeWord

    def _embeddings(self, ventanas: np.ndarray) -> np.ndarray:
        salida = self._emb.run(None, {"input_1": ventanas.astype(np.float32)})[0]
        return salida.reshape(ventanas.shape[0], -1)

    # ------------------------------------------------------------------ público
    def reiniciar(self) -> None:
        """Vacía los búferes, por ejemplo al volver a dormir."""
        self._crudo: deque[int] = deque(maxlen=16000 * 10)
        self._resto = np.zeros(0, dtype=np.int16)
        self._mel_buf = np.ones((VENTANA_MEL, 32), dtype=np.float32)
        # Igual que openWakeWord: arrancamos con embeddings de ruido para llenar la historia.
        ruido = np.random.default_rng(0).integers(-1000, 1000, 16000 * 4).astype(np.int16)
        spec = self._melspectrograma(ruido)
        ventanas = [
            spec[i : i + VENTANA_MEL]
            for i in range(0, spec.shape[0], PASO_MEL)
            if spec[i : i + VENTANA_MEL].shape[0] == VENTANA_MEL
        ]
        self._feat = self._embeddings(np.array(ventanas)[..., None])
        self._predicciones = 0
        self._ultima = 0.0

    def procesar(self, pcm16: bytes | np.ndarray) -> Deteccion:
        """Procesa audio nuevo y devuelve el puntaje más alto visto en él."""
        audio = (
            np.frombuffer(pcm16, dtype=np.int16) if isinstance(pcm16, (bytes, bytearray)) else pcm16
        )
        if self._resto.size:
            audio = np.concatenate((self._resto, audio))
        n = (audio.size // FRAGMENTO) * FRAGMENTO
        self._resto = audio[n:].copy()

        mejor = 0.0
        for i in range(0, n, FRAGMENTO):
            mejor = max(mejor, self._paso(audio[i : i + FRAGMENTO]))

        ahora = time.monotonic()
        detectado = mejor >= self.umbral and (ahora - self._ultima) >= self.pausa_s
        if detectado:
            self._ultima = ahora
        return Deteccion(puntaje=mejor, detectado=detectado)

    def _paso(self, fragmento: np.ndarray) -> float:
        self._crudo.extend(fragmento.tolist())
        # 3 cuadros extra (480 muestras) de contexto, como en openWakeWord.
        ventana = np.fromiter(self._crudo, dtype=np.int16)[-(FRAGMENTO + 160 * 3) :]
        self._mel_buf = np.vstack((self._mel_buf, self._melspectrograma(ventana)))[-970:]
        x = self._mel_buf[-VENTANA_MEL:][None, :, :, None]
        self._feat = np.vstack((self._feat, self._embeddings(x)))[-120:]

        entrada = self._feat[-self._n_cuadros :][None].astype(np.float32)
        puntaje = float(np.squeeze(self._clf.run(None, {self._clf_entrada: entrada})[0]))
        self._predicciones += 1
        if self._predicciones <= 5:  # las primeras predicciones no son fiables
            return 0.0
        return puntaje
