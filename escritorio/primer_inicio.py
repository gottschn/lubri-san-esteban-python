"""
Ventanitas del programa de escritorio hechas con tkinter (viene con Python en Windows):
  - pedir_admin(): primer inicio, crear el ADMINISTRADOR.
  - ventana_control(): cuando no hay ventana propia, una ventanita para reabrir o cerrar el programa.
  - mensaje_error(): avisar que algo falló y dónde está el detalle.
"""
import tkinter as tk
from tkinter import messagebox, ttk

AZUL = "#0f2a44"


def pedir_admin():
    """Devuelve (usuario, clave, cargar_excel) o None si se cierra la ventana."""
    from django.contrib.auth.password_validation import validate_password
    from django.core.exceptions import ValidationError

    raiz = tk.Tk()
    raiz.title("San Esteban · Primer inicio")
    raiz.resizable(False, False)
    resultado = {}

    marco = ttk.Frame(raiz, padding=24)
    marco.grid()
    tk.Label(marco, text="Lubricentro San Esteban", font=("Segoe UI", 16, "bold"), fg=AZUL).grid(
        columnspan=2, sticky="w")
    ttk.Label(marco, wraplength=380, justify="left", text=(
        "Es la primera vez que se abre el programa en esta PC. Creá el ADMINISTRADOR: "
        "es quien después crea los usuarios del Dueño y los empleados desde el menú Usuarios.")
    ).grid(columnspan=2, sticky="w", pady=(6, 16))

    usuario, clave, clave2 = tk.StringVar(), tk.StringVar(), tk.StringVar()
    cargar = tk.BooleanVar(value=False)
    for fila, (texto, variable, oculto) in enumerate(
            [("Usuario", usuario, False), ("Contraseña", clave, True), ("Repetir contraseña", clave2, True)], start=2):
        ttk.Label(marco, text=texto).grid(row=fila, column=0, sticky="w", pady=4)
        ttk.Entry(marco, textvariable=variable, width=28, show="•" if oculto else "").grid(
            row=fila, column=1, sticky="ew", pady=4)
    ttk.Checkbutton(marco, variable=cargar, text="Cargar los datos de la planilla Excel (clientes, ventas, compras)"
                    ).grid(row=5, columnspan=2, sticky="w", pady=(10, 0))
    error = ttk.Label(marco, foreground="#b42318", wraplength=380, justify="left")
    error.grid(row=6, columnspan=2, sticky="w", pady=(10, 0))

    def aceptar(*_):
        """Valida los datos cargados y, si están bien, cierra la ventana."""
        nombre = usuario.get().strip()
        if not nombre:
            error.config(text="Falta el usuario.")
            return
        if clave.get() != clave2.get():
            error.config(text="Las contraseñas no coinciden.")
            return
        try:
            validate_password(clave.get())
        except ValidationError as e:
            error.config(text=" ".join(e.messages))
            return
        resultado["datos"] = (nombre, clave.get(), cargar.get())
        raiz.destroy()

    ttk.Button(marco, text="Crear y abrir", command=aceptar).grid(row=7, columnspan=2, sticky="e", pady=(16, 0))
    raiz.bind("<Return>", aceptar)
    raiz.mainloop()
    return resultado.get("datos")


def ventana_control(url):
    """El programa se abrió en el navegador: esta ventanita queda abierta mientras se usa.
    Al cerrarla, se apaga el programa."""
    import webbrowser

    raiz = tk.Tk()
    raiz.title("San Esteban")
    raiz.resizable(False, False)
    marco = ttk.Frame(raiz, padding=20)
    marco.grid()
    tk.Label(marco, text="San Esteban está abierto", font=("Segoe UI", 13, "bold"), fg=AZUL).grid(
        columnspan=2, sticky="w")
    ttk.Label(marco, text="Se usa desde el navegador. Cerrá esta ventana para apagar el programa.",
              wraplength=320).grid(columnspan=2, sticky="w", pady=(4, 14))
    ttk.Button(marco, text="Abrir en el navegador", command=lambda: webbrowser.open(url)).grid(row=2, column=0)
    ttk.Button(marco, text="Cerrar el programa", command=raiz.destroy).grid(row=2, column=1, padx=(8, 0))
    raiz.mainloop()


def mensaje_error(texto):
    """Muestra un cartel de error."""
    raiz = tk.Tk()
    raiz.withdraw()
    messagebox.showerror("San Esteban", texto)
    raiz.destroy()
