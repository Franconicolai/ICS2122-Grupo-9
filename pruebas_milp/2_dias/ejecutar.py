"""Corre la prueba de 2 días (miércoles y jueves, H = 48 h)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'comun'))
from ejecutar_prueba import correr  # noqa: E402

if __name__ == '__main__':
    correr(2)
