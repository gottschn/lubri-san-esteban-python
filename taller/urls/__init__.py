"""
Mapa URL -> controlador de la app, separado por módulo (un archivo por cada uno).
<int:pk> es el id del registro. No hay ninguna URL que borre: hay bajas (lógicas),
reactivaciones y anulaciones. Los nombres (name=...) son los que usan {% url %} y reverse().
"""
from django.urls import include, path

urlpatterns = [
    path("", include("taller.urls.panel")),
    path("clientes/", include("taller.urls.clientes")),
    path("proveedores/", include("taller.urls.proveedores")),
    path("productos/", include("taller.urls.productos")),
    path("compras/", include("taller.urls.compras")),
    path("ventas/", include("taller.urls.ventas")),
    path("pagos/", include("taller.urls.pagos")),
    path("reportes/", include("taller.urls.reportes")),
    path("auditoria/", include("taller.urls.auditoria")),
    path("usuarios/", include("taller.urls.usuarios")),
    path("cuenta/", include("taller.urls.publico")),
    path("a-cobrar/", include("taller.urls.cobranzas")),
    path("sistema/", include("taller.urls.sistema")),
]
