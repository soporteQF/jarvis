"""El icono de Jarvis (junto al reloj y en los accesos directos), dibujado con Pillow."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

COLORES = {
    "dormido": (96, 116, 148),
    "escuchando": (56, 220, 255),
    "pensando": (138, 112, 255),
    "hablando": (62, 230, 190),
    "mudo": (255, 93, 115),
}


def dibujar(color: tuple[int, int, int] = COLORES["escuchando"], tam: int = 64) -> Image.Image:
    escala = 4
    n = tam * escala
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    brillo = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(brillo)
    m = n * 0.12
    d.ellipse([m, m, n - m, n - m], fill=(*color, 150))
    brillo = brillo.filter(ImageFilter.GaussianBlur(n * 0.08))
    img.alpha_composite(brillo)
    d = ImageDraw.Draw(img)
    m = n * 0.16
    d.ellipse([m, m, n - m, n - m], fill=(8, 12, 20, 255), outline=(*color, 255), width=int(n * 0.07))
    c = n * 0.33
    d.ellipse([c, c, n - c, n - c], fill=(*color, 255))
    c2 = n * 0.42
    d.ellipse([c2, c2 - n * 0.03, n - c2 - n * 0.04, n - c2 - n * 0.07], fill=(255, 255, 255, 200))
    return img.resize((tam, tam), Image.LANCZOS)


def guardar_ico(ruta: Path) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    grande = dibujar(tam=256)
    grande.save(ruta, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return ruta
