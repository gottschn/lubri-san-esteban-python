# Arquitectura — Lubricentro San Esteban

Patrón **MVC**. Django lo llama **MTV** (Modelo, Template, Vista): lo que en MVC es el
*Controlador*, en Django se llama *view*, y lo que en MVC es la *Vista*, en Django es el *template*.

| Capa MVC        | En Django | Dónde                     | Qué hace |
|-----------------|-----------|---------------------------|----------|
| **Modelo**      | Model     | `taller/models/`          | Los datos y sus reglas (stock, baja lógica, anulaciones) |
| **Vista**       | Template  | `taller/templates/taller/`| Lo que se ve. Muestra datos, no decide nada |
| **Controlador** | View      | `taller/views/`           | Recibe el pedido, controla permisos, usa el modelo y elige el template |
| Rutas           | URLconf   | `taller/urls/`            | Qué URL va a qué controlador |
| Formularios     | Form      | `taller/forms/`           | Validan lo que carga el usuario |
| **Servicios**   | —         | `taller/servicios/`       | Lógica del negocio que usan varias pantallas (deudas, auditoría, WhatsApp, Excel) |

Cada capa está **separada por módulo del negocio**: clientes, proveedores, productos, compras,
ventas, pagos, reportes, auditoría y usuarios. Para tocar algo de pagos se abren los archivos
`pagos.py` de cada capa, y nada más.

## Cómo viaja un pedido

```
Navegador ──> config/urls.py ──> taller/urls/ventas.py ──> taller/views/ventas.py (VentaCreate)
                                                              │  usa
                                                              ├─> taller/forms/ventas.py      (valida)
                                                              ├─> taller/models/ventas.py     (guarda, mueve stock)
                                                              ├─> taller/servicios/...        (crédito, auditoría)
                                                              └─> taller/templates/taller/ventas/nueva.html
Navegador <────────────────────────── página HTML ─────────────┘
```

## Estructura

```
lubricentro/
├── manage.py
├── config/                     configuración (settings.py lee el .env) y URLs raíz (login, PWA)
├── postgres/                   scripts para crear la base y los usuarios en DBeaver
├── escritorio/                 programa de escritorio (.exe): lanzador, primer inicio, PyInstaller, instalador
└── taller/                     la app
    ├── models/                 MODELO ─ un archivo por parte del negocio
    │   ├── base.py             validadores, StockInsuficiente, BajaLogica (abstracto)
    │   ├── clientes.py         Cliente, PrecioCliente
    │   ├── proveedores.py      Proveedor
    │   ├── productos.py        Producto (mover_stock), MovimientoStock (historial)
    │   ├── compras.py          Compra
    │   ├── ventas.py           Venta, VentaItem
    │   ├── pagos.py            Pago
    │   └── auditoria.py        Auditoria
    ├── views/                  CONTROLADOR ─ un archivo por módulo
    │   ├── base.py             clases base: ListadoBase, AltaBase, ModificacionBase, BajaBase, permisos
    │   ├── panel.py · clientes.py · proveedores.py · productos.py · compras.py
    │   ├── ventas.py · pagos.py · reportes.py · auditoria.py · usuarios.py
    │   ├── sistema.py          copias de seguridad (solo escritorio)
    │   └── publico.py          páginas sin login (estado de cuenta del cliente)
    ├── urls/                   RUTAS ─ un archivo por módulo, se juntan en urls/__init__.py
    ├── forms/                  FORMULARIOS ─ base.py (comunes) + uno por módulo
    ├── servicios/              LÓGICA DE NEGOCIO COMPARTIDA (no dependen de las vistas)
    │   ├── cuenta_corriente.py deudas y estado de pago (se calculan, no se guardan)
    │   ├── auditoria.py        registrar acciones + señales de login/logout
    │   ├── seguridad.py        bloqueo de login por intentos fallidos
    │   ├── whatsapp.py         links wa.me y link firmado para el cliente
    │   ├── excel.py            exportar a .xlsx
    │   ├── resumen.py          resumen semanal
    │   ├── copias.py           copias de seguridad (programa de escritorio)
    │   ├── contexto.py         datos para todos los templates (menú)
    │   └── formato.py          importes en pesos
    ├── templates/
    │   ├── taller/             VISTA
    │   │   ├── base.html       esqueleto: menú, estilos, PWA
    │   │   ├── comunes/        form.html (todas las altas/ediciones), baja.html
    │   │   ├── parciales/      piezas que se incluyen: cabecera de listado, paginación, estado de venta
    │   │   └── panel/ clientes/ proveedores/ productos/ compras/ ventas/ pagos/
    │   │       reportes/ auditoria/ usuarios/ publico/
    │   ├── registration/       login.html (nombre que pide Django)
    │   └── pwa/                manifest y service worker
    ├── static/taller/          logo, íconos y vendor/ (Bootstrap y fuentes, sin CDN)
    ├── management/commands/    crear_roles, cargar_demo, verificar_stock, resumen_semanal
    ├── migrations/             historial de cambios de la base (no se editan)
    ├── tests/                  TESTS ─ uno por tema (test_ventas.py, test_pagos_y_credito.py, ...)
    ├── admin.py                panel /admin/ (sin borrados)
    └── apps.py                 al migrar: roles, permisos de PostgreSQL o triggers de SQLite
```

## Reglas de dependencia

- Los **modelos** no importan vistas, formularios ni servicios.
- Los **servicios** usan modelos; nunca vistas.
- Las **vistas** usan modelos, formularios y servicios; no tienen reglas de negocio propias
  (no calculan deudas ni mueven stock a mano: llaman al modelo o al servicio).
- Los **templates** solo muestran lo que les pasa la vista.
- Cada carpeta tiene un `__init__.py` que junta todo, así el resto del código importa
  `from taller.models import Venta` sin saber en qué archivo está.

## Agregar un módulo nuevo (ej. "vehículos")

1. `taller/models/vehiculos.py` + agregarlo en `taller/models/__init__.py` → `makemigrations`.
2. `taller/forms/vehiculos.py` + en `taller/forms/__init__.py`.
3. `taller/views/vehiculos.py` (heredando de `views/base.py`).
4. `taller/urls/vehiculos.py` + una línea en `taller/urls/__init__.py`.
5. `taller/templates/taller/vehiculos/lista.html`.
6. `taller/tests/test_vehiculos.py`.

## Una base, dos motores

El mismo código corre sobre **PostgreSQL** (desarrollo, GitHub Actions, versión online) y **SQLite**
(programa de escritorio). Se elige con `DB_MOTOR` en `config/settings.py`; lo único distinto por
motor es cómo la base protege los datos (`taller/apps.py`: permisos o triggers). Detalle en `ESCRITORIO.md`.

Receta completa en `BUENAS_PRACTICAS.md`; reglas que no se pueden romper en `BASES_DEL_SISTEMA.md`.
