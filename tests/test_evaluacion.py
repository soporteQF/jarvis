"""Cuántos pedidos reales llegan a la acción correcta (enrutador + herramientas que se le mandan a la IA).
Antes de la revisión del 24 de diciembre: 81 % en los de ajuste y 60 % en los de aparte."""

from evaluacion.medir import evaluar
from evaluacion.pedidos import PEDIDOS
from evaluacion.pedidos_aparte import PEDIDOS as APARTE


def test_pedidos_de_ajuste():
    bien, fallos = evaluar(pedidos=PEDIDOS)
    assert bien / len(PEDIDOS) >= 0.95, fallos


def test_pedidos_aparte():
    bien, fallos = evaluar(pedidos=APARTE)
    assert bien / len(APARTE) >= 0.9, fallos
