from django.apps import AppConfig
from django.db.models.signals import post_migrate

# Únicas tablas donde el usuario de la app puede borrar filas. Son tablas internas de Django:
#   django_session            -> al cerrar sesión se borra la sesión.
#   auth_user_groups, ...     -> al sacarle un rol a un usuario se borra ese vínculo.
# Ningún dato del negocio (clientes, ventas, compras, stock) se puede borrar.
TABLAS_CON_BORRADO = ["django_session", "auth_user_groups", "auth_user_user_permissions",
                      "auth_group_permissions"]

# Tablas donde el usuario de la app solo puede AGREGAR filas (ni modificar ni borrar):
# el registro de auditoría no se puede retocar ni desde la app.
TABLAS_SOLO_AGREGAR = ["taller_auditoria"]


def actualizar_roles(sender, **kwargs):
    """Después de cada `migrate`, vuelve a armar los roles: si se agrega un modelo nuevo
    (como MovimientoStock), el Dueño recibe sus permisos sin tener que acordarse de nada."""
    from django.core.management import call_command
    call_command("crear_roles", verbosity=0)


def permisos_postgres(sender, using="default", **kwargs):
    """Solo en PostgreSQL: el usuario de la app (DB_USER) puede leer, agregar y modificar,
    pero NO borrar. Lo corre el administrador al final de cada `migrate`, así las tablas
    nuevas quedan con los permisos correctos automáticamente."""
    from django.conf import settings
    from django.db import connections

    conexion = connections[using]
    usuario_app = getattr(settings, "DB_USUARIO_APP", "")
    if conexion.vendor != "postgresql" or not usuario_app or usuario_app == conexion.settings_dict["USER"]:
        return
    u = conexion.ops.quote_name(usuario_app)
    with conexion.cursor() as cursor:
        cursor.execute(f"GRANT USAGE ON SCHEMA public TO {u}")
        cursor.execute(f"REVOKE DELETE, TRUNCATE ON ALL TABLES IN SCHEMA public FROM {u}")
        cursor.execute(f"GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO {u}")
        cursor.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {u}")
        for tabla in TABLAS_CON_BORRADO:
            cursor.execute(f"GRANT DELETE ON {conexion.ops.quote_name(tabla)} TO {u}")
        for tabla in TABLAS_SOLO_AGREGAR:
            cursor.execute(f"REVOKE UPDATE ON {conexion.ops.quote_name(tabla)} FROM {u}")


class TallerConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "taller"

    def ready(self):
        # post_migrate es una "señal": Django avisa cuando terminó de migrar.
        post_migrate.connect(actualizar_roles, sender=self)
        post_migrate.connect(permisos_postgres, sender=self)
        from .servicios import auditoria  # noqa: F401  registra las señales de login/logout
