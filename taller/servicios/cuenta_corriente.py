"""
Cuenta corriente de los clientes: cuánto debe cada uno y en qué estado está cada venta.

Nada de esto se guarda en la base: se CALCULA a partir de las ventas y los pagos vigentes
(los anulados no cuentan). Así nunca puede quedar un saldo guardado que no coincida con
los movimientos, y anular una venta o un pago corrige todo solo.

Cómo se reparte la plata (lo mismo que haría el dueño con el cuaderno):
  1. Un pago dirigido a una venta ("Aplicar primero a") cubre esa venta.
  2. Lo que no se usó, y los pagos sin venta, cubren las ventas más viejas primero (FIFO).
  3. Si sobra plata, queda a favor del cliente y cubre sus próximas ventas.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from django.db.models import DecimalField, ExpressionWrapper, F, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce

from ..models import Cliente, Pago, Venta, VentaItem

CERO = Decimal("0.00")
PENDIENTE, PARCIAL, PAGADA, ANULADA = "PENDIENTE", "PARCIAL", "PAGADA", "ANULADA"
ESTADOS = {PENDIENTE: "Pendiente", PARCIAL: "Pago parcial", PAGADA: "Pagada", ANULADA: "Anulada"}

IMPORTE = DecimalField(max_digits=14, decimal_places=2)
SUBTOTAL = ExpressionWrapper(F("cantidad") * F("precio_unitario"), output_field=IMPORTE)
SUBTOTAL_ITEMS = ExpressionWrapper(F("items__cantidad") * F("items__precio_unitario"), output_field=IMPORTE)


@dataclass
class EstadoVenta:
    """Total, pagado y estado de una venta."""
    total: Decimal
    pagado: Decimal = CERO

    @property
    def saldo(self):
        """Lo que falta pagar."""
        return self.total - self.pagado

    @property
    def estado(self):
        """PENDIENTE, PARCIAL o PAGADA según lo pagado."""
        if self.pagado >= self.total:
            return PAGADA
        return PARCIAL if self.pagado > 0 else PENDIENTE


@dataclass
class Cuenta:
    """Totales de la cuenta de un cliente: ventas, pagos y saldo."""
    ventas: dict = field(default_factory=dict)  # venta_id -> EstadoVenta
    total_ventas: Decimal = CERO
    total_pagos: Decimal = CERO

    @property
    def saldo(self):
        """Positivo: lo que debe. Negativo: lo que tiene a favor."""
        return self.total_ventas - self.total_pagos

    @property
    def deuda(self):
        """Lo que debe el cliente (0 si no debe)."""
        return max(self.saldo, CERO)

    @property
    def a_favor(self):
        """Lo que el cliente tiene a favor (0 si no tiene)."""
        return max(-self.saldo, CERO)


def calcular_cuentas(cliente_ids=None):
    """Devuelve {cliente_id: Cuenta}. Con cliente_ids=None calcula todos los clientes.
    Hace dos consultas en total, sin importar cuántos clientes o ventas haya."""
    ventas = (Venta.objects.filter(anulada_el__isnull=True)
              .annotate(importe=Coalesce(Sum(SUBTOTAL_ITEMS), Value(CERO), output_field=IMPORTE))
              .order_by("fecha", "id").values("id", "cliente_id", "importe"))
    pagos = Pago.objects.filter(anulada_el__isnull=True).order_by("fecha", "id").values(
        "cliente_id", "monto", "venta_id")
    if cliente_ids is not None:
        ventas, pagos = ventas.filter(cliente_id__in=cliente_ids), pagos.filter(cliente_id__in=cliente_ids)

    cuentas = defaultdict(Cuenta)
    for v in ventas:
        cuenta = cuentas[v["cliente_id"]]
        cuenta.ventas[v["id"]] = EstadoVenta(total=v["importe"])  # dict mantiene el orden (más vieja primero)
        cuenta.total_ventas += v["importe"]

    libre = defaultdict(lambda: CERO)  # plata sin destino fijo, por cliente
    for p in pagos:
        cuenta = cuentas[p["cliente_id"]]
        cuenta.total_pagos += p["monto"]
        monto = p["monto"]
        destino = cuenta.ventas.get(p["venta_id"])  # None si no eligió venta o si esa venta se anuló
        if destino:
            aplicado = min(monto, max(destino.saldo, CERO))
            destino.pagado += aplicado
            monto -= aplicado
        libre[p["cliente_id"]] += monto

    for cliente_id, disponible in libre.items():
        for estado in cuentas[cliente_id].ventas.values():
            if disponible <= 0:
                break
            aplicado = min(disponible, max(estado.saldo, CERO))
            estado.pagado += aplicado
            disponible -= aplicado
    return cuentas


def cuenta_de(cliente):
    """Devuelve la cuenta de un cliente."""
    return calcular_cuentas([cliente.pk]).get(cliente.pk, Cuenta())


def con_estado(ventas):
    """Agrega a cada venta de la lista: .pagado, .saldo, .estado y .estado_texto."""
    ventas = list(ventas)
    cuentas = calcular_cuentas({v.cliente_id for v in ventas})
    for v in ventas:
        if v.anulada:
            v.pagado, v.saldo, v.estado = CERO, CERO, ANULADA
        else:
            e = cuentas[v.cliente_id].ventas.get(v.pk, EstadoVenta(total=CERO))
            v.pagado, v.saldo, v.estado = e.pagado, e.saldo, e.estado
        v.estado_texto = ESTADOS[v.estado]
    return ventas


def ids_por_estado(*estados):
    """Ids de las ventas vigentes que están en alguno de esos estados (para filtrar listados)."""
    return [vid for cuenta in calcular_cuentas().values()
            for vid, e in cuenta.ventas.items() if e.estado in estados]


def anotar_saldos(clientes):
    """Agrega a un queryset de clientes: entregado, cobrado y saldo, calculados por la base.
    Se usan subconsultas (y no Sum directo) porque sumar ventas y pagos en la misma consulta
    multiplicaría las filas y daría totales inflados."""
    entregado = (VentaItem.objects.filter(venta__cliente=OuterRef("pk"), venta__anulada_el__isnull=True)
                 .values("venta__cliente").annotate(t=Sum(SUBTOTAL)).values("t"))
    cobrado = (Pago.objects.filter(cliente=OuterRef("pk"), anulada_el__isnull=True)
               .values("cliente").annotate(t=Sum("monto")).values("t"))
    return clientes.annotate(
        entregado=Coalesce(Subquery(entregado, output_field=IMPORTE), Value(CERO), output_field=IMPORTE),
        cobrado=Coalesce(Subquery(cobrado, output_field=IMPORTE), Value(CERO), output_field=IMPORTE),
    ).annotate(saldo=ExpressionWrapper(F("entregado") - F("cobrado"), output_field=IMPORTE))


def deudores():
    """Clientes que deben, de mayor a menor: cuánto, desde cuándo, cuántas entregas sin cubrir
    y si pasaron su límite de crédito."""
    cuentas = {cid: c for cid, c in calcular_cuentas().items() if c.deuda > 0}
    pendientes = {vid: cid for cid, c in cuentas.items() for vid, e in c.ventas.items() if e.saldo > 0}
    fechas = dict(Venta.objects.filter(pk__in=pendientes).values_list("pk", "fecha"))
    clientes = Cliente.objects.in_bulk(cuentas)
    lista = []
    for cid, cuenta in cuentas.items():
        mias = [fechas[vid] for vid, c in pendientes.items() if c == cid]
        cliente = clientes[cid]
        lista.append({"cliente": cliente, "deuda": cuenta.deuda, "desde": min(mias) if mias else None,
                      "entregas": len(mias),
                      "excedido": bool(cliente.limite_credito) and cuenta.deuda > cliente.limite_credito})
    return sorted(lista, key=lambda d: -d["deuda"])


# Tramos de antigüedad de la deuda: (clave, título, desde el día, hasta el día).
TRAMOS = [("0-30", "Hasta 30 días", 0, 30), ("31-60", "31 a 60 días", 31, 60), ("60+", "Más de 60 días", 61, None)]


def tramo_de(dias):
    """Clave del tramo al que pertenece una deuda de `dias` días."""
    for clave, _, desde, hasta in TRAMOS:
        if dias >= desde and (hasta is None or dias <= hasta):
            return clave
    return TRAMOS[0][0]


def a_cobrar(hoy=None):
    """Quién debe y desde hace cuánto, para saber a quién cobrar primero.

    Por cliente: deuda total, cuánto de esa deuda tiene hasta 30 días, de 31 a 60 y más de 60
    (según la fecha de cada entrega que falta pagar) y los días de la entrega más vieja.
    Ordenado de la deuda más vieja a la más nueva. También devuelve el total por tramo."""
    from django.utils import timezone
    hoy = hoy or timezone.localdate()
    cuentas = {cid: c for cid, c in calcular_cuentas().items() if c.deuda > 0}
    saldos = {vid: (cid, e.saldo) for cid, c in cuentas.items() for vid, e in c.ventas.items() if e.saldo > 0}
    fechas = dict(Venta.objects.filter(pk__in=saldos).values_list("pk", "fecha"))
    clientes = Cliente.objects.in_bulk(cuentas)
    filas = {cid: {"cliente": clientes[cid], "deuda": c.deuda, "dias": 0, "desde": None,
                   "tramos": {clave: CERO for clave, *_ in TRAMOS}} for cid, c in cuentas.items()}
    totales = {clave: CERO for clave, *_ in TRAMOS}
    for vid, (cid, saldo) in saldos.items():
        fecha = timezone.localtime(fechas[vid]).date()
        dias = (hoy - fecha).days
        clave = tramo_de(dias)
        fila = filas[cid]
        fila["tramos"][clave] += saldo
        totales[clave] += saldo
        if dias >= fila["dias"]:
            fila["dias"], fila["desde"] = dias, fecha
    for fila in filas.values():
        cliente = fila["cliente"]
        fila["excedido"] = bool(cliente.limite_credito) and fila["deuda"] > cliente.limite_credito
    lista = sorted(filas.values(), key=lambda f: (-f["dias"], -f["deuda"]))
    return lista, totales
