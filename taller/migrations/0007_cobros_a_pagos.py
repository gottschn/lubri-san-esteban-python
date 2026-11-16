"""Pasa los cobros que ya existían (una fecha de pago por venta) a la tabla de pagos,
sin perder datos: cada venta cobrada genera un Pago por su total, a su fecha, aplicado
a esa venta. Después de esto, 0008 quita la columna fecha_pago."""
from decimal import Decimal

from django.db import migrations


def cobros_a_pagos(apps, schema_editor):
    Venta = apps.get_model("taller", "Venta")
    Pago = apps.get_model("taller", "Pago")
    for venta in Venta.objects.filter(fecha_pago__isnull=False, anulada_el__isnull=True):
        total = sum((i.cantidad * i.precio_unitario for i in venta.items.all()), Decimal("0"))
        if total > 0:
            Pago.objects.create(cliente_id=venta.cliente_id, fecha=venta.fecha_pago, monto=total,
                                medio="OTRO", venta=venta, registrado_por_id=venta.vendedor_id,
                                observacion="Cobro registrado antes de los pagos parciales")


def pagos_a_cobros(apps, schema_editor):
    """Vuelta atrás: una venta cubierta por un pago dirigido a ella recupera su fecha de pago."""
    Pago = apps.get_model("taller", "Pago")
    for pago in Pago.objects.filter(venta__isnull=False, anulada_el__isnull=True):
        pago.venta.fecha_pago = pago.fecha
        pago.venta.save(update_fields=["fecha_pago"])


class Migration(migrations.Migration):
    dependencies = [("taller", "0006_pagos_credito_auditoria")]
    operations = [migrations.RunPython(cobros_a_pagos, pagos_a_cobros)]
