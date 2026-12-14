"""
Comando: `python manage.py verificar_stock`
Control de integridad: para cada producto con stock propio, la suma de todos sus
movimientos del historial tiene que dar exactamente su stock actual.
Si no da, alguien cambió el stock por fuera de la app (por ejemplo, a mano en DBeaver).
"""
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Sum

from taller.models import Producto


class Command(BaseCommand):
    """Controla que el stock de cada producto coincida con su historial."""
    help = "Verifica que el historial de movimientos coincida con el stock de cada producto."

    def handle(self, *args, **options):
        """Compara stock e historial y avisa las diferencias."""
        errores = 0
        for p in Producto.objects.filter(stock_de__isnull=True):
            suma = p.movimientos.aggregate(t=Sum("cantidad"))["t"] or 0
            if suma == p.stock:
                self.stdout.write(f"OK     {p.nombre}: stock {p.stock}")
            else:
                errores += 1
                self.stdout.write(self.style.ERROR(
                    f"ERROR  {p.nombre}: stock {p.stock}, pero los movimientos suman {suma} "
                    f"(diferencia {p.stock - suma:+d})"))
        if errores:
            # CommandError termina con código de error: GitHub Actions lo marca en rojo.
            raise CommandError(f"{errores} producto(s) con diferencias.")
        else:
            self.stdout.write(self.style.SUCCESS("Todo el stock coincide con su historial."))
