"""Datos reales del negocio, tomados del Excel "Lubricentro_Bidones.xlsx".
Los usa `python manage.py cargar_demo`. Generado automáticamente."""

# Stock de bidones que había antes de la primera compra registrada (hoja STOCK BIDONES, enero).
STOCK_INICIAL_BIDONES = 437

# (nombre, tipo)
CLIENTES = [('Mema', 'OTRO'),
 ('Lubricentro Colón', 'LUBRICENTRO'),
 ('Lubricentro Marcelo', 'LUBRICENTRO'),
 ('Lubricentro Aceite 1', 'LUBRICENTRO'),
 ('Manu', 'OTRO'),
 ('Café Alejo', 'COMERCIO'),
 ('Impacto', 'COMERCIO')]

PROVEEDORES = ['Aikel Ferretería', 'Colón Ferretería', 'Cyntia', 'El Portal', 'Fiambrería']

# (proveedor, producto, fecha, cantidad, total pagado)
COMPRAS = [('Cyntia', 'Botella 1 L', '2026-04-15', 120, '43920.00'),
 ('Cyntia', 'Pote natural 250 ml', '2026-05-16', 10, '3660.00'),
 ('Cyntia', 'Pote cristal 250 ml', '2026-05-16', 10, '3680.00'),
 ('Cyntia', 'Bidón 5 L', '2026-06-13', 224, '166880.00'),
 ('Cyntia', 'Pote colorante 500 ml', '2026-06-13', 4, '2544.00'),
 ('Aikel Ferretería', 'Aceite de lino 5 L', '2026-05-16', 2, '38000.00'),
 ('Fiambrería', 'Vinagre 5 L', '2026-05-07', 1, '5800.00'),
 ('Colón Ferretería', 'Pegamento 25 ml', '2026-07-03', 7, '17500.00'),
 ('Colón Ferretería', 'Pegamento 100 ml', '2026-07-03', 1, '2500.00'),
 ('Cyntia', 'Bidón 5 L', '2026-07-29', 308, '206700.00'),
 ('El Portal', 'Pegamento 25 ml', '2026-07-22', 5, '10500.00'),
 ('El Portal', 'Pegamento 25 ml', '2026-08-01', 10, '21000.00'),
 ('Cyntia', 'Bidón 5 L', '2026-08-15', 308, '206700.00'),
 ('Cyntia', 'Bidón 5 L', '2026-08-22', 308, '206700.00')]

# (cliente, fecha de entrega, código bc/ba, cantidad, precio c/u, fecha de pago o None si es deuda)
VENTAS = [('Mema', '2026-04-01', 'bc', 80, '1500.00', '2026-04-01'),
 ('Mema', '2026-04-01', 'ba', 20, '1500.00', '2026-04-01'),
 ('Mema', '2026-04-15', 'bc', 40, '1500.00', '2026-04-15'),
 ('Mema', '2026-05-06', 'ba', 20, '1500.00', '2026-05-06'),
 ('Mema', '2026-05-31', 'ba', 20, '1500.00', '2026-05-31'),
 ('Mema', '2026-07-14', 'ba', 20, '1500.00', '2026-07-14'),
 ('Mema', '2026-07-14', 'bc', 16, '1500.00', '2026-07-14'),
 ('Mema', '2026-07-15', 'bc', 30, '1500.00', '2026-07-15'),
 ('Mema', '2026-08-19', 'bc', 40, '1500.00', '2026-08-19'),
 ('Lubricentro Colón', '2026-04-28', 'bc', 20, '2000.00', '2026-04-28'),
 ('Lubricentro Colón', '2026-05-21', 'bc', 20, '2000.00', '2026-05-21'),
 ('Lubricentro Colón', '2026-06-04', 'bc', 20, '2000.00', '2026-06-04'),
 ('Lubricentro Colón', '2026-06-18', 'bc', 10, '2000.00', '2026-06-18'),
 ('Lubricentro Colón', '2026-07-03', 'bc', 15, '2000.00', '2026-07-03'),
 ('Lubricentro Colón', '2026-07-03', 'ba', 10, '1800.00', '2026-07-03'),
 ('Lubricentro Colón', '2026-07-14', 'ba', 15, '1800.00', '2026-07-14'),
 ('Lubricentro Colón', '2026-07-14', 'bc', 20, '2000.00', '2026-07-15'),
 ('Lubricentro Colón', '2026-07-27', 'ba', 15, '1800.00', '2026-07-27'),
 ('Lubricentro Colón', '2026-07-27', 'bc', 10, '2000.00', '2026-07-27'),
 ('Lubricentro Colón', '2026-08-11', 'bc', 15, '2000.00', '2026-08-11'),
 ('Lubricentro Colón', '2026-08-11', 'ba', 15, '1800.00', '2026-08-11'),
 ('Lubricentro Marcelo', '2026-05-15', 'bc', 30, '2000.00', '2026-06-25'),
 ('Lubricentro Marcelo', '2026-05-15', 'ba', 5, '1800.00', '2026-05-28'),
 ('Lubricentro Marcelo', '2026-05-28', 'ba', 10, '1800.00', '2026-07-23'),
 ('Lubricentro Marcelo', '2026-06-17', 'bc', 20, '2000.00', '2026-08-08'),
 ('Lubricentro Marcelo', '2026-06-17', 'ba', 10, '1800.00', '2026-08-08'),
 ('Lubricentro Marcelo', '2026-07-10', 'bc', 25, '2000.00', '2026-08-22'),
 ('Lubricentro Marcelo', '2026-07-10', 'ba', 5, '1800.00', '2026-08-22'),
 ('Lubricentro Marcelo', '2026-07-24', 'ba', 15, '1800.00', None),
 ('Lubricentro Marcelo', '2026-07-24', 'bc', 10, '2000.00', None),
 ('Lubricentro Marcelo', '2026-08-21', 'ba', 15, '1800.00', None),
 ('Lubricentro Aceite 1', '2026-06-16', 'bc', 10, '2000.00', '2026-07-06'),
 ('Lubricentro Aceite 1', '2026-06-16', 'ba', 10, '1800.00', '2026-07-06'),
 ('Lubricentro Aceite 1', '2026-07-06', 'bc', 10, '2000.00', '2026-07-30'),
 ('Lubricentro Aceite 1', '2026-07-29', 'ba', 10, '1800.00', '2026-08-20'),
 ('Lubricentro Aceite 1', '2026-07-29', 'bc', 10, '2000.00', '2026-08-20'),
 ('Lubricentro Aceite 1', '2026-08-20', 'bc', 10, '2000.00', None),
 ('Lubricentro Aceite 1', '2026-08-20', 'ba', 10, '1800.00', None),
 ('Manu', '2026-06-17', 'bc', 12, '1500.00', None),
 ('Manu', '2026-06-17', 'ba', 3, '1500.00', None),
 ('Café Alejo', '2026-06-17', 'bc', 12, '1500.00', '2026-08-19'),
 ('Café Alejo', '2026-06-17', 'ba', 3, '1500.00', '2026-08-19'),
 ('Café Alejo', '2026-08-19', 'bc', 20, '1500.00', None),
 ('Café Alejo', '2026-08-19', 'ba', 5, '1500.00', None),
 ('Impacto', '2026-08-12', 'bc', 20, '2000.00', '2026-08-12')]
