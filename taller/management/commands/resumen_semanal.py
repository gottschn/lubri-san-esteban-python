"""
Comando: `python manage.py resumen_semanal`            -> muestra el resumen de los últimos 7 días
         `python manage.py resumen_semanal --email x@y` -> además lo manda por mail
Para recibirlo solo, se programa (ej. lunes 8:00) con el Programador de tareas de Windows
o con el cron del servidor. El mail necesita EMAIL_HOST y compañía en el .env.
"""
from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand, CommandError

from taller.servicios.resumen import armar_resumen


class Command(BaseCommand):
    """Muestra (o manda por mail) el resumen de la semana."""
    help = "Resumen de ventas, cobros, deudores y stock de la última semana."

    def add_arguments(self, parser):
        """Opciones --dias y --email."""
        parser.add_argument("--dias", type=int, default=7)
        parser.add_argument("--email", action="append", default=[], help="Destinatario (se puede repetir)")

    def handle(self, *args, dias, email, **options):
        """Arma el resumen, lo muestra y, si se pidió, lo envía."""
        resumen = armar_resumen(dias=dias)
        self.stdout.write(resumen["texto"])
        if email:
            if not getattr(settings, "EMAIL_HOST", ""):
                raise CommandError("Para mandar mails falta configurar EMAIL_HOST en el .env.")
            send_mail(f"San Esteban · Resumen {resumen['desde']:%d/%m} al {resumen['hasta']:%d/%m}",
                      resumen["texto"], None, email)
            self.stdout.write(self.style.SUCCESS(f"Mail enviado a {', '.join(email)}."))
