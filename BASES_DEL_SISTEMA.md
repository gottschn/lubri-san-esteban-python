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
| Venta, Compra, Pago | **Anulación** con motivo (no se reactiva) | `anulada_el`, `anulada_por`, `motivo_anulacion` |
| VentaItem, MovimientoStock | No se tocan: dependen de su venta o producto | — |
| Auditoria | Solo se agrega: nadie la edita, anula ni borra | — |
| Usuarios | Se desactivan desde **Usuarios** (no pueden entrar; su historial queda) | `is_active` |

- 🧪 Todo modelo nuevo de `taller` hereda de `BajaLogica` **o** tiene anulación (`anulada_el`)
  (excepciones justificadas en el test: renglones, historial de stock, auditoría y precios por cliente).
- El motivo es obligatorio (mínimo 5 caracteres) y se guarda el usuario que lo hizo.
- Los listados muestran solo activos (`Modelo.objects.activos()`); los dados de baja se ven con "Ver dados de baja".
- Los formularios nuevos solo ofrecen registros activos en sus listas desplegables.
- Las ventas, compras y pagos anulados **no suman** en totales, deudas ni reportes.
- Nunca usar `.delete()`, `on_delete=CASCADE` hacia datos del negocio, ni `DeleteView`.
  Las relaciones entre datos del negocio usan `on_delete=PROTECT`.

### En el admin (`taller/admin.py`)
- 🧪 Ningún modelo registrado permite borrar. Usar `SinBorrarAdmin` (o `SoloLecturaAdmin`) como base.
- 🧪 La acción "Eliminar seleccionados" está desactivada para todo el sitio.
- 🧪 Venta, Compra y MovimientoStock son **solo lectura**: el admin guarda directo en la base y
  se saltearía el movimiento de stock. Producto tiene `stock` como solo lectura.

### En la base (PostgreSQL y SQLite)
- La app se conecta como `lubri_app`, que **no tiene permiso DELETE ni TRUNCATE**:
  aunque el código intentara borrar, la base lo rechaza.
- Excepción: las tablas de sesiones y de relaciones usuario/grupo/permiso
  (`TABLAS_CON_BORRADO` en `taller/apps.py`), que Django necesita para funcionar (logout, editar roles).
- 🧪 (GitHub Actions) En `taller_auditoria` la app solo puede **agregar** (sin UPDATE): el registro no se puede retocar
  (`TABLAS_SOLO_AGREGAR` en `taller/apps.py`).
- Los permisos se aplican solos después de cada `migrate` (señal `post_migrate`). No otorgarlos a mano.
- 🧪 **SQLite (programa de escritorio)**: no tiene usuarios con permisos, así que la misma regla la cumplen
  **triggers** que rechazan todo DELETE en las tablas `taller_*`, `auth_user` y `auth_group`, y todo UPDATE en
  `taller_auditoria` (`proteger_sqlite` en `taller/apps.py`, también después de cada `migrate`).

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

## 3. Pagos, deudas y crédito

- 🧪 La deuda y el estado de cada venta (PENDIENTE, PARCIAL, PAGADA) **no se guardan**: se calculan
  en `taller/servicios/cuenta_corriente.py` a partir de ventas y pagos vigentes. Nunca agregar un campo "pagada"
  ni "saldo".
- 🧪 Reparto de un pago: primero la venta indicada ("Aplicar primero a"), después las ventas más viejas
  (FIFO). Lo que sobra queda **a favor** del cliente y cubre sus próximas ventas.
- 🧪 Un pago es mayor a 0, no puede ser futuro, ni anterior a la venta a la que se aplica, ni aplicarse
  a una venta de otro cliente o anulada.
- 🧪 Anular una venta pagada no pierde la plata: queda a favor del cliente. Si se le devolvió, se anula el pago.
- 🧪 "Cobrada en el momento" = un `Pago` por el total aplicado a esa venta.
- 🧪 **Límite de crédito** (`Cliente.limite_credito`, 0 = sin límite): una venta fiada que lo supera se
  rechaza. Con el permiso `gestionar_credito` (Dueño) se puede autorizar tildando la casilla, y queda en
  la auditoría (`LIMITE_SUPERADO`). Solo ese permiso ve y cambia el límite.

## 4. Validaciones de datos

- 🧪 Precios y totales mayores a 0 (`PRECIO_POSITIVO`).
- 🧪 Ninguna fecha de venta, compra o cobro puede ser futura.
- 🧪 Nombres de cliente y proveedor únicos sin importar mayúsculas (`iexact`), incluidos los dados de baja.
- 🧪 Teléfono: solo números, espacios, `+`, `-` y paréntesis.
- Las validaciones van en el **modelo o el form**, nunca solo en el template (HTML se puede saltear).
- Redirecciones con `next` siempre controladas con `url_has_allowed_host_and_scheme`.

---

## 5. Usuarios, roles y permisos

| Rol | Puede |
|-----|-------|
| Administrador | Gestionar usuarios (Usuarios) y entrar a /admin/. **Se crea solo desde la base o el instalador** |
| Dueño | Todo lo del negocio: reportes, compras, bajas, anulaciones, límites de crédito, auditoría |
| Empleado | Ver y cargar clientes y ventas, registrar pagos, ver productos |

- 🧪 El **administrador** (superusuario) se crea **únicamente** con `python manage.py createsuperuser`.
  En el programa de escritorio, el equivalente es la ventana del **primer inicio** (solo aparece si no hay
  ningún administrador). Ni la app, ni /admin/, ni `cargar_demo` pueden crear otro administrador o modificar uno existente.
- 🧪 Solo el administrador ve **Usuarios**: crea Dueños y Empleados, cambia rol y contraseña, desactiva
  y reactiva. Todo queda en la auditoría.

- 🧪 Todas las vistas requieren login (`AccesoMixin`); sin permiso → página 403.
- Los permisos usan los de Django (`taller.add_venta`, `taller.ver_reportes`, ...) mediante `ConPermiso`.
- Los roles se arman en `management/commands/crear_roles.py` y se actualizan solos en cada `migrate`.
  Un permiso nuevo se agrega ahí.
- Los botones del template se muestran según `puede_crear`, `puede_editar`, `puede_borrar`,
  pero **la vista igual controla el permiso** (ocultar un botón no es seguridad).

---

## 6. Auditoría

- 🧪 Se registran: login, logout, login fallido (sin la contraseña), altas, modificaciones, bajas,
  reactivaciones, ventas, pagos, compras, anulaciones, ajustes de stock, límites superados y cambios de usuarios.
- Cada registro guarda usuario, acción, detalle, fecha y IP. Se agrega con `auditar(request, ACCION, detalle)`
  (`taller/servicios/auditoria.py`); las clases base (`AltaBase`, `ModificacionBase`, `BajaBase`, `ReactivarBase`) ya lo hacen.
- 🧪 Solo el Dueño la ve (`view_auditoria`); no existen permisos para agregarla, cambiarla ni borrarla.

## 7. Seguridad, WhatsApp, Excel y app

- 🧪 **Login**: después de `LOGIN_INTENTOS_MAX` (5) intentos fallidos seguidos, ese usuario queda bloqueado
  `LOGIN_BLOQUEO_MINUTOS` (15) desde esa IP. Queda en la auditoría (`LOGIN_BLOQUEADO`).
- 🧪 La sesión vence después de `SESION_MINUTOS` (120) sin uso. Contraseñas: mínimo 8, no comunes, no solo números.
- 🧪 **WhatsApp**: el sistema nunca manda mensajes solo; arma el link `wa.me` y la persona lo envía.
- 🧪 El **link de solo lectura** del cliente va firmado, vence a los `ESTADO_CUENTA_DIAS` (30) y deja de andar
  si el cliente se da de baja. Muestra solo su saldo, sus entregas pendientes y sus pagos: nada interno.
- 🧪 **Excel**: solo con permiso `ver_reportes` (Dueño). Exporta todo lo filtrado, con importes como números.
  Cada exportación queda en la auditoría (`EXPORTAR`).
- 🧪 **Precio por cliente** (`PrecioCliente`): vacío = precio de lista; se edita, nunca se borra; solo quien
  puede cambiar productos (Dueño) lo ve. Cada cambio queda auditado (`PRECIO_CLIENTE`).
- 🧪 **PWA**: el teléfono guarda solo logo, íconos y la página "Sin conexión". Las pantallas con datos
  se piden siempre al servidor: nunca se ve un saldo viejo ni quedan datos del negocio en el celular.

## 8. Configuración y secretos

- La clave secreta, el modo debug y las contraseñas de la base van en `.env`, **nunca en el código**
  ni en GitHub. `.env.example` muestra las variables sin valores reales.
- 🧪 Dos motores, el mismo código (`DB_MOTOR`): **PostgreSQL** para desarrollo, GitHub Actions y la versión
  online; **SQLite** para el programa de escritorio. Con PostgreSQL, sin los datos de conexión en el `.env`
  la app no arranca y dice qué falta. Los tests pasan en los dos.
- Nada específico de un motor fuera de `config/settings.py` y `taller/apps.py` (siempre preguntando
  `connection.vendor`).
- `migrate`, `makemigrations` y `test` usan `lubri_admin`; todo lo demás, `lubri_app`.
- 🧪 Con `DJANGO_DEBUG=0` la app no arranca si la clave secreta es la de desarrollo.
- No se suben: `.env`, `venv/`, `__pycache__/`, `postgres/*_LOCAL.sql`, `*.sqlite3`, `build/`, `dist/`.

---

## 9. Arquitectura y código

- Patrón MVC (Django lo llama MTV), separado por capa **y** por módulo (ver `ARQUITECTURA.md`):
  reglas de negocio en `taller/models/`, controladores en `taller/views/`, rutas en `taller/urls/`,
  validaciones en `taller/forms/`, lógica compartida en `taller/servicios/`, presentación en
  `taller/templates/taller/<módulo>/`. Los templates no deciden nada.
- Los modelos y servicios nunca importan vistas. Las vistas no tienen reglas propias: llaman al modelo o al servicio.
- Vistas basadas en clases que heredan de `taller/views/base.py` (`ListadoBase`, `AltaBase`,
  `ModificacionBase`, `BajaBase`, `ReactivarBase`).
- Nombres en español, igual que el negocio (Venta, Cobrar, Bidón).
- Plata con `Decimal`, nunca `float`. Se muestra con separador de miles (`floatformat:"2g"`).
- Templates extienden `taller/base.html` y usan Bootstrap 5 con los colores de la marca.

---

## 10. Cambios en la base de datos

- Nunca editar una migración ya aplicada: se crea una nueva con `python manage.py makemigrations`.
- 🧪 GitHub Actions verifica que no falten migraciones (`makemigrations --check`).
- Si una migración cambia datos existentes, usar `RunPython` con vuelta atrás
  (ver `0004_saldo_inicial_historial.py` y `0007_cobros_a_pagos.py`).

---

## 11. Tests

- Cada regla nueva o bug corregido lleva su test en `taller/tests/` (en el archivo de su tema).
- Antes de subir: `python manage.py test` (144 tests). GitHub Actions los corre en un
  PostgreSQL temporal, carga los datos del Excel, corre `verificar_stock` y comprueba que la base rechace los DELETE.
  En paralelo, en Windows: los tests con SQLite, arma `SanEsteban.exe`, lo prueba y arma el instalador.

## 12. Programa de escritorio

- 🧪 Las pantallas no dependen de internet: Bootstrap y fuentes se sirven desde `taller/static/taller/vendor/`.
  Nada de CDN en los templates.
- 🧪 Copias de seguridad: una por día, otra antes de cada actualización de la base y las manuales del Dueño
  (menú **Copias**, solo en el escritorio). Cada copia se verifica (`integrity_check`), se guardan las últimas 30
  y las manuales y descargas quedan en la auditoría (`COPIA_SEGURIDAD`).
- 🧪 **Copia fuera de la PC**: si el Dueño elige una carpeta extra (Drive o pendrive), cada copia se guarda
  también ahí. Si no está disponible, la copia local se hace igual y se avisa.
- 🧪 **Volver a una copia**: pide confirmación, guarda antes el estado actual ("antes-de-restaurar"), queda en la
  auditoría y cierra la sesión. Nunca se pierde nada sin una copia que lo guarde.
- Los datos viven fuera de la carpeta del programa (`%LOCALAPPDATA%\SanEsteban`): instalar, actualizar o
  desinstalar nunca toca la base.
- El servidor del programa escucha solo en `127.0.0.1` (no es accesible desde otra PC de la red).
