"""
Resumen de la semana para el dueño: cuánto se vendió y cobró, quién debe más y qué stock está bajo.
Se usa en dos lugares:
  - En el Panel, botón "Resumen por WhatsApp" (se lo manda a sí mismo o a quien quiera).
  - Comando `python manage.py resumen_semanal [--email dueño@mail.com]`, para programarlo
    (Programador de tareas de Windows o el cron del servidor) y recibirlo solo cada lunes.
"""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from ..models import Compra, Pago, Producto, VentaItem
from . import cuenta_corriente as cc
from .formato import pesos


def armar_resumen(dias=7, hasta=None):
    """Arma el resumen de los últimos días: vendido, cobrado, comprado, deuda y stock."""
    hasta = hasta or timezone.localdate()
    desde = hasta - timedelta(days=dias - 1)
    items = VentaItem.objects.filter(venta__anulada_el__isnull=True, venta__fecha__date__gte=desde,
                                     venta__fecha__date__lte=hasta)
    vendido = sum((i.subtotal for i in items), Decimal("0"))
    unidades = items.aggregate(t=Sum("cantidad"))["t"] or 0
    cobrado = Pago.objects.filter(anulada_el__isnull=True, fecha__gte=desde, fecha__lte=hasta) \
                          .aggregate(t=Sum("monto"))["t"] or Decimal("0")
    comprado = Compra.objects.filter(anulada_el__isnull=True, fecha__gte=desde, fecha__lte=hasta) \
                             .aggregate(t=Sum("total"))["t"] or Decimal("0")
    lista = cc.deudores()
    bajos = [p for p in Producto.objects.activos().filter(stock_de__isnull=True, stock_minimo__gt=0) if p.stock_bajo]
    bidones = Producto.objects.filter(variantes__isnull=False).distinct().aggregate(t=Sum("stock"))["t"] or 0

    lineas = [f"San Esteban · Resumen del {desde:%d/%m} al {hasta:%d/%m}", "",
              f"Vendido: {pesos(vendido)} ({unidades} bidones)",
              f"Cobrado: {pesos(cobrado)}",
              f"Comprado: {pesos(comprado)}",
              f"Bidones en stock: {bidones}", ""]
    if lista:
        lineas.append(f"Deuda total: {pesos(sum(d['deuda'] for d in lista))}. Los que más deben:")
        for d in lista[:5]:
            extra = " (pasó su límite)" if d["excedido"] else ""
            lineas.append(f"• {d['cliente'].nombre}: {pesos(d['deuda'])}{extra}")
    else:
        lineas.append("Nadie debe nada.")
    if bajos:
        lineas += ["", "Stock bajo: " + ", ".join(f"{p.nombre} ({p.stock})" for p in bajos)]
    return {"desde": desde, "hasta": hasta, "vendido": vendido, "cobrado": cobrado, "comprado": comprado,
            "deudores": lista, "stock_bajo": bajos, "texto": "\n".join(lineas)}
