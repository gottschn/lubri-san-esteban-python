"""
SERVICIOS: la lógica del negocio que no pertenece a una sola pantalla.
Las vistas (controladores) los usan; los servicios nunca dependen de las vistas.

  cuenta_corriente  deudas y estado de pago de cada venta (se calculan, no se guardan)
  auditoria         registro de quién hizo qué (y señales de login/logout)
  seguridad         bloqueo del login por intentos fallidos
  whatsapp          links wa.me y link firmado de solo lectura para el cliente
  excel             exportar listados a .xlsx
  resumen           resumen semanal (Panel y comando)
  formato           importes en pesos para mensajes
"""
