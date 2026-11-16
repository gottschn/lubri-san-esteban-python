"""
CONTROLADORES (la "C" de MVC; Django los llama "views"). Un archivo por módulo del negocio:

  base.py         clases base reutilizables (listado, alta, modificación, baja lógica, permisos)
  panel.py        panel de inicio
  clientes.py     clientes, cuenta corriente, crédito y precios especiales
  proveedores.py  proveedores
  productos.py    productos e historial de stock
  compras.py      compras
  ventas.py       ventas, remito, cobrar y anular
  pagos.py        pagos
  reportes.py     reportes
  auditoria.py    auditoría
  usuarios.py     usuarios (solo el administrador)
  publico.py      páginas sin login (estado de cuenta del cliente)

Las rutas (URL -> controlador) están en taller/urls/, también separadas por módulo.
"""
