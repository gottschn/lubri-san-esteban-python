# Lubricentro San Esteban — App web en Django

Sistema de gestión para la venta de bidones a lubricentros y comercios.

- **Login con roles**: Dueño y Empleado (permisos distintos).
- **ABM** de clientes, proveedores, productos y compras, con buscador y paginación.
- **Ventas** con varios renglones, precio de lista o acordado con el cliente.
- **Pagos parciales**: un pago puede cubrir parte de una venta, varias, o quedar a favor del cliente.
  El estado de cada venta (pendiente, parcial, pagada) se calcula, no se guarda.
- **Cuenta corriente** de cada cliente: debe, haber y saldo, como un extracto.
- **Límite de crédito** por cliente: el empleado no puede pasarlo; el dueño puede autorizarlo.
- **Auditoría**: quién hizo qué, cuándo y desde qué IP (solo dueño, nadie puede editarla).
- **Usuarios**: el administrador da de alta Dueños y Empleados desde la app.
- **Seguridad**: bloqueo después de 5 intentos fallidos de login, sesión que vence sin uso y contraseñas fuertes.
- **WhatsApp**: botones para mandar el remito, el estado de cuenta (con un link de solo lectura para el
  cliente) y el resumen semanal. Sin API paga: abre WhatsApp con el mensaje armado.
- **Excel**: cada listado se baja a Excel con lo filtrado (incluido el rango de fechas); también la cuenta corriente.
- **Precio por cliente**: precio especial de bc y ba para cada cliente; si no tiene, se usa el de lista.
- **Resumen semanal**: `python manage.py resumen_semanal [--email ...]` o el botón del Panel.
- **App en el celular (PWA)**: se instala desde el navegador como una app, con página "Sin conexión".
- **Stock automático**: compras suman, ventas restan. bc y ba salen del mismo bidón 5 L.
- **Remito imprimible** de cada venta.
- **Reportes** (solo dueño): entregado, cobrado, deuda, comprado, caja y mes a mes.
- **Historial de stock**: cada compra, venta, anulación y ajuste queda registrado con usuario y motivo
  (Productos → Movimientos). `python manage.py verificar_stock` controla que el historial cuadre.
- **Programa de escritorio** (`SanEsteban.exe` + instalador): anda en una PC sin internet, con la base
  en un archivo, copias de seguridad automáticas y el mismo código. Ver `ESCRITORIO.md`.
- **Las ventas no se borran**: se anulan con motivo; quedan en el historial y dejan de contar en deudas.
  (7 clientes, 5 proveedores, 14 compras, 45 entregas).

## Prueba rápida (sin instalar PostgreSQL)

Para probarlo en cualquier PC con Python 3.10 o superior, usando SQLite (la base queda en un archivo):

```bash
python -m venv venv
venv\Scripts\activate                 # Linux/Mac: source venv/bin/activate
pip install -r requirements.txt
set DB_MOTOR=sqlite                   # PowerShell: $env:DB_MOTOR="sqlite" · Linux/Mac: export DB_MOTOR=sqlite
python manage.py migrate
python manage.py cargar_demo          # usuarios de prueba y datos del Excel
python manage.py runserver
```

Abrir http://127.0.0.1:8000 y entrar con `dueno` / `dueno1234` o `empleado` / `empleado1234`.
Tests: `python manage.py test` (156 tests).

## Contenidos de Programación 1 aplicados

| Contenido | Dónde está en el proyecto |
|-----------|---------------------------|
| Entorno virtual (venv) y `requirements.txt` | Instalación de arriba |
| Módulos externos | **Django** (framework web), **openpyxl** (Excel), **psycopg** (PostgreSQL) |
| Módulos propios | `taller/servicios/` (deudas, auditoría, WhatsApp, Excel, copias), `taller/models/`, `taller/views/` |
| Funciones con una sola responsabilidad | Ej.: `cuenta_de(cliente)`, `validar_no_futura(fecha)`, `Producto.mover_stock()` |
| Docstrings (PEP 257) | En todos los módulos, clases y funciones; `ruff` lo controla (regla D1) |
| Estilo PEP 8 | `ruff check .` (configuración en `ruff.toml`), también en GitHub Actions |
| Manejo de errores (`try/except`) | Stock insuficiente al vender, comprar o anular; link vencido del cliente; mes inválido en reportes; copias de seguridad |
| Lectura y escritura de archivos | Exporta listados a Excel, lee el `.env`, escribe el registro y las copias de la base |
| Estructuras de datos | Listas, diccionarios y dataclasses en `servicios/cuenta_corriente.py` |
| Tests | `taller/tests/`: 156 tests automáticos |

## Cómo correrlo con PostgreSQL (Windows)

Requisito: Python 3.10 o superior. Abrir una consola **en esta carpeta** (la que tiene `manage.py`):

```bash
python -m venv venv
venv\Scripts\activate          # Linux/Mac: source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate       # crea la base (las migraciones ya vienen)
python manage.py cargar_demo   # roles, usuarios de prueba y datos del Excel
python manage.py createsuperuser   # el ADMINISTRADOR: solo se crea así, desde la base
python manage.py runserver
```

Abrir http://127.0.0.1:8000

| Usuario  | Contraseña   | Rol |
|----------|--------------|-----|
| (el que crees con `createsuperuser`) | (la tuya) | Administrador: gestiona usuarios y entra a /admin/ |
| dueno    | dueno1234    | Dueño |
| empleado | empleado1234 | Empleado |

El administrador **no** se puede crear ni modificar desde la app ni desde /admin/: solo desde la base.
Los demás usuarios los crea el administrador en **Usuarios** (con rol, cambio de contraseña y desactivación).

Para empezar de cero: en DBeaver, borrar y volver a crear la base con `postgres/crear_base.sql`,
y correr de nuevo `migrate`, `cargar_demo` y `createsuperuser`.

## Configuración (variables de entorno)

La clave secreta, el modo debug y la base de datos se leen de variables de entorno.
Copiá `.env.example` como `.env` y completalo. Para desarrollar se usa **PostgreSQL**: sin los datos de
la base en el `.env`, no arranca y avisa qué falta. El programa de escritorio usa **SQLite**
(`DB_MOTOR=sqlite`), con las mismas reglas: ver `ESCRITORIO.md`.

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
- En PostgreSQL la propia base rechaza cualquier `DELETE` del usuario de la app; en el programa de
  escritorio (SQLite) lo rechazan triggers.

## Subir a GitHub

El `.gitignore` ya excluye `venv/`, `.env`, `postgres/*_LOCAL.sql` y `__pycache__/`.
Al subir, GitHub Actions (`.github/workflows/tests.yml`) corre los tests y `verificar_stock`
en cada push, con un PostgreSQL temporal creado con el mismo
`crear_base.sql`, y comprueba que la base rechace los DELETE. Tu base real queda en tu PC.

## Reglas del sistema

La arquitectura está explicada en [`ARQUITECTURA.md`](ARQUITECTURA.md). Las reglas que todo cambio tiene que respetar (nada se borra, stock con historial, validaciones,
roles, secretos) están en [`BASES_DEL_SISTEMA.md`](BASES_DEL_SISTEMA.md). `CLAUDE.md` es el resumen
para asistentes de IA.

## Tests

```bash
python manage.py test
```

121 pruebas en `taller/tests/`, separadas por tema (sobre PostgreSQL), incluida una que verifica que la carga del Excel da
los mismos totales: 824 bidones en stock, $ 1.322.500 entregado, $ 172.000 de deuda,
$ 936.084 comprado y $ 214.416 en caja.

## Arquitectura: MVC en Django (MTV)

| MVC         | Django   | Carpeta                                 |
|-------------|----------|-----------------------------------------|
| Modelo      | Model    | `taller/models/`                        |
| Vista       | Template | `taller/templates/taller/`              |
| Controlador | View     | `taller/views/` + rutas en `taller/urls/` |

Además: `taller/forms/` (validaciones) y `taller/servicios/` (deudas, auditoría, WhatsApp, Excel).
Cada capa está separada en un archivo por módulo (clientes, ventas, pagos, ...).
Todo el detalle, con el recorrido de un pedido y la estructura completa, en [`ARQUITECTURA.md`](ARQUITECTURA.md).

## Licencia

Código abierto bajo la licencia MIT (ver `LICENSE`): se puede usar, copiar y modificar libremente,
manteniendo el aviso de autor.
