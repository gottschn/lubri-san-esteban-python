"""
Exportar a Excel (.xlsx) con openpyxl. Lo usa cualquier listado que defina `columnas_excel`
(ver ListadoBase en views.py): una lista de (título, función que recibe el registro y devuelve el valor).

Los importes salen como NÚMEROS con formato de pesos (no como texto), así en Excel se pueden
sumar, filtrar y graficar igual que en la planilla de siempre.
"""
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

FORMATO_PESOS = '"$" #,##0.00'
AZUL, DORADO = "0F2A44", "F5A524"


class Pesos(Decimal):
    """Marca un valor como importe, para darle formato de pesos en la celda."""


def respuesta_excel(nombre_archivo, titulo, columnas, registros):
    """Arma un archivo Excel con las columnas y registros dados y lo devuelve para bajar."""
    libro = Workbook()
    hoja = libro.active
    hoja.title = titulo[:31]  # Excel no acepta nombres de hoja más largos

    hoja.append([t for t, _ in columnas])
    for celda in hoja[1]:
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = PatternFill("solid", fgColor=AZUL)
        celda.alignment = Alignment(vertical="center")
    hoja.freeze_panes = "A2"  # el encabezado queda fijo al bajar

    anchos = [len(t) for t, _ in columnas]
    for registro in registros:
        fila = []
        for i, (_, valor_de) in enumerate(columnas):
            valor = valor_de(registro)
            if isinstance(valor, datetime):
                valor = timezone.localtime(valor).replace(tzinfo=None) if timezone.is_aware(valor) else valor
            fila.append(valor)
            anchos[i] = max(anchos[i], len(str(valor if valor is not None else "")))
        hoja.append(fila)
        for i, valor in enumerate(fila, start=1):
            celda = hoja.cell(row=hoja.max_row, column=i)
            if isinstance(valor, Pesos):
                celda.number_format = FORMATO_PESOS
            elif isinstance(valor, datetime):
                celda.number_format = "dd/mm/yyyy hh:mm"
            elif isinstance(valor, date):
                celda.number_format = "dd/mm/yyyy"

    for i, ancho in enumerate(anchos, start=1):
        hoja.column_dimensions[get_column_letter(i)].width = min(max(ancho + 2, 10), 60)
    hoja.sheet_properties.tabColor = DORADO

    salida = BytesIO()
    libro.save(salida)
    respuesta = HttpResponse(salida.getvalue(),
                             content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    respuesta["Content-Disposition"] = f'attachment; filename="{nombre_archivo}-{timezone.localdate():%Y-%m-%d}.xlsx"'
    return respuesta
