"""
MODELO (la "M" de MVC).
Cada clase es una tabla de la base de datos y cada atributo una columna.
Django genera el SQL solo: `python manage.py makemigrations` + `migrate`.
"""
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F
from django.utils import timezone

# Validadores reutilizables (Django los aplica en los formularios y en full_clean()).
PRECIO_POSITIVO = MinValueValidator(Decimal("0.01"), "El importe tiene que ser mayor a 0.")
TELEFONO = RegexValidator(r"^[0-9+()\-\s]*$", "Solo números, espacios, +, - y paréntesis.")


class StockInsuficiente(Exception):
    """Se lanza cuando se intenta sacar más stock del que hay. Al lanzarse dentro de
    transaction.atomic(), Django deshace todo lo que se había guardado."""

    def __init__(self, producto, pedido):
        self.producto, self.pedido = producto, pedido
        super().__init__(f"No hay stock suficiente de {producto.nombre}: "
                         f"se necesitan {pedido} y quedan {producto.stock}.")


class BajaLogicaQuerySet(models.QuerySet):
    def activos(self):
        return self.filter(activo=True)

    def dados_de_baja(self):
        return self.filter(activo=False)


class BajaLogica(models.Model):
    """Modelo ABSTRACTO (no crea tabla): agrega a otros modelos los campos de baja lógica.
    Dar de baja NO borra la fila: la marca como inactiva, con quién, cuándo y por qué.
    Así se conserva el historial (ventas viejas siguen mostrando a su cliente) y se puede
    reactivar. Nada del negocio se borra de la base."""
    activo = models.BooleanField(default=True, editable=False)
    fecha_baja = models.DateTimeField("Fecha de baja", null=True, blank=True, editable=False)
    baja_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                 editable=False, related_name="+")
    motivo_baja = models.CharField("Motivo de la baja", max_length=200, blank=True, editable=False)

    objects = BajaLogicaQuerySet.as_manager()

    class Meta:
        abstract = True

    def dar_de_baja(self, usuario, motivo):
        self.activo, self.fecha_baja, self.baja_por, self.motivo_baja = False, timezone.now(), usuario, motivo
        self.save(update_fields=["activo", "fecha_baja", "baja_por", "motivo_baja"])

    def reactivar(self):
        self.activo, self.fecha_baja, self.baja_por, self.motivo_baja = True, None, None, ""
        self.save(update_fields=["activo", "fecha_baja", "baja_por", "motivo_baja"])


class Cliente(BajaLogica):
    TIPOS = [("LUBRICENTRO", "Lubricentro"), ("COMERCIO", "Comercio"), ("OTRO", "Otro")]

    nombre = models.CharField(max_length=80, unique=True)
    tipo = models.CharField(max_length=15, choices=TIPOS, default="LUBRICENTRO")
    telefono = models.CharField("Teléfono", max_length=30, blank=True,  # blank=True -> opcional
                                validators=[TELEFONO])
    direccion = models.CharField("Dirección", max_length=120, blank=True)
    email = models.EmailField(blank=True)
    # Cupo de deuda: si una venta fiada lo supera, el sistema la frena (o pide autorización).
    limite_credito = models.DecimalField("Límite de crédito", max_digits=12, decimal_places=2, default=0,
                                         validators=[MinValueValidator(0)],
                                         help_text="Deuda máxima permitida. 0 = sin límite.")

    class Meta(BajaLogica.Meta):
        abstract = False
        ordering = ["nombre"]
        permissions = [("gestionar_credito", "Puede definir límites de crédito y autorizar excesos")]

    def precio_de(self, producto):
        """Precio que se le cobra a este cliente: el especial si tiene, si no el de lista."""
        especial = next((p.precio for p in self.precios.all() if p.producto_id == producto.pk), None)
        return especial or producto.precio_venta

    def __str__(self):
        # Así se muestra el cliente en listas desplegables, admin, etc.
        return self.nombre


class Proveedor(BajaLogica):
    nombre = models.CharField(max_length=80, unique=True)
    telefono = models.CharField("Teléfono", max_length=30, blank=True, validators=[TELEFONO])
    observaciones = models.CharField(max_length=200, blank=True)

    class Meta(BajaLogica.Meta):
        abstract = False
        ordering = ["nombre"]
        verbose_name_plural = "proveedores"

    def __str__(self):
        return self.nombre


class Producto(BajaLogica):
    nombre = models.CharField(max_length=80, unique=True)
    codigo = models.CharField("Código", max_length=10, blank=True, help_text="Ej.: bc, ba")
    capacidad = models.CharField(max_length=20, blank=True, help_text="Ej.: 5 L, 250 ml")
    # Si no tiene precio de venta es algo que solo se compra (envase vacío, insumo).
    precio_venta = models.DecimalField("Precio de venta", max_digits=10, decimal_places=2,
                                       null=True, blank=True, validators=[PRECIO_POSITIVO],
                                       help_text="Vacío = no se vende")
    # PositiveIntegerField: además de validar en el formulario, la base de datos tiene
    # una restricción CHECK (stock >= 0). Nunca puede quedar negativo, ni por error.
    stock = models.PositiveIntegerField(default=0)
    stock_minimo = models.PositiveIntegerField("Stock mínimo", default=0,
                                               help_text="Avisa en el panel al llegar a este número (0 = sin aviso)")
    # El bidón color y el bidón de agua no tienen stock propio: descuentan del "Bidón 5 L".
    stock_de = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True,
                                 related_name="variantes", verbose_name="Toma el stock de",
                                 help_text="Para productos que salen del stock de otro (bc y ba del bidón 5 L)")

    class Meta(BajaLogica.Meta):
        abstract = False
        ordering = ["nombre"]

    @property
    def se_vende(self):
        return self.precio_venta is not None

    @property
    def producto_stock(self):
        """El producto que realmente tiene el stock (él mismo o el del que depende)."""
        return self.stock_de or self

    @property
    def stock_disponible(self):
        return self.producto_stock.stock

    @property
    def stock_bajo(self):
        return self.stock_de is None and self.stock_minimo > 0 and self.stock <= self.stock_minimo

    def mover_stock(self, cantidad, tipo, *, usuario=None, detalle="", venta=None, compra=None, fecha=None):
        """Suma (o resta, si cantidad es negativa) stock en el producto que lo lleva,
        y deja anotado el movimiento en el historial (MovimientoStock).

        F("stock") hace la cuenta en la base de datos: UPDATE ... SET stock = stock + n.
        Para restar, el UPDATE lleva la condición "WHERE stock >= n": si dos ventas llegan
        al mismo tiempo, la base de datos atiende una por vez y la segunda no encuentra
        stock suficiente, en vez de dejarlo negativo. Si no alcanza -> StockInsuficiente.

        Es el ÚNICO lugar del sistema que cambia el stock: así cada cambio queda registrado."""
        destino = self.producto_stock
        if cantidad == 0:
            return
        filas = Producto.objects.filter(pk=destino.pk)
        if cantidad < 0:
            filas = filas.filter(stock__gte=-cantidad)
        if not filas.update(stock=F("stock") + cantidad):
            destino.refresh_from_db(fields=["stock"])
            raise StockInsuficiente(destino, -cantidad)
        destino.refresh_from_db(fields=["stock"])
        MovimientoStock.objects.create(
            producto=destino, cantidad=cantidad, stock_resultante=destino.stock, tipo=tipo,
            usuario=usuario, detalle=detalle, venta=venta, compra=compra, fecha=fecha or timezone.now())

    def __str__(self):
        return f"{self.nombre} ({self.codigo})" if self.codigo else self.nombre


class Compra(models.Model):
    """Compra a un proveedor: suma stock. Se guarda el total pagado tal como figura
    en la factura (precio unitario = total / cantidad)."""
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT, related_name="compras")
    fecha = models.DateField(default=timezone.localdate)
    # Solo se compran productos con stock propio (no el bc/ba, que salen del bidón 5 L).
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name="compras",
                                 limit_choices_to={"stock_de__isnull": True})
    cantidad = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    total = models.DecimalField("Total pagado", max_digits=12, decimal_places=2, validators=[PRECIO_POSITIVO])
    # Igual que las ventas: una compra no se borra, se anula (y se descuenta su stock).
    anulada_el = models.DateTimeField("Anulada el", null=True, blank=True, editable=False)
    anulada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                    blank=True, editable=False, related_name="compras_anuladas")
    motivo_anulacion = models.CharField("Motivo de la anulación", max_length=200, blank=True, editable=False)

    class Meta:
        ordering = ["-fecha", "-id"]

    @property
    def anulada(self):
        return self.anulada_el is not None

    @property
    def precio_unitario(self):
        return (self.total / self.cantidad).quantize(Decimal("0.01"))

    def __str__(self):
        return f"{self.fecha:%d/%m/%Y} - {self.cantidad} x {self.producto.nombre}"


class Venta(models.Model):
    """Entrega de bidones a un cliente. Lo que se cobra se registra aparte, como Pago:
    el estado (pendiente, parcial, pagada) NO se guarda, se calcula (ver cuenta_corriente.py)."""
    fecha = models.DateTimeField("Fecha de entrega", default=timezone.now)
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name="ventas")
    vendedor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                 null=True, editable=False)
    # Anular NO borra la venta: queda marcada, con quién, cuándo y por qué.
    anulada_el = models.DateTimeField("Anulada el", null=True, blank=True, editable=False)
    anulada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                    blank=True, editable=False, related_name="ventas_anuladas")
    motivo_anulacion = models.CharField("Motivo de la anulación", max_length=200, blank=True, editable=False)

    class Meta:
        ordering = ["-fecha", "-id"]
        # Permiso propio (además de add/change/delete/view que Django crea solo).
        # "delete_venta" se usa para ANULAR (ya no se borra nada).
        permissions = [("ver_reportes", "Puede ver los reportes")]

    @property
    def anulada(self):
        return self.anulada_el is not None

    @property
    def total(self):
        return sum((item.subtotal for item in self.items.all()), Decimal("0"))

    @property
    def unidades(self):
        return sum(item.cantidad for item in self.items.all())

    def devolver_stock(self, usuario=None):
        for item in self.items.select_related("producto__stock_de"):
            item.producto.mover_stock(item.cantidad, MovimientoStock.ANULACION, usuario=usuario, venta=self,
                                      detalle=f"Anulación venta #{self.pk}: {item.cantidad} {item.producto.nombre}")

    def __str__(self):
        return f"Venta #{self.pk} - {self.cliente} - {timezone.localtime(self.fecha):%d/%m/%Y}"


class VentaItem(models.Model):
    """Cada renglón de la venta. Guarda el precio acordado: cada cliente puede tener
    su precio y un aumento posterior no cambia las ventas viejas."""
    venta = models.ForeignKey(Venta, on_delete=models.CASCADE, related_name="items")
    # PROTECT: no deja borrar un producto que ya se vendió (se perdería el historial).
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name="vendidos")
    cantidad = models.PositiveIntegerField(default=1, validators=[MinValueValidator(1)])
    precio_unitario = models.DecimalField(max_digits=10, decimal_places=2, validators=[PRECIO_POSITIVO])

    @property
    def subtotal(self):
        return self.precio_unitario * self.cantidad

    def __str__(self):
        return f"{self.cantidad} x {self.producto.nombre}"


class PrecioCliente(models.Model):
    """Precio especial de un producto para un cliente (en el Excel, Mema pagaba $ 1.500 el bidón).
    Es configuración: se edita, nunca se borra. Precio vacío = vuelve al precio de lista.
    Las ventas viejas no cambian: cada renglón guarda el precio con el que se vendió."""
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name="precios")
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name="+")
    precio = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, validators=[PRECIO_POSITIVO],
                                 help_text="Vacío = precio de lista")
    actualizado_el = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "precio por cliente"
        verbose_name_plural = "precios por cliente"
        constraints = [models.UniqueConstraint(fields=["cliente", "producto"], name="un_precio_por_cliente_y_producto")]

    def __str__(self):
        return f"{self.cliente} - {self.producto.nombre}: {self.precio or 'lista'}"


class Pago(models.Model):
    """Plata que entrega un cliente. Puede cubrir una venta entera, una parte, o varias.
    Cómo se reparte entre sus ventas se CALCULA (primero la venta indicada, si hay; el resto,
    de la más vieja a la más nueva), así nunca queda un saldo guardado que no coincida.
    Lo que sobra queda a favor del cliente. Un pago no se borra: se anula."""
    EFECTIVO, TRANSFERENCIA, OTRO = "EFECTIVO", "TRANSFERENCIA", "OTRO"
    MEDIOS = [(EFECTIVO, "Efectivo"), (TRANSFERENCIA, "Transferencia"), (OTRO, "Otro")]

    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name="pagos")
    fecha = models.DateField(default=timezone.localdate)
    monto = models.DecimalField(max_digits=12, decimal_places=2, validators=[PRECIO_POSITIVO])
    medio = models.CharField("Medio de pago", max_length=15, choices=MEDIOS, default=EFECTIVO)
    venta = models.ForeignKey(Venta, on_delete=models.PROTECT, null=True, blank=True, related_name="pagos",
                              verbose_name="Aplicar primero a",
                              help_text="Opcional. Si no se elige, cubre las ventas más viejas.")
    observacion = models.CharField("Observación", max_length=200, blank=True)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                       blank=True, editable=False, related_name="pagos_registrados")
    registrado_el = models.DateTimeField(default=timezone.now, editable=False)
    anulada_el = models.DateTimeField("Anulado el", null=True, blank=True, editable=False)
    anulada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                    blank=True, editable=False, related_name="pagos_anulados")
    motivo_anulacion = models.CharField("Motivo de la anulación", max_length=200, blank=True, editable=False)

    class Meta:
        ordering = ["-fecha", "-id"]
        constraints = [models.CheckConstraint(condition=models.Q(monto__gt=0), name="pago_monto_positivo")]

    @property
    def anulada(self):
        return self.anulada_el is not None

    def __str__(self):
        return f"Pago de {self.cliente} - {self.fecha:%d/%m/%Y} - $ {self.monto}"


class Auditoria(models.Model):
    """Registro de quién hizo qué, cuándo y desde dónde. Solo se agrega: no se edita ni se
    borra (en PostgreSQL el usuario de la app ni siquiera tiene UPDATE sobre esta tabla)."""
    fecha = models.DateTimeField(default=timezone.now, db_index=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                related_name="auditoria")
    accion = models.CharField("Acción", max_length=30, db_index=True)
    detalle = models.CharField(max_length=255, blank=True)
    ip = models.GenericIPAddressField("IP", null=True, blank=True)

    class Meta:
        ordering = ["-fecha", "-id"]
        verbose_name = "registro de auditoría"
        verbose_name_plural = "auditoría"
        default_permissions = ("view",)  # nadie puede agregar, cambiar ni borrar a mano

    def __str__(self):
        return f"{timezone.localtime(self.fecha):%d/%m/%Y %H:%M} {self.usuario or '-'} {self.accion}"


class MovimientoStock(models.Model):
    """Historial de stock (en contabilidad se llama "kardex"): cada suma o resta queda
    anotada con su motivo, quién la hizo y cuánto quedó. Nunca se edita ni se borra.
    La suma de todos los movimientos de un producto tiene que dar su stock actual."""
    INICIAL, COMPRA, VENTA, ANULACION = "INICIAL", "COMPRA", "VENTA", "ANULACION"
    EDICION_COMPRA, ANULACION_COMPRA, AJUSTE = "EDICION_COMPRA", "ANULACION_COMPRA", "AJUSTE"
    TIPOS = [
        (INICIAL, "Stock inicial"), (COMPRA, "Compra"), (VENTA, "Venta"),
        (ANULACION, "Anulación de venta"), (EDICION_COMPRA, "Corrección de compra"),
        (ANULACION_COMPRA, "Anulación de compra"), (AJUSTE, "Ajuste manual"),
    ]

    fecha = models.DateTimeField(default=timezone.now)
    # Siempre el producto que lleva el stock (el bidón 5 L, aunque se haya vendido un bc).
    producto = models.ForeignKey(Producto, on_delete=models.PROTECT, related_name="movimientos")
    tipo = models.CharField(max_length=20, choices=TIPOS)
    cantidad = models.IntegerField(help_text="Positivo suma, negativo resta")
    stock_resultante = models.PositiveIntegerField("Stock después")
    detalle = models.CharField(max_length=200, blank=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    # Enlaces al origen. SET_NULL: si se borra una compra, el movimiento queda con su detalle.
    venta = models.ForeignKey(Venta, on_delete=models.SET_NULL, null=True, blank=True, related_name="movimientos")
    compra = models.ForeignKey(Compra, on_delete=models.SET_NULL, null=True, blank=True, related_name="movimientos")

    class Meta:
        ordering = ["-fecha", "-id"]
        verbose_name = "movimiento de stock"
        verbose_name_plural = "movimientos de stock"

    def __str__(self):
        return f"{self.fecha:%d/%m/%Y} {self.get_tipo_display()} {self.cantidad:+d} {self.producto.nombre}"
