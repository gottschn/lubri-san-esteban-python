# CLAUDE.md

App web Django para el Lubricentro San Esteban (TP de la facultad): venta fiada de bidones de 5 L
(bc = bidón color, ba = bidón de agua), compras a proveedores, stock con historial, login y roles.

**Antes de cambiar cualquier cosa, leer y respetar `BASES_DEL_SISTEMA.md`.** Lo más importante:

- Nada se borra: baja lógica (`BajaLogica`) o anulación con motivo. Nunca `.delete()` ni `DeleteView`.
- El stock solo cambia con `Producto.mover_stock()`; nunca asignar `stock` directamente.
- Todo admin hereda de `SinBorrarAdmin` / `SoloLecturaAdmin`.
- Secretos solo en `.env`.
- Si una regla tiene que cambiar, primero se actualiza `BASES_DEL_SISTEMA.md`.

## Comandos

```bash
python manage.py test             # 77 tests; tienen que pasar antes de subir
python manage.py makemigrations   # después de cambiar models.py
python manage.py migrate          # también aplica roles y permisos de PostgreSQL
python manage.py cargar_demo      # usuarios de prueba y datos del Excel
python manage.py verificar_stock  # el stock coincide con el historial
python manage.py runserver
```

## Dónde está cada cosa

- `taller/models.py`: datos y reglas (stock, baja lógica, anulaciones)
- `taller/views.py` + `taller/urls.py`: controladores y rutas
- `taller/forms.py`: validaciones de formularios
- `taller/templates/taller/`: pantallas (Bootstrap 5)
- `taller/admin.py`: panel /admin/ sin borrados
- `taller/apps.py`: permisos de PostgreSQL después de `migrate`
- `taller/management/commands/`: crear_roles, cargar_demo, verificar_stock, datos del Excel
- `postgres/crear_base.sql`: crear base y usuarios en DBeaver
