"""Reportes del dueño: totales generales y mes a mes."""
from datetime import date
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone
from django.views.generic import TemplateView

from ..models import Compra, Pago
from ..servicios import cuenta_corriente as cc
from ..servicios.formato import plata
from .base import SUBTOTAL, AccesoMixin, vigentes


def pagos_vigentes():
    """Pagos que no están anulados."""
    return Pago.objects.filter(anulada_el__isnull=True)


def totales_mes(anio, mes):
    """Lo entregado (por fecha de entrega), lo cobrado (por fecha de pago) y lo comprado en un mes."""
    vendido = vigentes().filter(venta__fecha__year=anio, venta__fecha__month=mes)
    return {
        "vendido": plata(vendido.aggregate(t=Sum(SUBTOTAL))["t"]),
        "unidades": vendido.aggregate(t=Sum("cantidad"))["t"] or 0,
        "cobrado": plata(pagos_vigentes().filter(fecha__year=anio, fecha__month=mes).aggregate(t=Sum("monto"))["t"]),
        "comprado": plata(Compra.objects.filter(fecha__year=anio, fecha__month=mes, anulada_el__isnull=True)
                          .aggregate(t=Sum("total"))["t"]),
    }


class ReportesView(AccesoMixin, TemplateView):
    """Reportes para el Dueño: entregado, cobrado, deuda y caja."""
    template_name = "taller/reportes/reportes.html"
    permission_required = "taller.ver_reportes"

    def get_context_data(self, **kwargs):
        """Calcula los totales históricos, los del mes elegido y los de los últimos meses."""
        ctx = super().get_context_data(**kwargs)
        hoy = timezone.localdate()
        # ?mes=2026-08  (si no viene, el mes actual)
        try:
            anio, mes = map(int, self.request.GET.get("mes", "").split("-"))
            date(anio, mes, 1)
        except ValueError:
            anio, mes = hoy.year, hoy.month

        del_mes = vigentes().filter(venta__fecha__year=anio, venta__fecha__month=mes)

        # Totales históricos (todo el período), como la hoja INGRESO del Excel.
        todo = vigentes()
        entregado = plata(todo.aggregate(t=Sum(SUBTOTAL))["t"])
        cobrado = plata(pagos_vigentes().aggregate(t=Sum("monto"))["t"])
        cuentas = cc.calcular_cuentas().values()
        deuda = plata(sum((c.deuda for c in cuentas), Decimal("0")))
        a_favor = plata(sum((c.a_favor for c in cuentas), Decimal("0")))
        comprado = plata(Compra.objects.filter(anulada_el__isnull=True).aggregate(t=Sum("total"))["t"])

        # Últimos 12 meses (desde el primer movimiento): vendido vs comprado, para el gráfico.
        historico, a, m = [], anio, mes
        for _ in range(12):
            t = totales_mes(a, m)
            historico.append({"etiqueta": f"{m:02d}/{str(a)[2:]}", **t})
            a, m = (a, m - 1) if m > 1 else (a - 1, 12)
        historico.reverse()
        while len(historico) > 1 and not (historico[0]["vendido"] or historico[0]["comprado"]):
            historico.pop(0)  # saca los meses vacíos anteriores al primer movimiento
        tope = max([max(h["vendido"], h["comprado"]) for h in historico] + [Decimal("1")])
        for h in historico:
            h["pct_vendido"] = round(h["vendido"] / tope * 100)
            h["pct_comprado"] = round(h["comprado"] / tope * 100)

        ctx.update(
            mes_valor=f"{anio}-{mes:02d}", mes=totales_mes(anio, mes),
            por_producto=del_mes.values("producto__nombre").annotate(cant=Sum("cantidad"), total=Sum(SUBTOTAL)).order_by("-cant"),
            por_cliente=del_mes.values("venta__cliente__nombre").annotate(cant=Sum("cantidad"), total=Sum(SUBTOTAL)).order_by("-cant"),
            entregado=entregado, cobrado=cobrado, deuda=deuda, a_favor=a_favor, comprado=comprado,
            caja=cobrado - comprado, historico=historico,
        )
        return ctx
