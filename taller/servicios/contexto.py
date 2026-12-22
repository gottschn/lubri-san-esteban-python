"""Datos que todas las pantallas necesitan (se agregan solos al contexto de los templates)."""
from . import actualizacion, copias


def sistema(request):
    """Agrega a todas las pantallas si hay copias de seguridad (menú Copias)."""
    return {"copias_disponibles": copias.disponible(), "version_nueva": actualizacion.version_nueva()}
