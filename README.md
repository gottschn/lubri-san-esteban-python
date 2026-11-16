# Lubricentro San Esteban — App web en Django

Sistema de gestión para la venta de bidones a lubricentros y comercios.
San Esteban compra bidones vacíos de 5 L (y otros insumos) y los vende como
**bidón color (bc)** o **bidón de agua (ba)**, a veces fiado.

- **Login con roles**: Dueño y Empleado (permisos distintos).
- **ABM** de clientes, proveedores, productos y compras, con buscador y paginación.
- **Ventas** con varios renglones, precio de lista o acordado con el cliente.
- **Cobros y deudas**: cada venta queda pagada o en deuda; se registra el cobro después.
- **Cuenta corriente** de cada cliente: entregas, cobrado y deuda.
- **Stock automático**: compras suman, ventas restan. bc y ba salen del mismo bidón 5 L.
- **Remito imprimible** de cada venta.
- **Reportes** (solo dueño): entregado, cobrado, deuda, comprado, caja y mes a mes.
- **Historial de stock**: cada compra, venta, anulación y ajuste queda registrado con usuario y motivo
  (Productos → Movimientos). `python manage.py verificar_stock` controla que el historial cuadre.
- **Las ventas no se borran**: se anulan con motivo; quedan en el historial y dejan de contar en deudas.
- Viene con los **datos reales del Excel** `Lubricentro_Bidones.xlsx`
  (7 clientes, 5 proveedores, 14 compras, 45 entregas).

## Cómo correrlo (Windows)

Requisito: Python 3.10 o superior. Abrir una consola **en esta carpeta** (la que tiene `manage.py`):

```bash
python -m venv venv
venv\Scripts\activate          # Linux/Mac: source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate       # crea la base (las migraciones ya vienen)
python manage.py cargar_demo   # roles, usuarios y datos del Excel
python manage.py runserver
```

Abrir http://127.0.0.1:8000

| Usuario  | Contraseña   | Rol |
|----------|--------------|-----|
| admin    | admin1234    | Superusuario (incluye /admin/) |
| dueno    | dueno1234    | Dueño |
| empleado | empleado1234 | Empleado |

Para empezar de cero: borrar `db.sqlite3` y volver a correr `migrate` y `cargar_demo`.

## Configuración (variables de entorno)

La clave secreta, el modo debug y la base de datos se leen de variables de entorno.
Copiá `.env.example` como `.env` y completalo. Sin `.env` funciona igual en modo desarrollo con SQLite.
Si se define `DB_NAME`, usa PostgreSQL.

## PostgreSQL (con DBeaver)

1. Instalar PostgreSQL 16 y conectarse con DBeaver como `postgres`.
2. Abrir `postgres/crear_base.sql`, reemplazar `CAMBIAR_CLAVE_ADMIN` y `CAMBIAR_CLAVE_APP`
   y ejecutarlo (Alt+X). Crea la base `lubricentro` y dos usuarios:
   - `lubri_admin`: dueño de la base. Django lo usa solo para `migrate` y `test`.
   - `lubri_app`: el que usa la app. **No tiene permiso DELETE ni TRUNCATE**.
3. Completar `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_ADMIN_USER` y `DB_ADMIN_PASSWORD` en `.env`.
4. `python manage.py migrate` (da los permisos a `lubri_app` automáticamente) y `cargar_demo`.

## Nada se borra

- Clientes, proveedores y productos se **dan de baja** con motivo (baja lógica: `activo=False`,
  fecha, usuario y motivo) y se pueden reactivar desde "Ver dados de baja".
- Ventas y compras se **anulan** con motivo; el stock vuelve y queda en el historial.
- En PostgreSQL la propia base rechaza cualquier `DELETE` del usuario de la app.

## Subir a GitHub

El `.gitignore` ya excluye `venv/`, `db.sqlite3`, `.env` y `__pycache__/`.
Al subir, GitHub Actions (`.github/workflows/tests.yml`) corre los tests y `verificar_stock`
en cada push, una vez con SQLite y otra con un PostgreSQL temporal creado con el mismo
`crear_base.sql`, y comprueba que la base rechace los DELETE. Tu base real queda en tu PC.

## Reglas del sistema

Las reglas que todo cambio tiene que respetar (nada se borra, stock con historial, validaciones,
roles, secretos) están en [`BASES_DEL_SISTEMA.md`](BASES_DEL_SISTEMA.md). `CLAUDE.md` es el resumen
para asistentes de IA.

## Tests

```bash
python manage.py test
```

77 pruebas en `taller/tests.py` (pasan en SQLite y en PostgreSQL), incluida una que verifica que la carga del Excel da
los mismos totales: 824 bidones en stock, $ 1.322.500 entregado, $ 172.000 de deuda,
$ 936.084 comprado y $ 214.416 en caja.

## Arquitectura: MVC en Django (MTV)

| MVC         | Django   | Archivo(s)                           |
|-------------|----------|--------------------------------------|
| Modelo      | Model    | `taller/models.py`                   |
| Vista       | Template | `taller/templates/`                  |
| Controlador | View     | `taller/views.py` + `taller/urls.py` |

```
lubricentro/
├── manage.py
├── config/                 settings.py, urls.py
└── taller/
    ├── models.py           MODELO: Cliente, Proveedor, Producto, Compra, Venta, VentaItem
    ├── views.py            CONTROLADOR: ABM, ventas, cobros, reportes, permisos
    ├── urls.py             rutas
    ├── forms.py            formularios y validaciones
    ├── tests.py            pruebas automáticas
    ├── management/commands/
    │   ├── crear_roles.py  grupos Dueño y Empleado
    │   ├── cargar_demo.py  usuarios + datos del Excel
    │   └── datos_excel.py  los datos del Excel, en Python
    ├── static/taller/logo.svg
    └── templates/          VISTA
```
