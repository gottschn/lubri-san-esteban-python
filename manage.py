#!/usr/bin/env python
"""Punto de entrada de Django: runserver, migrate, createsuperuser, etc."""
import os
import sys


def main():
    """Ejecuta los comandos de Django (runserver, migrate, test, etc.)."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
