# Buenas prácticas — cómo seguir desarrollando

Guía para agregar funciones (por ejemplo pagos parciales, límite de crédito o auditoría)
sin romper lo que ya anda. Las **reglas** del negocio están en `BASES_DEL_SISTEMA.md`;
acá está el **cómo**.

---

## 1. Lo genérico que ya existe (usalo, no lo copies)

La estructura de carpetas y las reglas de dependencia entre capas están en `ARQUITECTURA.md`.

| Pieza | Dónde | Qué hace sola |
|-------|-------|---------------|
| `ListadoBase` | `views/base.py` | Login + permiso `view_`, paginado (15), buscador `?q=`, filtro de activos / `?bajas=1`, y `puede_crear/editar/borrar` para el template |
| `AltaBase` / `ModificacionBase` | `views/base.py` | Formulario con permiso `add_` / `change_`, mensaje de éxito, template `comunes/form.html` |
| `BajaBase` | `views/base.py` | Baja lógica con motivo; hooks `impedimento()` (bloquea) y `aviso()` (advierte) |
| `ReactivarBase` | `views/base.py` | Reactivar por POST |
| `AuditadoMixin` | `views/base.py` | Las altas y modificaciones quedan en la auditoría (cambiá `accion_auditoria` / `detalle_auditoria()`) |
| `auditar()` | `servicios/auditoria.py` | Registrar cualquier otra acción: `auditar(self.request, "NUEVO_PAGO", "detalle")` |
| `campo_fecha` | `ListadoBase` | Filtro por rango de fechas `?desde=&hasta=` con dos campos en la cabecera |
| `columnas_excel` | `ListadoBase` | Botón "Excel": exporta todo lo filtrado. `[("Total", lambda v: Pesos(v.total)), ...]` |
| `whatsapp.link(texto, telefono)` | `servicios/whatsapp.py` | Botón que abre WhatsApp con el mensaje armado |
| `cuenta_corriente` | `servicios/cuenta_corriente.py` | `cuenta_de(cliente)`, `con_estado(ventas)`, `anotar_saldos(qs)`: deudas calculadas |
| `BajaLogica` | `models/base.py` | Campos `activo`, `fecha_baja`, `baja_por`, `motivo_baja`; `.activos()`, `dar_de_baja()`, `reactivar()` |
| `BootstrapMixin` | `forms/base.py` | Clases de Bootstrap en todos los campos |
| `NombreUnicoMixin` | `forms/base.py` | Nombre único sin importar mayúsculas, avisa si está dado de baja |
| `parciales/listado_cabecera.html` | templates | Título, buscador, "Ver dados de baja", botón Nuevo |
| `parciales/paginacion.html` | templates | Anterior / N de M / Siguiente |

### Receta: una grilla nueva con ABM completo

```python
# taller/models/vehiculos.py  (y agregarlo en taller/models/__init__.py)
class Vehiculo(BajaLogica):                       # baja lógica gratis
    patente = models.CharField(max_length=10, unique=True)
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name="vehiculos")

    class Meta(BajaLogica.Meta):
        abstract = False
        ordering = ["patente"]                     # el paginado necesita un orden fijo

    def __str__(self):
        return self.patente

# taller/views/vehiculos.py
class VehiculoList(ListadoBase):
    model = Vehiculo
    template_name = "taller/vehiculos/lista.html"
    campos_busqueda = ["patente", "cliente__nombre"]   # se puede buscar a través de FK

    def get_queryset(self):
        return super().get_queryset().select_related("cliente")   # evita N+1 consultas

class VehiculoCreate(AltaBase):
    model = Vehiculo
    form_class = VehiculoForm
    success_url = reverse_lazy("vehiculo_list")
    success_message = "Vehículo creado."
    titulo = "Nuevo vehículo"
# ...VehiculoUpdate, VehiculoBaja, VehiculoReactivar igual que los de Proveedor
```

```python
# taller/urls/vehiculos.py — y en taller/urls/__init__.py: path("vehiculos/", include("taller.urls.vehiculos"))
from ..views import vehiculos as v

urlpatterns = [
    path("", v.VehiculoList.as_view(), name="vehiculo_list"),
    path("nuevo/", v.VehiculoCreate.as_view(), name="vehiculo_create"),
    path("<int:pk>/editar/", v.VehiculoUpdate.as_view(), name="vehiculo_update"),
    path("<int:pk>/baja/", v.VehiculoBaja.as_view(), name="vehiculo_baja"),
    path("<int:pk>/reactivar/", v.VehiculoReactivar.as_view(), name="vehiculo_reactivar"),
]
```

Template `taller/vehiculos/lista.html` (y `template_name` en la vista): copiá `taller/proveedores/lista.html`
y cambiá columnas. Después: `makemigrations`, `migrate` (el Dueño recibe los permisos solo),
agregar al menú en `base.html`, registrar en `admin.py` con `SinBorrarAdmin`, y tests.

### Paginado y filtros genéricos

`parciales/paginacion.html` usa `{% querystring page=... %}` (Django 5.1+): conserva **todos** los parámetros
de la URL y cambia solo la página. El buscador de `parciales/listado_cabecera.html` también conserva los demás
filtros. Un filtro nuevo (`?desde=2026-01-01`) funciona en cualquier grilla sin tocar esos archivos.
Para botones de filtro: `href="{% querystring estado='anuladas' page=None %}"` (`None` saca el parámetro).

---

## 2. Modelos (`taller/models/`) — donde viven las reglas

- Las reglas del negocio van en el **modelo** (métodos como `mover_stock`), no en la vista ni el template.
  La vista llama a `venta.anular(...)`, no hace los pasos ella.
- Plata siempre `DecimalField` + `Decimal`, nunca `float` (0.1 + 0.2 ≠ 0.3).
- Datos del negocio relacionados con `on_delete=PROTECT`. `CASCADE` solo para partes de un todo
  (los renglones de una venta).
- Lo que no se puede romper nunca va también como restricción **en la base**:
  `CheckConstraint`, `UniqueConstraint`, `PositiveIntegerField`. El form puede saltearse; la base no.
- Un valor calculable (deuda, estado de pago) **se calcula** (`annotate`, `@property`), no se guarda.
  Excepción justificada: el stock, que se guarda por concurrencia y se audita con `verificar_stock`.
- Siempre `__str__`, `ordering` en `Meta` y `related_name` claro (`cliente.ventas`, no `venta_set`).
- Operaciones que tocan varias tablas: `with transaction.atomic():` (o todo o nada).

## 3. Migraciones

- `python manage.py makemigrations taller --name pagos_parciales` (nombre que diga qué hace).
- Ver el SQL antes de aplicar: `python manage.py sqlmigrate taller 0006`.
- **Nunca** editar una migración ya subida o aplicada; se crea otra.
- Para transformar datos existentes (ej. cobros viejos → pagos), una migración `RunPython`
  con función de vuelta (`reverse_code`), como `0004_saldo_inicial_historial.py`.
- Antes de subir: `python manage.py makemigrations --check` no tiene que detectar cambios.

## 4. Vistas (`taller/views/`)

- Heredá de las bases de la sección 1. Una vista nueva sin `ConPermiso`/`AccesoMixin` es un agujero.
- Toda acción que **cambia datos** va por **POST** (con `{% csrf_token %}`), nunca por un link GET.
- Optimizá consultas: `select_related` para FK, `prefetch_related` para listas,
  `annotate(Sum(...))` en vez de sumar en un `for`. Regla: una grilla = pocas consultas fijas,
  no una por fila.
- Errores de negocio (como `StockInsuficiente`) se atrapan y se muestran con
  `form.add_error(...)` o `messages.error(...)`, nunca una pantalla de error 500.
- Redirecciones con `?next=` siempre validadas con `url_has_allowed_host_and_scheme`.

## 5. Formularios (`taller/forms/`)

- Validá en `clean_<campo>()` (un campo) o `clean()` (varios campos juntos).
- Las listas desplegables muestran solo registros **activos**: `queryset=Cliente.objects.activos()`.
- Heredá `BootstrapMixin`; para fechas `FechaInput`.
- Mensajes de error en castellano y que digan qué hacer ("La fecha no puede ser futura").

## 6. Templates

- Siempre `{% extends "taller/base.html" %}` y reutilizá los `_parciales.html` con `{% include %}`.
- Sin lógica de negocio: si necesitás calcular algo, que lo haga la vista o el modelo.
- Links con `{% url 'nombre' pk %}`, nunca rutas escritas a mano.
- Plata con `floatformat:"2g"`; fechas con `date:"d/m/Y"`.
- Ocultar un botón **no** es seguridad: la vista igual controla el permiso.
- Nada de CDN (`https://cdn...`, Google Fonts): las librerías van en `taller/static/taller/vendor/`
  y se usan con `{% static %}`. El programa de escritorio no tiene internet.

## 7. Seguridad

- Secretos solo en `.env`. Si alguna vez subís uno por error, **cambiá la contraseña**: borrarlo
  del repo no alcanza, queda en el historial.
- En producción: `DJANGO_DEBUG=0`, `ALLOWED_HOSTS` real, clave secreta nueva.
- Permisos por rol en `crear_roles.py`; permisos nuevos (`ver_reportes`) en `Meta.permissions`.
- Nunca armar SQL concatenando texto del usuario; usar el ORM (o parámetros `%s`).

## 8. Tests (`taller/tests/`)

- Cada regla nueva o bug corregido → un test. Nombre que lo explique:
  `test_pago_mayor_a_la_deuda_queda_a_cuenta`.
- Estructura: **preparar** (crear datos) → **actuar** (un POST) → **verificar** (asserts).
- Probá también lo que **no** debe pasar: el Empleado recibe 403, el stock no baja de 0.
- Antes de subir: `python manage.py test` (PostgreSQL). Si tocaste algo de la base, también
  `DB_MOTOR=sqlite python manage.py test` (el programa de escritorio); GitHub Actions corre los dos.
- Nada de SQL propio de un motor (`ILIKE`, `DISTINCT ON`, `select_for_update`, `contrib.postgres`) en
  modelos, vistas o servicios: el ORM tiene que andar igual en PostgreSQL y en SQLite.
- Archivos temporales en tests: `carpeta_temporal()` de `tests/test_escritorio.py` (en Windows SQLite tarda en soltar el archivo).

## 9. Git y GitHub

- Una rama por función: `git switch -c feature/pagos-parciales`. `main` siempre anda.
- Commits chicos con mensaje en presente que diga qué y por qué:
  `Agrega pagos parciales con imputación automática`.
- Antes de empezar el día: `git pull`. Antes de subir: tests en verde.
- Subí la rama y abrí un Pull Request: GitHub Actions lo prueba antes de unirlo a `main`.
- Opcional: en Settings → Branches, proteger `main` para exigir Actions en verde.

## 10. Estilo de código

- PEP 8 (4 espacios, `snake_case` para funciones, `PascalCase` para clases).
- Linter: `pip install ruff` → `ruff check .` (la configuración está en `ruff.toml`; GitHub Actions lo corre).
- Nombres en español como el negocio (`Venta`, `cobrar`, `motivo_baja`).
- Los comentarios explican el **por qué** ("las compras anuladas no suman"), el código ya dice el qué.

---

## Checklist antes de cada push

- [ ] `python manage.py makemigrations --check` sin cambios pendientes
- [ ] `python manage.py test` en verde (y con `DB_MOTOR=sqlite` si tocaste la base)
- [ ] `python manage.py verificar_stock` sin diferencias
- [ ] `git status` no muestra `.env` ni `*_LOCAL.sql`
- [ ] Si cambió una regla: actualizado `BASES_DEL_SISTEMA.md`
- [ ] Probado a mano como **Empleado** además de Dueño
