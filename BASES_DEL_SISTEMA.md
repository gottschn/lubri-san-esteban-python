# Bases del sistema — Lubricentro San Esteban

Reglas que **todo cambio** al proyecto tiene que respetar (models, views, forms, admin,
templates, comandos o la base). Si una regla tiene que cambiar, se cambia primero acá,
después el código y los tests.

Las marcadas con 🧪 están verificadas por tests automáticos: si se rompen, `python manage.py test`
falla y GitHub Actions muestra la cruz roja.

---

## 1. Nada se borra

Los datos del negocio quedan siempre en la base, para poder auditar quién hizo qué y cuándo.

| Qué | Cómo se "elimina" | Campos |
|-----|-------------------|--------|
| Cliente, Proveedor, Producto | **Baja lógica** (se puede reactivar) | `activo`, `fecha_baja`, `baja_por`, `motivo_baja` |
| Venta, Compra | **Anulación** con motivo (no se reactiva) | `anulada_el`, `anulada_por`, `motivo_anulacion` |
| VentaItem, MovimientoStock | No se tocan: dependen de su venta o producto | — |
| Usuarios de Django | Se desactivan (destildar "Activo") | `is_active` |

- 🧪 Todo modelo nuevo de `taller` hereda de `BajaLogica` **o** tiene anulación (`anulada_el`).
- El motivo es obligatorio (mínimo 5 caracteres) y se guarda el usuario que lo hizo.
- Los listados muestran solo activos (`Modelo.objects.activos()`); los dados de baja se ven con "Ver dados de baja".
- Los formularios nuevos solo ofrecen registros activos en sus listas desplegables.
- Las ventas y compras anuladas **no suman** en totales, deudas ni reportes (`vigentes()` en `views.py`).
- Nunca usar `.delete()`, `on_delete=CASCADE` hacia datos del negocio, ni `DeleteView`.
  Las relaciones entre datos del negocio usan `on_delete=PROTECT`.

### En el admin (`taller/admin.py`)
- 🧪 Ningún modelo registrado permite borrar. Usar `SinBorrarAdmin` (o `SoloLecturaAdmin`) como base.
- 🧪 La acción "Eliminar seleccionados" está desactivada para todo el sitio.
- 🧪 Venta, Compra y MovimientoStock son **solo lectura**: el admin guarda directo en la base y
  se saltearía el movimiento de stock. Producto tiene `stock` como solo lectura.

### En PostgreSQL
- La app se conecta como `lubri_app`, que **no tiene permiso DELETE ni TRUNCATE**:
  aunque el código intentara borrar, la base lo rechaza.
- Excepción: las tablas de sesiones y de relaciones usuario/grupo/permiso
  (`TABLAS_CON_BORRADO` en `taller/apps.py`), que Django necesita para funcionar (logout, editar roles).
- Los permisos se aplican solos después de cada `migrate` (señal `post_migrate`). No otorgarlos a mano.

---

## 2. El stock nunca queda negativo y siempre tiene historial

- 🧪 El stock **solo** cambia con `Producto.mover_stock(cantidad, tipo, ...)`. Nunca
  `producto.stock = ...` ni `Producto.objects.update(stock=...)`.
- `mover_stock` hace un `UPDATE ... WHERE stock >= n` atómico y, si no alcanza, lanza
  `StockInsuficiente`; la vista la atrapa y muestra el error en el formulario.
- 🧪 Cada movimiento queda en `MovimientoStock` (tipo, cantidad, stock resultante, usuario, detalle).
- 🧪 `python manage.py verificar_stock`: la suma del historial de cada producto es igual a su stock.
- 🧪 `stock` es `PositiveIntegerField` con restricción CHECK en la base: es la última barrera.
- Las operaciones que tocan stock y otros datos van dentro de `transaction.atomic()`.
- Las variantes (bc, ba) no tienen stock propio: usan el del producto en `stock_de` ("Bidón 5 L").

---

## 3. Validaciones de datos

- 🧪 Precios y totales mayores a 0 (`PRECIO_POSITIVO`).
- 🧪 Ninguna fecha de venta, compra o cobro puede ser futura.
- 🧪 Un cobro no puede ser anterior a la entrega.
- 🧪 Nombres de cliente y proveedor únicos sin importar mayúsculas (`iexact`), incluidos los dados de baja.
- 🧪 Teléfono: solo números, espacios, `+`, `-` y paréntesis.
- Las validaciones van en el **modelo o el form**, nunca solo en el template (HTML se puede saltear).
- Redirecciones con `next` siempre controladas con `url_has_allowed_host_and_scheme`.

---

## 4. Usuarios, roles y permisos

| Rol | Puede |
|-----|-------|
| Dueño | Todo, incluidos reportes, compras, bajas y anulaciones |
| Empleado | Ver y cargar clientes y ventas, cobrar, ver productos |

- 🧪 Todas las vistas requieren login (`AccesoMixin`); sin permiso → página 403.
- Los permisos usan los de Django (`taller.add_venta`, `taller.ver_reportes`, ...) mediante `ConPermiso`.
- Los roles se arman en `management/commands/crear_roles.py` y se actualizan solos en cada `migrate`.
  Un permiso nuevo se agrega ahí.
- Los botones del template se muestran según `puede_crear`, `puede_editar`, `puede_borrar`,
  pero **la vista igual controla el permiso** (ocultar un botón no es seguridad).

---

## 5. Configuración y secretos

- La clave secreta, el modo debug y las contraseñas de la base van en `.env`, **nunca en el código**
  ni en GitHub. `.env.example` muestra las variables sin valores reales.
- Con `DB_NAME` definido se usa PostgreSQL; sin él, SQLite (desarrollo).
- `migrate`, `makemigrations` y `test` usan `lubri_admin`; todo lo demás, `lubri_app`.
- 🧪 Con `DJANGO_DEBUG=0` la app no arranca si la clave secreta es la de desarrollo.
- No se suben: `.env`, `db.sqlite3`, `venv/`, `__pycache__/`, `postgres/*_LOCAL.sql`.

---

## 6. Arquitectura y código

- Patrón MVC (Django lo llama MTV): reglas de negocio en `models.py`, decisiones en `views.py`,
  validaciones de formularios en `forms.py`, presentación en `templates/`. Los templates no deciden nada.
- Vistas basadas en clases que heredan de las bases de `views.py` (`ListadoBase`, `AltaBase`,
  `ModificacionBase`, `BajaBase`, `ReactivarBase`).
- Nombres en español, igual que el negocio (Venta, Cobrar, Bidón).
- Plata con `Decimal`, nunca `float`. Se muestra con separador de miles (`floatformat:"2g"`).
- Templates extienden `taller/base.html` y usan Bootstrap 5 con los colores de la marca.

---

## 7. Cambios en la base de datos

- Nunca editar una migración ya aplicada: se crea una nueva con `python manage.py makemigrations`.
- 🧪 GitHub Actions verifica que no falten migraciones (`makemigrations --check`).
- Si una migración cambia datos existentes, usar `RunPython` (ver `0004_saldo_inicial_historial.py`).

---

## 8. Tests

- Cada regla nueva o bug corregido lleva su test en `taller/tests.py`.
- Antes de subir: `python manage.py test` (77 tests). GitHub Actions los corre con SQLite y con
  PostgreSQL, carga los datos del Excel, corre `verificar_stock` y comprueba que la base rechace los DELETE.
