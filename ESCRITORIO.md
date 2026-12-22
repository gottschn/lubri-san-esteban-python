# Programa de escritorio (SanEsteban.exe)

El mismo sistema, instalado en una PC con Windows: doble clic y anda, **sin instalar Python ni
PostgreSQL y sin internet**. Usa el mismo código que la versión web; lo único que cambia es la base.

| | Desarrollo / GitHub Actions / online | Programa de escritorio |
|---|---|---|
| Base | PostgreSQL (`DB_MOTOR=postgres`) | SQLite: un solo archivo (`DB_MOTOR=sqlite`) |
| "Nada se borra" | `lubri_app` sin permiso DELETE | Triggers en la base que rechazan DELETE |
| Auditoría inalterable | `lubri_app` sin UPDATE | Trigger que rechaza UPDATE |
| Servidor | runserver / el del hosting | waitress, solo para esa PC (127.0.0.1) |
| Copias de seguridad | las del servidor de la base | automáticas, en Documentos\SanEsteban\copias |

## Cómo funciona

```
SanEsteban.exe ──> escritorio/lanzador.py
                    1. carpeta de datos  %LOCALAPPDATA%\SanEsteban
                       (sanesteban.sqlite3, clave_secreta.txt, registro.log)
                    2. ¿ya estaba abierto? → muestra esa ventana y termina
                    3. migrate (copia de seguridad ANTES si hay cambios de estructura)
                    4. primer inicio → ventana para crear el ADMINISTRADOR
                    5. copia de seguridad del día
                    6. servidor waitress en 127.0.0.1:8765
                    7. ventana propia (pywebview); si no se puede, el navegador
                   al cerrar la ventana se apaga el servidor
```

- **El administrador** se crea en el primer inicio, en una ventanita del instalador (igual que
  `createsuperuser`). El programa arranca siempre **vacío**: los datos de un negocio se cargan desde la
  app o, si ya estaban en PostgreSQL, con `exportar_escritorio` (más abajo).
  Después, como siempre, el administrador crea al Dueño y a los empleados desde **Usuarios**.
- **Los datos no están en la carpeta del programa**: desinstalar o actualizar nunca borra la base ni las copias.
- **Copias de seguridad**: una por día al abrir, otra antes de cada actualización y las que haga el
  Dueño desde el menú **Copias** (ahí también se bajan, para guardarlas en un pendrive). Se guardan las últimas 30.
- **Sin internet**: Bootstrap y las fuentes vienen dentro del programa (`taller/static/taller/vendor/`).
- Si algo falla al abrir, aparece un aviso y el detalle queda en `%LOCALAPPDATA%\SanEsteban\registro.log`.

## Empezar de cero

Desinstalar no borra los datos (a propósito). Para dejar una PC como recién instalada: cerrar San Esteban
y en PowerShell `Rename-Item "$env:LOCALAPPDATA\SanEsteban" "SanEsteban-viejo"`. Al abrirlo pide crear
el administrador otra vez. Cuando estés seguro, se puede borrar la carpeta `SanEsteban-viejo`.

## Copia fuera de la PC

En **Copias → Copia fuera de esta PC**, el Dueño elige una carpeta de Google Drive (con "Drive para
escritorio" instalado) o de un pendrive. Desde ese momento cada copia (la diaria, la de antes de
actualizar y las manuales) se guarda también ahí, y se conservan las últimas 30. Si la carpeta no está
disponible (pendrive desconectado), la copia en la PC se hace igual y la pantalla avisa.

## Aviso de versión nueva

Al abrirse, el programa consulta en segundo plano la última versión publicada en Releases
(`taller/servicios/actualizacion.py`). Si hay una más nueva, el Dueño ve arriba un aviso con el botón
**Descargar**. Sin internet no pasa nada. Solo funciona si el repositorio es público y en las versiones
publicadas con una etiqueta (`v1.2.3`); las armadas a mano dicen "dev" y no consultan.

## Volver a una copia de seguridad

En **Copias**, botón **Volver a esta** en la copia elegida → tildar la confirmación → **Volver a esta copia**.
Antes de cambiar, el programa guarda el estado actual como "Antes de volver a otra copia", así que si
fue un error se puede volver a esa. Queda en la auditoría y hay que entrar de nuevo con usuario y contraseña.

A mano (por ejemplo si el programa no abre): cerrar San Esteban, abrir `%LOCALAPPDATA%\SanEsteban`,
renombrar `sanesteban.sqlite3` a `sanesteban-viejo.sqlite3`, copiar ahí la copia elegida de
`Documentos\SanEsteban\copias` con el nombre `sanesteban.sqlite3` y abrir el programa.

## Pasar los datos de PostgreSQL al programa

Si ya cargaste datos en la versión con PostgreSQL y querés llevarlos a la PC del negocio:

```bash
python manage.py exportar_escritorio sanesteban.sqlite3
```

Copia todo (clientes, ventas, pagos, compras, historial de stock, usuarios con sus contraseñas,
roles y auditoría) conservando los números de remito, y al final compara cantidades y totales entre
las dos bases. Después: cerrar el programa en la PC y copiar el archivo a
`%LOCALAPPDATA%\SanEsteban\sanesteban.sqlite3` (si ya había una, guardala antes como en la sección anterior).
Si el archivo de destino ya existe hace falta `--reemplazar` (y el anterior queda en `copias/`).

## Armar el .exe

**Automático (recomendado)**: cada push corre el job `escritorio` de GitHub Actions en una máquina Windows:
tests con SQLite → `SanEsteban.exe` → prueba del .exe → instalador. Se baja en
**Actions → la corrida → Artifacts → SanEsteban-Instalador**.

**Publicar una versión** (link fijo, sin vencimiento): crear una etiqueta y subirla.

```bash
git tag v1.0.0
git push origin v1.0.0
```

GitHub Actions arma el instalador y lo publica en **Releases → San Esteban v1.0.0**. Para la próxima
versión, `v1.0.1`, `v1.1.0`, etc. Si el repositorio es privado, para descargarlo hay que entrar con una
cuenta de GitHub que tenga acceso.

**En tu PC** (Windows, Python 3.12):

```bash
pip install -r requirements-escritorio.txt
pyinstaller escritorio/sanesteban.spec --noconfirm     # → dist\SanEsteban\SanEsteban.exe
iscc escritorio\instalador.iss                          # → dist\SanEsteban-Instalador.exe (requiere Inno Setup 6)
```

Probarlo sin armar nada (desde el código):

```bash
python -m escritorio.lanzador            # usa %LOCALAPPDATA%\SanEsteban como el programa real
set SANESTEBAN_DATOS=C:\temp\prueba      # o una carpeta aparte para no tocar tus datos
```

Probar con SQLite los tests o la app web: `set DB_MOTOR=sqlite` y después `python manage.py test`
(o `runserver`; la base queda en `sanesteban.sqlite3`, que no se sube a GitHub).

## Archivos

| Archivo | Qué es |
|---|---|
| `escritorio/lanzador.py` | Todo lo que hace el programa al abrirse (ver arriba). `--prueba` = arranca, se prueba y se cierra |
| `escritorio/primer_inicio.py` | Ventanitas (tkinter): crear administrador, aviso de error |
| `escritorio/iniciar.py` | Punto de entrada del .exe |
| `escritorio/sanesteban.spec` | Receta de PyInstaller |
| `escritorio/instalador.iss` | Receta del instalador (Inno Setup) |
| `taller/servicios/copias.py` | Copias de seguridad (API backup de SQLite) |
| `taller/views/sistema.py` | Pantalla **Copias** (solo Dueño y solo en el programa de escritorio) |
| `taller/management/commands/exportar_escritorio.py` | PostgreSQL → archivo SQLite |
| `taller/apps.py` → `proteger_sqlite` | Triggers "nada se borra" en SQLite |

## Aviso de Windows la primera vez

Como el programa no está firmado digitalmente (un certificado cuesta plata por año), Windows
SmartScreen puede mostrar "Windows protegió su PC". Es normal en programas chicos: **Más información
→ Ejecutar de todas formas**. Pasa solo la primera vez.
