# CLAUDE.md

App web Django para el Lubricentro San Esteban (TP de la facultad): venta fiada de bidones de 5 L
(bc = bidón color, ba = bidón de agua), compras a proveedores, stock con historial, pagos parciales,
límite de crédito, auditoría, login y roles.

**Antes de cambiar cualquier cosa, leer y respetar `BASES_DEL_SISTEMA.md`.** Lo más importante:

- Nada se borra: baja lógica (`BajaLogica`) o anulación con motivo. Nunca `.delete()` ni `DeleteView`.
- Deudas y estado de pago se CALCULAN en `taller/servicios/cuenta_corriente.py`; nunca guardar "pagada" ni "saldo".
- Toda acción importante se audita con `auditar(request, ACCION, detalle)` (`taller/servicios/auditoria.py`).
- El administrador se crea solo con `createsuperuser`; la app nunca crea ni modifica superusuarios.
- El stock solo cambia con `Producto.mover_stock()`; nunca asignar `stock` directamente.
- Todo admin hereda de `SinBorrarAdmin` / `SoloLecturaAdmin`.
- Secretos solo en `.env`.
- Si una regla tiene que cambiar, primero se actualiza `BASES_DEL_SISTEMA.md`.

## Comandos

```bash
python manage.py test             # 121 tests; tienen que pasar antes de subir
python manage.py makemigrations   # después de cambiar algo en taller/models/
ruff check .                      # estilo e imports (pip install ruff)
python manage.py migrate          # también aplica roles y permisos de PostgreSQL
python manage.py cargar_demo      # usuarios de prueba y datos del Excel
python manage.py createsuperuser  # el administrador (única forma de crearlo)
python manage.py verificar_stock  # el stock coincide con el historial
python manage.py resumen_semanal  # resumen de la semana (--email para mandarlo)
python manage.py runserver
```

## Dónde está cada cosa

Arquitectura MVC separada por capa y por módulo (detalle en `ARQUITECTURA.md`):

- `taller/models/<módulo>.py`: datos y reglas (stock, baja lógica, anulaciones)
- `taller/views/<módulo>.py`: controladores; clases base en `taller/views/base.py`
- `taller/urls/<módulo>.py`: rutas, juntadas en `taller/urls/__init__.py`
- `taller/forms/<módulo>.py`: validaciones; comunes en `taller/forms/base.py`
- `taller/servicios/`: cuenta_corriente (deudas FIFO), auditoria, seguridad, whatsapp, excel, resumen, formato
- `taller/templates/taller/<módulo>/`: pantallas; `comunes/` y `parciales/` para lo compartido
- `taller/templates/pwa/`: manifest y service worker (no cachear pantallas con datos)
- `taller/tests/test_<tema>.py`: tests; datos comunes en `taller/tests/base.py`
- `taller/admin.py`: panel /admin/ sin borrados · `taller/apps.py`: permisos de PostgreSQL después de `migrate`
- `taller/management/commands/`: crear_roles, cargar_demo, verificar_stock, resumen_semanal
- `postgres/crear_base.sql`: crear base y usuarios en DBeaver
