"""Punto de entrada del .exe (PyInstaller arranca acá). Toda la lógica está en lanzador.py."""
import sys

from escritorio.lanzador import main

if __name__ == "__main__":
    sys.exit(main())
