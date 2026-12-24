"""Lo que ves en la ventana mientras Jarvis corre."""

from __future__ import annotations

from rich.console import Console

from .voz.compuerta import Estado

ICONOS = {
    Estado.DORMIDO: ("[dim]○ Dormido[/] [dim]· di \"Hey Jarvis\"[/]", "dim"),
    Estado.ESCUCHANDO: ("[bold cyan]● Escuchando…[/]", "cyan"),
    Estado.PENSANDO: ("[bold yellow]◐ Pensando…[/]", "yellow"),
    Estado.HABLANDO: ("[bold green]♪ Hablando[/] [dim]· \"Hey Jarvis\" para interrumpir[/]", "green"),
}


class Consola:
    def __init__(self, nombre: str = "Jarvis"):
        self.c = Console(highlight=False)
        self.nombre = nombre

    def titulo(self, texto: str) -> None:
        self.c.rule(f"[bold cyan]{texto}[/]")

    def info(self, texto: str) -> None:
        self.c.print(f"[dim]{texto}[/]")

    def aviso(self, texto: str) -> None:
        self.c.print(f"[yellow]⚠ {texto}[/]")

    def error(self, texto: str) -> None:
        self.c.print(f"[bold red]✗ {texto}[/]")

    def estado(self, estado: Estado) -> None:
        self.c.print(ICONOS[estado][0])

    def casi(self, puntaje: float) -> None:
        self.c.print(f"[dim]… oí algo parecido a 'Hey Jarvis' ({puntaje:.2f}). "
                     "Si eras tú y no despertó, baja activacion.umbral en config/jarvis.yaml[/]")

    def tu(self, texto: str) -> None:
        self.c.print(f"[bold white]Tú:[/] {texto.strip()}")

    def jarvis(self, texto: str) -> None:
        self.c.print(f"[bold cyan]{self.nombre}:[/] {texto.strip()}")

    def tiempos(self, etapas: dict[str, float]) -> None:
        partes = " · ".join(f"{k} {v:.1f} s" for k, v in etapas.items() if k != "total")
        color = "green" if etapas["total"] < 1.5 else ("yellow" if etapas["total"] < 3 else "red")
        self.c.print(f"[dim]⏱ {partes} ·[/] [{color}]total {etapas['total']:.1f} s[/]")

    def atajo(self, texto: str, resultado, ms: float) -> None:
        marca = "[green]⚡[/]" if resultado.ok else "[red]⚡[/]"
        self.c.print(f"{marca} [dim]atajo en {ms:.0f} ms[/]")
