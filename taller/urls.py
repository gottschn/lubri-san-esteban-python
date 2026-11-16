"""Mapa URL -> vista. <int:pk> es el id del registro.
No hay ninguna URL que borre: hay bajas (lógicas), reactivaciones y anulaciones."""
from django.urls import path

from . import views

urlpatterns = [
    path("", views.InicioView.as_view(), name="inicio"),

    path("clientes/", views.ClienteList.as_view(), name="cliente_list"),
    path("clientes/nuevo/", views.ClienteCreate.as_view(), name="cliente_create"),
    path("clientes/<int:pk>/", views.ClienteDetalle.as_view(), name="cliente_detalle"),
    path("clientes/<int:pk>/editar/", views.ClienteUpdate.as_view(), name="cliente_update"),
    path("clientes/<int:pk>/baja/", views.ClienteBaja.as_view(), name="cliente_baja"),
    path("clientes/<int:pk>/reactivar/", views.ClienteReactivar.as_view(), name="cliente_reactivar"),

    path("proveedores/", views.ProveedorList.as_view(), name="proveedor_list"),
    path("proveedores/nuevo/", views.ProveedorCreate.as_view(), name="proveedor_create"),
    path("proveedores/<int:pk>/editar/", views.ProveedorUpdate.as_view(), name="proveedor_update"),
    path("proveedores/<int:pk>/baja/", views.ProveedorBaja.as_view(), name="proveedor_baja"),
    path("proveedores/<int:pk>/reactivar/", views.ProveedorReactivar.as_view(), name="proveedor_reactivar"),

    path("productos/", views.ProductoList.as_view(), name="producto_list"),
    path("productos/nuevo/", views.ProductoCreate.as_view(), name="producto_create"),
    path("productos/<int:pk>/editar/", views.ProductoUpdate.as_view(), name="producto_update"),
    path("productos/<int:pk>/baja/", views.ProductoBaja.as_view(), name="producto_baja"),
    path("productos/<int:pk>/reactivar/", views.ProductoReactivar.as_view(), name="producto_reactivar"),
    path("productos/<int:pk>/movimientos/", views.ProductoMovimientos.as_view(), name="producto_movimientos"),

    path("compras/", views.CompraList.as_view(), name="compra_list"),
    path("compras/nueva/", views.CompraCreate.as_view(), name="compra_create"),
    path("compras/<int:pk>/editar/", views.CompraUpdate.as_view(), name="compra_update"),
    path("compras/<int:pk>/anular/", views.CompraAnular.as_view(), name="compra_anular"),

    # Ventas: no se editan ni se borran; se anulan (quedan registradas). "Cobrar" abre un pago.
    path("ventas/", views.VentaList.as_view(), name="venta_list"),
    path("ventas/nueva/", views.VentaCreate.as_view(), name="venta_create"),
    path("ventas/<int:pk>/", views.VentaRemito.as_view(), name="venta_remito"),
    path("ventas/<int:pk>/cobrar/", views.VentaCobrar.as_view(), name="venta_cobrar"),
    path("ventas/<int:pk>/anular/", views.VentaAnular.as_view(), name="venta_anular"),

    # Pagos: pueden ser parciales o cubrir varias ventas. No se borran: se anulan.
    path("pagos/", views.PagoList.as_view(), name="pago_list"),
    path("pagos/nuevo/", views.PagoCreate.as_view(), name="pago_create"),
    path("pagos/<int:pk>/anular/", views.PagoAnular.as_view(), name="pago_anular"),

    path("reportes/", views.ReportesView.as_view(), name="reportes"),
    # Link de solo lectura que se manda al cliente por WhatsApp (firmado, sin login).
    path("cuenta/<str:token>/", views.EstadoCuentaPublico.as_view(), name="estado_publico"),
    path("auditoria/", views.AuditoriaList.as_view(), name="auditoria_list"),

    # Usuarios: solo el administrador. El administrador mismo se crea desde la base
    # (python manage.py createsuperuser), nunca desde acá.
    path("usuarios/", views.UsuarioList.as_view(), name="usuario_list"),
    path("usuarios/nuevo/", views.UsuarioCreate.as_view(), name="usuario_create"),
    path("usuarios/<int:pk>/editar/", views.UsuarioUpdate.as_view(), name="usuario_update"),
    path("usuarios/<int:pk>/clave/", views.UsuarioClave.as_view(), name="usuario_clave"),
    path("usuarios/<int:pk>/baja/", views.UsuarioBaja.as_view(), name="usuario_baja"),
    path("usuarios/<int:pk>/reactivar/", views.UsuarioReactivar.as_view(), name="usuario_reactivar"),
]
