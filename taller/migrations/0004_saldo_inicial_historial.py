"""Migración de DATOS (no cambia tablas): las bases que ya tenían stock antes de que
existiera el historial reciben un movimiento "Stock inicial" por lo que hay hoy.
Así, desde ahora, la suma de los movimientos de cada producto coincide con su stock."""
from django.db import migrations
from django.utils import timezone


def registrar_saldo_inicial(apps, schema_editor):
    # En una migración se usa apps.get_model (la versión del modelo de ese momento),
    # nunca el import directo de taller.models.
    Producto = apps.get_model("taller", "Producto")
    MovimientoStock = apps.get_model("taller", "MovimientoStock")
    for producto in Producto.objects.filter(stock_de__isnull=True, stock__gt=0):
        if not MovimientoStock.objects.filter(producto=producto).exists():
            MovimientoStock.objects.create(
                producto=producto, tipo="INICIAL", cantidad=producto.stock, stock_resultante=producto.stock,
                fecha=timezone.now(), detalle="Saldo al activar el historial de stock")


def deshacer(apps, schema_editor):
    apps.get_model("taller", "MovimientoStock").objects.filter(
        detalle="Saldo al activar el historial de stock").delete()


class Migration(migrations.Migration):
    dependencies = [("taller", "0003_historial_y_anulaciones")]
    operations = [migrations.RunPython(registrar_saldo_inicial, deshacer)]
