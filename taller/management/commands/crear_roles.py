"""
Comando: `python manage.py crear_roles`
Crea los grupos (roles) con sus permisos. Se puede correr varias veces sin problema.

Django crea solo 4 permisos por modelo: add_, change_, delete_, view_
(alta, modificación, baja, consulta). Acá decidimos qué puede hacer cada rol.
"""
from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand

ROLES = {
    # El dueño puede todo dentro de la app "taller", incluidos compras y reportes.
    "Dueño": "todos",
    # El empleado atiende: carga clientes, registra ventas y pagos.
    # No anula ni da de baja, no toca productos, precios, compras ni proveedores, no define
    # límites de crédito, y no ve reportes ni auditoría.
    "Empleado": [
        "view_cliente", "add_cliente", "change_cliente",
        "view_venta", "add_venta",
        "view_pago", "add_pago",
        "view_producto",
    ],
}


class Command(BaseCommand):
    """Crea o actualiza los roles Dueño y Empleado con sus permisos."""
    help = "Crea los roles Dueño y Empleado con sus permisos."

    def handle(self, *args, **options):
        """Asigna a cada rol sus permisos."""
        permisos_taller = Permission.objects.filter(content_type__app_label="taller")
        for nombre, permisos in ROLES.items():
            grupo, _ = Group.objects.get_or_create(name=nombre)
            if permisos == "todos":
                grupo.permissions.set(permisos_taller)
            else:
                grupo.permissions.set(permisos_taller.filter(codename__in=permisos))
            if options.get("verbosity", 1):
                self.stdout.write(f"Rol '{nombre}': {grupo.permissions.count()} permisos")
