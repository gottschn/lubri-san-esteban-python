"""Configuración de la app y tareas que corren después de cada migrate (roles, permisos y protecciones)."""
from django.apps import AppConfig
from django.db.models.signals import post_migrate

# PostgreSQL: únicas tablas donde el usuario de la app puede borrar filas. Son tablas internas de Django:
#   django_session            -> al cerrar sesión se borra la sesión.
#   auth_user_groups, ...     -> al sacarle un rol a un usuario se borra ese vínculo.
# Ningún dato del negocio (clientes, ventas, compras, stock) se puede borrar.
TABLAS_CON_BORRADO = ["django_session", "auth_user_groups", "auth_user_user_permissions",
                      "auth_group_permissions"]

# Tablas donde el usuario de la app solo puede AGREGAR filas (ni modificar ni borrar):
# el registro de auditoría no se puede retocar ni desde la app.
TABLAS_SOLO_AGREGAR = ["taller_auditoria"]


def actualizar_roles(sender, using="default", **kwargs):
    """Después de cada `migrate`, vuelve a armar los roles: si se agrega un modelo nuevo
    (como MovimientoStock), el Dueño recibe sus permisos sin tener que acordarse de nada.
    Solo en la base principal: `exportar_escritorio` arma otra base y le copia los roles tal cual."""
    if using != "default":
        return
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


def proteger_sqlite(sender, using="default", **kwargs):
    """Solo en SQLite (el programa de escritorio): como SQLite no tiene usuarios con permisos,
    la regla "nada se borra" se hace con TRIGGERS. La base rechaza cualquier DELETE sobre las
    tablas del negocio y los usuarios, y cualquier UPDATE sobre la auditoría.
    Se recrean al final de cada `migrate` (si una migración rearma una tabla, vuelven a quedar)."""
    from django.db import connections

    conexion = connections[using]
    if conexion.vendor != "sqlite":
        return
    with conexion.cursor() as cursor:
        tablas = [fila[0] for fila in cursor.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND "
            "(name LIKE 'taller\\_%' ESCAPE '\\' OR name IN ('auth_user', 'auth_group'))")]
        for tabla in tablas:
            cursor.execute(
                f'CREATE TRIGGER IF NOT EXISTS "nada_se_borra_{tabla}" BEFORE DELETE ON "{tabla}" '
                f"BEGIN SELECT RAISE(ABORT, 'Nada se borra: usá la baja lógica o la anulación'); END")
        for tabla in TABLAS_SOLO_AGREGAR:
            cursor.execute(
                f'CREATE TRIGGER IF NOT EXISTS "no_se_modifica_{tabla}" BEFORE UPDATE ON "{tabla}" '
                f"BEGIN SELECT RAISE(ABORT, 'La auditoría no se modifica'); END")


class TallerConfig(AppConfig):
    """Configuración de la app taller."""
    default_auto_field = "django.db.models.BigAutoField"
    name = "taller"

    def ready(self):
        """Conecta las tareas de después de migrate y las señales de auditoría."""
        # post_migrate es una "señal": Django avisa cuando terminó de migrar.
        post_migrate.connect(actualizar_roles, sender=self)
        post_migrate.connect(permisos_postgres, sender=self)
        post_migrate.connect(proteger_sqlite, sender=self)
        from .servicios import auditoria  # noqa: F401  registra las señales de login/logout
