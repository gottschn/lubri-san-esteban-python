"""Ventas: listado, alta (con control de stock y de límite de crédito), remito, cobrar y anular."""
from datetime import datetime, time
from decimal import Decimal

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import DetailView, FormView

from ..forms import AnulacionForm, VentaForm, VentaItemFormSet
from ..models import MovimientoStock, Pago, PrecioCliente, Producto, StockInsuficiente, Venta
from ..servicios import cuenta_corriente as cc
from ..servicios import whatsapp
from ..servicios.auditoria import auditar
from ..servicios.excel import Pesos
from ..servicios.formato import pesos
from .base import ConPermiso, ListadoBase, volver_seguro


class VentaList(ListadoBase):
    """Listado de ventas."""
    model = Venta
    template_name = "taller/ventas/lista.html"
    campos_busqueda = ["cliente__nombre", "items__producto__nombre"]
    campo_fecha = "fecha"
    columnas_excel = [("N°", lambda v: v.pk), ("Fecha", lambda v: v.fecha), ("Cliente", lambda v: v.cliente.nombre),
                      ("Detalle", lambda v: whatsapp.detalle_items(v)), ("Unidades", lambda v: v.unidades),
                      ("Total", lambda v: Pesos(v.total)), ("Pagado", lambda v: Pesos(v.pagado)),
                      ("Saldo", lambda v: Pesos(v.saldo)), ("Estado", lambda v: v.estado_texto),
                      ("Atendió", lambda v: v.vendedor.username if v.vendedor else "")]

    def para_exportar(self, registros):
        """Agrega a cada venta su estado de pago para el Excel."""
        return cc.con_estado(registros)

    def get_queryset(self):
        """Ventas con cliente, vendedor y renglones, filtradas por estado."""
        qs = (super().get_queryset().select_related("cliente", "vendedor")
              .prefetch_related("items__producto"))
        estado = self.request.GET.get("estado")
        if estado == "deuda":  # el estado de pago se calcula, no está en la tabla
            qs = qs.filter(pk__in=cc.ids_por_estado(cc.PENDIENTE, cc.PARCIAL))
        elif estado == "pagadas":
            qs = qs.filter(pk__in=cc.ids_por_estado(cc.PAGADA))
        elif estado == "anuladas":
            qs = qs.filter(anulada_el__isnull=False)
        return qs

    def get_context_data(self, **kwargs):
        """Agrega el filtro de estado y el estado de pago de cada venta."""
        ctx = super().get_context_data(**kwargs)
        ctx["estado"] = self.request.GET.get("estado", "")
        ctx["object_list"] = cc.con_estado(ctx["object_list"])  # solo las de esta página
        ctx["puede_cobrar"] = self.request.user.has_perm("taller.add_pago")
        return ctx


class VentaCreate(ConPermiso, FormView):
    """Una venta tiene varios renglones (VentaItem). Para eso usamos un formset:
    el formulario de la venta + N formularios de renglones, validados juntos."""
    model = Venta
    accion = "add"
    form_class = VentaForm
    template_name = "taller/ventas/nueva.html"

    def get_initial(self):
        """Completa el cliente si viene desde su cuenta."""
        inicial = super().get_initial()
        if "cliente" in self.request.GET:  # viene desde la cuenta del cliente
            inicial["cliente"] = self.request.GET["cliente"]
        return inicial

    def get_form(self, form_class=None):
        """Oculta la autorización de crédito a quien no tiene permiso."""
        form = super().get_form(form_class)
        if not self.request.user.has_perm("taller.gestionar_credito"):
            form.fields.pop("autorizar_exceso")
        return form

    def get_context_data(self, **kwargs):
        """Agrega los renglones de la venta."""
        ctx = super().get_context_data(**kwargs)
        ctx["items"] = kwargs.get("items") or VentaItemFormSet()
        # Para que el formulario muestre el precio que corresponde al elegir el cliente (JavaScript).
        especiales = {}
        for p in PrecioCliente.objects.filter(precio__isnull=False, cliente__activo=True):
            especiales.setdefault(str(p.cliente_id), {})[str(p.producto_id)] = pesos(p.precio)
        ctx["precios"] = {"lista": {str(p.pk): pesos(p.precio_venta)
                                    for p in Producto.objects.filter(precio_venta__isnull=False)},
                          "clientes": especiales}
        return ctx

    def control_credito(self, form, items):
        """Si la venta queda fiada y con ella el cliente pasa su límite de crédito, se frena.
        Quien tiene permiso (el Dueño) puede autorizarla tildando la casilla; queda auditado."""
        d = form.cleaned_data
        cliente, limite = d["cliente"], d["cliente"].limite_credito
        if d["cobrada"] or not limite:
            return True
        total = sum((f.cleaned_data["cantidad"] * (f.cleaned_data.get("precio_unitario")
                                                   or cliente.precio_de(f.cleaned_data["producto"]))
                     for f in items if f.cleaned_data and f.cleaned_data.get("producto")), Decimal("0"))
        deuda_nueva = cc.cuenta_de(cliente).saldo + total
        if deuda_nueva <= limite:
            return True
        texto = (f"Con esta venta {cliente} debería {pesos(deuda_nueva)} y su límite de crédito es "
                 f"{pesos(limite)}.")
        if d.get("autorizar_exceso"):
            self.exceso = texto
            return True
        if "autorizar_exceso" in form.fields:
            texto += " Si querés venderle igual, tildá \"Autorizar aunque supere el límite\"."
        else:
            texto += " Cobrale en el momento o pedile al dueño que la autorice."
        form.add_error(None, texto)
        return False

    def post(self, request, *args, **kwargs):
        """Valida venta y renglones, controla el crédito y guarda todo junto."""
        form = self.get_form()
        items = VentaItemFormSet(request.POST)
        self.exceso = None
        if not (form.is_valid() and items.is_valid() and self.control_credito(form, items)):
            return self.render_to_response(self.get_context_data(form=form, items=items))

        d = form.cleaned_data
        fecha = (timezone.now() if d["fecha"] == timezone.localdate()
                 else timezone.make_aware(datetime.combine(d["fecha"], time(12))))
        try:
            with transaction.atomic():
                venta = Venta.objects.create(cliente=d["cliente"], fecha=fecha, vendedor=request.user)
                for item_form in items:
                    if item_form.cleaned_data and item_form.cleaned_data.get("producto"):
                        item = item_form.save(commit=False)
                        item.venta = venta
                        if item.precio_unitario is None:  # vacío: el precio especial del cliente o el de lista
                            item.precio_unitario = venta.cliente.precio_de(item.producto)
                        item.save()
                        item.producto.mover_stock(
                            -item.cantidad, MovimientoStock.VENTA, usuario=request.user, venta=venta,
                            detalle=f"Venta #{venta.pk} a {venta.cliente}: {item.cantidad} {item.producto.nombre}")
                if d["cobrada"]:  # cobrada en el momento = un pago por el total, aplicado a esta venta
                    Pago.objects.create(cliente=venta.cliente, fecha=d["fecha"], monto=venta.total, medio=d["medio"],
                                        venta=venta, registrado_por=request.user)
                auditar(request, "NUEVA_VENTA", f"Venta #{venta.pk} a {venta.cliente} por {pesos(venta.total)}"
                                                + (" (cobrada)" if d["cobrada"] else " (fiada)"))
                if self.exceso:
                    auditar(request, "LIMITE_SUPERADO", f"Venta #{venta.pk}: {self.exceso}")
        except StockInsuficiente as e:
            # Otro usuario vendió esos bidones entre que se abrió el formulario y se guardó:
            # la transacción se deshace entera (no queda una venta a medias).
            form.add_error(None, str(e))
            return self.render_to_response(self.get_context_data(form=form, items=items))

        estado = cc.con_estado([venta])[0].estado_texto.lower()
        messages.success(request, f"Venta #{venta.pk} registrada ({estado}) por {pesos(venta.total)}.")
        return redirect("venta_remito", pk=venta.pk)


class VentaRemito(ConPermiso, DetailView):
    """Remito imprimible de una venta."""
    model = Venta
    template_name = "taller/ventas/remito.html"

    def get_context_data(self, **kwargs):
        """Agrega los renglones al remito."""
        ctx = super().get_context_data(**kwargs)
        ctx["items"] = self.object.items.select_related("producto")
        ctx["fecha_local"] = timezone.localtime(self.object.fecha)
        ctx["object"] = venta = cc.con_estado([self.object])[0]
        ctx["puede_cobrar"] = self.request.user.has_perm("taller.add_pago")
        ctx["whatsapp_url"] = whatsapp.link(whatsapp.texto_remito(venta), venta.cliente.telefono)
        return ctx


class VentaCobrar(ConPermiso, View):
    """El botón "Cobrar" de una venta abre el formulario de pago ya completado con el saldo
    de esa venta (se puede cambiar el monto para un pago parcial)."""
    model = Pago
    accion = "add"

    def get(self, request, pk):
        """Lleva a registrar el pago de lo que falta de la venta."""
        venta = cc.con_estado([get_object_or_404(Venta, pk=pk)])[0]
        if venta.anulada or venta.saldo <= 0:
            messages.error(request, "Esa venta está anulada." if venta.anulada else "Esa venta ya está paga.")
            return redirect(volver_seguro(request, reverse("venta_list")))
        destino = f"{reverse('pago_create')}?cliente={venta.cliente_id}&venta={venta.pk}&monto={venta.saldo}"
        if request.GET.get("volver"):
            destino += f"&volver={request.GET['volver']}"
        return redirect(destino)


class VentaAnular(ConPermiso, FormView):
    """Anular una venta NO la borra: queda marcada con quién, cuándo y por qué, el stock
    vuelve (con su movimiento) y deja de contar en deudas y reportes.
    Usa el permiso "delete_venta": el empleado no puede anular."""
    model = Venta
    accion = "delete"
    form_class = AnulacionForm
    template_name = "taller/ventas/anular.html"

    def dispatch(self, request, *args, **kwargs):
        """Busca la venta antes de atender el pedido."""
        self.venta = get_object_or_404(Venta, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        """Muestra la confirmación, salvo que ya esté anulada."""
        if self.venta.anulada:
            messages.error(request, "Esa venta ya estaba anulada.")
            return redirect("venta_list")
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        """Agrega la venta y su estado de pago."""
        ctx = super().get_context_data(**kwargs)
        ctx["venta"] = cc.con_estado([self.venta])[0]
        return ctx

    def form_valid(self, form):
        """Anula la venta, devuelve el stock y lo registra en la auditoría."""
        with transaction.atomic():
            # UPDATE condicionado: si dos personas anulan a la vez, solo una devuelve el stock.
            marcadas = Venta.objects.filter(pk=self.venta.pk, anulada_el__isnull=True).update(
                anulada_el=timezone.now(), anulada_por=self.request.user,
                motivo_anulacion=form.cleaned_data["motivo"])
            if marcadas:
                self.venta.devolver_stock(usuario=self.request.user)
        if marcadas:
            auditar(self.request, "ANULAR_VENTA", f"Venta #{self.venta.pk} de {self.venta.cliente}: "
                                                  f"{form.cleaned_data['motivo']}")
            messages.success(self.request, f"Venta #{self.venta.pk} anulada. Los bidones volvieron al stock.")
        else:
            messages.error(self.request, "Esa venta ya estaba anulada.")
        return redirect("venta_list")
