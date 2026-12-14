"""Registra los modelos en el panel /admin/ que Django trae gratis.

Regla del sistema: NADA SE BORRA. Por eso en el admin:
- No existe la acción "Eliminar seleccionados" ni el botón "Eliminar" en ningún modelo.
- Compras, ventas y movimientos de stock son de SOLO LECTURA: el admin guarda directo
  en la base y se saltearía el movimiento de stock que hacen las pantallas de la app.
- Un usuario que ya no trabaja se desactiva (destildar "Activo"), no se borra.
En PostgreSQL, además, el usuario de la app no tiene permiso DELETE: aunque algo
intentara borrar, la base lo rechazaría."""
from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin, UserAdmin
from django.contrib.auth.models import Group, User

from .models import (
    Auditoria,
    Cliente,
    Compra,
    MovimientoStock,
    Pago,
    PrecioCliente,
    Producto,
    Proveedor,
    Venta,
    VentaItem,
)

admin.site.disable_action("delete_selected")


class SinBorrarAdmin(admin.ModelAdmin):
    """Admin base que nunca permite borrar: los datos se dan de baja o se anulan."""
    def has_delete_permission(self, request, obj=None):
        """Nadie puede borrar desde el admin."""
        return False


class SoloLecturaAdmin(SinBorrarAdmin):
    """Admin que solo deja mirar: ni agregar, ni cambiar, ni borrar."""
    def has_add_permission(self, request, obj=None):
        """No se puede agregar desde el admin."""
        return False

    def has_change_permission(self, request, obj=None):
        """No se puede modificar desde el admin."""
        return False


class VentaItemInline(admin.TabularInline):
    """Renglones de la venta, solo para ver dentro de la venta."""
    model = VentaItem
    extra = 0

    def has_add_permission(self, request, obj=None):
        """No se agregan renglones desde el admin."""
        return False

    def has_change_permission(self, request, obj=None):
        """No se modifican renglones desde el admin."""
        return False

    def has_delete_permission(self, request, obj=None):
        """No se borran renglones desde el admin."""
        return False


@admin.register(Venta)
class VentaAdmin(SoloLecturaAdmin):
    """Ventas en el admin, solo lectura (el stock se mueve solo desde la app)."""
    list_display = ["id", "fecha", "cliente", "anulada_el"]
    list_filter = ["cliente"]
    inlines = [VentaItemInline]


@admin.register(Compra)
class CompraAdmin(SoloLecturaAdmin):
    """Compras en el admin, solo lectura (el stock se mueve solo desde la app)."""
    list_display = ["fecha", "proveedor", "producto", "cantidad", "total", "anulada_el"]


@admin.register(MovimientoStock)
class MovimientoStockAdmin(SoloLecturaAdmin):
    """Historial de stock en el admin, solo lectura."""
    list_display = ["fecha", "producto", "tipo", "cantidad", "stock_resultante", "usuario"]
    list_filter = ["tipo", "producto"]


@admin.register(Pago)
class PagoAdmin(SoloLecturaAdmin):
    """Pagos en el admin, solo lectura."""
    list_display = ["fecha", "cliente", "monto", "medio", "venta", "anulada_el"]
    list_filter = ["medio"]


@admin.register(Auditoria)
class AuditoriaAdmin(SoloLecturaAdmin):
    """Auditoría en el admin, solo lectura."""
    list_display = ["fecha", "usuario", "accion", "detalle", "ip"]
    list_filter = ["accion"]
    search_fields = ["detalle", "usuario__username"]


@admin.register(PrecioCliente)
class PrecioClienteAdmin(SinBorrarAdmin):
    """Precios especiales por cliente en el admin, sin borrar."""
    list_display = ["cliente", "producto", "precio", "actualizado_el"]


@admin.register(Producto)
class ProductoAdmin(SinBorrarAdmin):
    """Productos en el admin; el stock es solo lectura."""
    list_display = ["nombre", "codigo", "precio_venta", "stock", "stock_de", "activo"]
    readonly_fields = ["stock"]  # el stock solo cambia por movimientos (desde la app)


@admin.register(Cliente)
class ClienteAdmin(SinBorrarAdmin):
    """Clientes en el admin, sin borrar."""
    list_display = ["nombre", "tipo", "telefono", "activo"]


@admin.register(Proveedor)
class ProveedorAdmin(SinBorrarAdmin):
    """Proveedores en el admin, sin borrar."""
    list_display = ["nombre", "telefono", "activo"]


# Usuarios y roles de Django: tampoco se borran.
admin.site.unregister(User)
admin.site.unregister(Group)


@admin.register(User)
class UsuarioAdmin(UserAdmin):
    """El administrador (superusuario) se crea SOLO desde la base, con
    `python manage.py createsuperuser`. Desde acá nadie puede volver administrador a otro
    usuario ni tocar a un administrador; los usuarios comunes se gestionan desde la app."""
    readonly_fields = ["is_superuser", "last_login", "date_joined"]

    def has_delete_permission(self, request, obj=None):
        """Los usuarios no se borran: se desactivan."""
        return False

    def has_change_permission(self, request, obj=None):
        """Nadie puede modificar a otro administrador desde el admin."""
        if obj is not None and obj.is_superuser and obj != request.user:
            return False
        return super().has_change_permission(request, obj)


@admin.register(Group)
class RolAdmin(GroupAdmin):
    """Roles (grupos de permisos) en el admin, sin borrar."""
    def has_delete_permission(self, request, obj=None):
        """Los roles no se borran."""
        return False


admin.site.site_header = "Lubricentro San Esteban"
admin.site.site_title = "San Esteban"
admin.site.index_title = "Administración"
