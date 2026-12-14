"""
Comando propio: `python manage.py cargar_demo`
Crea los roles, dos usuarios de prueba y carga los DATOS REALES del Excel
(clientes, proveedores, compras, entregas y pagos), que están en datos_excel.py.
  dueno    / dueno1234     -> rol Dueño
  empleado / empleado1234  -> rol Empleado
El ADMINISTRADOR no se crea acá: solo desde la base, con `python manage.py createsuperuser`.
Si la base ya tiene ventas, no vuelve a cargar los datos (no duplica).
Con --sin-usuarios carga solo los datos (lo usa el programa de escritorio en el primer inicio:
ahí los usuarios los crea el administrador, no hay contraseñas de prueba).
"""
from datetime import date, datetime, time
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from taller.models import Cliente, Compra, MovimientoStock, Pago, PrecioCliente, Producto, Proveedor, Venta, VentaItem
from taller.servicios.formato import pesos

from . import datos_excel as datos


class Command(BaseCommand):
    """Carga roles, usuarios de prueba y los datos de la planilla Excel."""
    help = "Carga roles, usuarios y los datos reales del Excel."

    def add_arguments(self, parser):
        """Opción --sin-usuarios."""
        parser.add_argument("--sin-usuarios", action="store_true",
                            help="No crear los usuarios de prueba dueno y empleado.")

    def handle(self, *args, **options):
        """Ejecuta la carga completa."""
        call_command("crear_roles", stdout=self.stdout)
        if not options["sin_usuarios"]:
            self.crear_usuarios()
        if Venta.objects.exists():
            self.stdout.write("La base ya tiene ventas: no se cargan los datos de nuevo.")
            return
        with transaction.atomic():
            self.cargar_datos()
        self.resumen()

    def crear_usuarios(self):
        """Crea los usuarios de prueba dueno y empleado con su rol."""
        for usuario, clave, rol in [("dueno", "dueno1234", "Dueño"), ("empleado", "empleado1234", "Empleado")]:
            if not User.objects.filter(username=usuario).exists():
                u = User.objects.create_user(usuario, password=clave)
                u.groups.add(Group.objects.get(name=rol))
        self.stdout.write("Usuarios: dueno/dueno1234 · empleado/empleado1234 "
                          "(el administrador se crea con: python manage.py createsuperuser)")

    def cargar_datos(self):
        """Carga productos, clientes, proveedores, compras, ventas y pagos del Excel."""
        # Productos: el bidón 5 L tiene el stock; bc y ba salen de él.
        bidon = Producto.objects.create(nombre="Bidón 5 L", capacidad="5 L", stock_minimo=100)
        primera_fecha = min(date.fromisoformat(v[1]) for v in datos.VENTAS)
        bidon.mover_stock(datos.STOCK_INICIAL_BIDONES, MovimientoStock.INICIAL,
                          detalle="Stock inicial de la planilla (hoja STOCK BIDONES)",
                          fecha=timezone.make_aware(datetime.combine(primera_fecha, time(8))))
        por_codigo = {
            "bc": Producto.objects.create(nombre="Bidón color", codigo="bc", capacidad="5 L",
                                          precio_venta=Decimal("2000"), stock_de=bidon),
            "ba": Producto.objects.create(nombre="Bidón de agua", codigo="ba", capacidad="5 L",
                                          precio_venta=Decimal("1800"), stock_de=bidon),
        }
        # El resto de lo comprado (botellas, potes, insumos) se crea a medida que aparece.
        productos = {"Bidón 5 L": bidon}
        for nombre in sorted({c[1] for c in datos.COMPRAS} - {"Bidón 5 L"}):
            capacidad = " ".join(nombre.split()[-2:])
            productos[nombre] = Producto.objects.create(nombre=nombre, capacidad=capacidad)

        clientes = {n: Cliente.objects.create(nombre=n, tipo=t) for n, t in datos.CLIENTES}
        proveedores = {n: Proveedor.objects.create(nombre=n) for n in datos.PROVEEDORES}

        # Compras y ventas se procesan juntas, EN ORDEN DE FECHA, para que el historial de stock
        # muestre el saldo real día por día (compras a las 9:00, entregas a las 12:00).
        ultimo_precio = {}
        eventos = [(date.fromisoformat(c[2]), 0, "compra", c) for c in datos.COMPRAS]
        eventos += [(date.fromisoformat(v[1]), 1, "venta", v) for v in datos.VENTAS]
        for dia, _orden, tipo, fila in sorted(eventos, key=lambda e: (e[0], e[1])):
            if tipo == "compra":
                prov, prod, _fecha, cant, total = fila
                compra = Compra.objects.create(proveedor=proveedores[prov], producto=productos[prod],
                                               fecha=dia, cantidad=cant, total=Decimal(total))
                compra.producto.mover_stock(cant, MovimientoStock.COMPRA, compra=compra,
                                            detalle=f"Compra a {prov}: {cant} u. por {pesos(total)}",
                                            fecha=timezone.make_aware(datetime.combine(dia, time(9))))
            else:
                cliente, _entrega, codigo, cant, precio, pago = fila
                venta = Venta.objects.create(
                    cliente=clientes[cliente], fecha=timezone.make_aware(datetime.combine(dia, time(12))))
                item = VentaItem.objects.create(venta=venta, producto=por_codigo[codigo], cantidad=cant,
                                                precio_unitario=Decimal(precio))
                if pago:  # en el Excel cada entrega se pagaba entera: un pago por el total, aplicado a ella
                    Pago.objects.create(cliente=venta.cliente, fecha=date.fromisoformat(pago), monto=item.subtotal,
                                        medio=Pago.OTRO, venta=venta, observacion="Cobro de la planilla")
                item.producto.mover_stock(-cant, MovimientoStock.VENTA, venta=venta, fecha=venta.fecha,
                                          detalle=f"Venta #{venta.pk} a {cliente}: {cant} {item.producto.nombre}")
                ultimo_precio[(cliente, codigo)] = Decimal(precio)

        # Precio especial de cada cliente: el último que pagó, si es distinto al de lista.
        for (cliente, codigo), precio in ultimo_precio.items():
            if precio != por_codigo[codigo].precio_venta:
                PrecioCliente.objects.create(cliente=clientes[cliente], producto=por_codigo[codigo], precio=precio)

    def resumen(self):
        """Muestra los totales cargados para compararlos con la planilla."""
        bidon = Producto.objects.get(nombre="Bidón 5 L")
        entregado = sum((i.subtotal for i in VentaItem.objects.all()), Decimal("0"))
        cobrado = sum((p.monto for p in Pago.objects.all()), Decimal("0"))
        deuda = entregado - cobrado
        comprado = sum((c.total for c in Compra.objects.all()), Decimal("0"))
        self.stdout.write(self.style.SUCCESS(
            f"Datos del Excel cargados: {Cliente.objects.count()} clientes, {Compra.objects.count()} compras, "
            f"{Venta.objects.count()} ventas.\n"
            f"Bidones en stock: {bidon.stock} · Entregado: $ {entregado} · Deuda: $ {deuda} · "
            f"Comprado: $ {comprado} · Caja: $ {cobrado - comprado}"))
