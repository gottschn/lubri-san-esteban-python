"""Panel de inicio: stock, deudores, ventas del mes y resumen semanal."""

from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Sum
from django.utils import timezone
from django.views.generic import TemplateView

from ..models import Producto, Venta
from ..servicios import cuenta_corriente as cc
from ..servicios import whatsapp
from ..servicios.formato import plata
from ..servicios.resumen import armar_resumen
from .base import SUBTOTAL, vigentes


class InicioView(LoginRequiredMixin, TemplateView):
    """Panel de inicio con los números del día y avisos."""
    template_name = "taller/panel/inicio.html"

    def get_context_data(self, **kwargs):
        """Calcula stock, deuda, ventas del mes, deudores y stock bajo."""
        ctx = super().get_context_data(**kwargs)
        hoy = timezone.localdate()
        del_mes = vigentes().filter(venta__fecha__year=hoy.year, venta__fecha__month=hoy.month)
        lista = cc.deudores()
        ctx.update(
            # Stock de los productos de los que salen otros (el bidón 5 L).
            stock_bidones=Producto.objects.filter(variantes__isnull=False).distinct()
                                          .aggregate(t=Sum("stock"))["t"] or 0,
            deuda_total=plata(sum(d["deuda"] for d in lista)),
            vendido_mes=plata(del_mes.aggregate(t=Sum(SUBTOTAL))["t"]),
            unidades_mes=del_mes.aggregate(t=Sum("cantidad"))["t"] or 0,
            deudores=lista,
            resumen_whatsapp=(whatsapp.link(armar_resumen()["texto"])
                              if self.request.user.has_perm("taller.ver_reportes") else ""),
            stock_bajo=[p for p in Producto.objects.filter(stock_de__isnull=True, stock_minimo__gt=0) if p.stock_bajo],
            ultimas_ventas=cc.con_estado(Venta.objects.filter(anulada_el__isnull=True).select_related("cliente")
                                         .prefetch_related("items__producto")[:6]),
        )
        return ctx
