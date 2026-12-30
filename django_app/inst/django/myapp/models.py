"""
Modelos de la aplicación. La base de datos solo guarda usuarios, códigos con hash e historiales; los datos del estudio
se leen de los archivos y nunca se copian aquí. Tampoco el teléfono ni el PIN de Trade Republic: van a Key Vault y aquí
solo queda el teléfono enmascarado y los nombres de los secretos.

  Perfil               lo que el alta (5.3) añade al usuario de Django: Key Vault, nombres de los secretos y teléfono
                       enmascarado. El nombre visible va en User.first_name.
  CodigoRecuperacion   10 por usuario, con hash (make_password) y de un solo uso (5.2 y Mi cuenta).
  CodigoAlta           el que imprime `run_django_app.py --codigo-alta`: con hash, 15 minutos y un solo uso.
  IntentoAcceso        cada intento de entrar, recuperar, dar de alta o cambiar la contraseña: fecha, usuario escrito y
                       resultado. Nunca la contraseña ni ningún código.
  Sincronizacion       el historial de sincronizaciones con Blob (lo usa la fase 4).
  ConexionTR           cada conexión correcta con Trade Republic desde la aplicación (al entrar, en el alta o al cambiar
                       el teléfono y el PIN): cuándo y hasta cuándo vale la sesión que se guardó para la VM. Ni el
                       teléfono ni la sesión: solo las horas (Operación y costes).
  SubidaDiario         cada «Subir a la VM» de Mi diario: cuándo y la huella SHA-256 de cada archivo subido, para saber
                       si la versión del portátil ya está subida y pendiente de que la VM la traiga.
"""

from django.conf import settings
from django.db import models
from django.utils import timezone


class Perfil(models.Model):
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="perfil")
    key_vault = models.URLField("Key Vault", max_length=200)
    secreto_telefono = models.CharField(max_length=127, default="tr-telefono")
    secreto_pin = models.CharField(max_length=127, default="tr-pin")
    secreto_sesion = models.CharField(max_length=127, default="tr-sesion")
    telefono_enmascarado = models.CharField(max_length=32, blank=True)
    creado = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"Perfil de {self.usuario}"


class CodigoRecuperacion(models.Model):
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="codigos_recuperacion")
    hash = models.CharField(max_length=256)
    creado = models.DateTimeField(default=timezone.now)
    usado = models.DateTimeField(null=True, blank=True)


class CodigoAlta(models.Model):
    hash = models.CharField(max_length=256)
    creado = models.DateTimeField(default=timezone.now)
    caduca = models.DateTimeField()
    usado = models.DateTimeField(null=True, blank=True)


class IntentoAcceso(models.Model):
    INICIAR, RECUPERAR, ALTA, CONSOLA, CUENTA = "iniciar", "recuperar", "alta", "consola", "cuenta"
    TIPOS = [(INICIAR, "Iniciar sesión"), (RECUPERAR, "Recuperar la contraseña"), (ALTA, "Crear un usuario"),
             (CONSOLA, "Cambiar la contraseña desde la consola"), (CUENTA, "Mi cuenta")]
    BIEN, MAL, BLOQUEADO = "bien", "mal", "bloqueado"
    RESULTADOS = [(BIEN, "Bien"), (MAL, "Mal"), (BLOQUEADO, "Bloqueado")]

    fecha = models.DateTimeField(default=timezone.now)
    usuario = models.CharField(max_length=150)                   # tal como se escribió
    tipo = models.CharField(max_length=10, choices=TIPOS)
    resultado = models.CharField(max_length=10, choices=RESULTADOS)

    class Meta:
        ordering = ["-fecha"]
        indexes = [models.Index(fields=["usuario", "fecha"])]


class Sincronizacion(models.Model):
    inicio = models.DateTimeField(default=timezone.now)
    fin = models.DateTimeField(null=True, blank=True)
    resultado = models.CharField(max_length=20, blank=True)
    archivos = models.PositiveIntegerField(default=0)
    bytes = models.PositiveBigIntegerField(default=0)
    detalle = models.TextField(blank=True)
    manifiesto_sha256 = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["-inicio"]


class ConexionTR(models.Model):
    ENTRADA, ALTA, CAMBIO = "entrada", "alta", "cambio"
    TIPOS = [(ENTRADA, "Al entrar"), (ALTA, "En el alta"), (CAMBIO, "Al cambiar el teléfono y el PIN")]

    fecha = models.DateTimeField(default=timezone.now)
    hasta = models.DateTimeField(null=True, blank=True)
    tipo = models.CharField(max_length=10, choices=TIPOS, default=ENTRADA)
    simulado = models.BooleanField(default=False)

    class Meta:
        ordering = ["-fecha"]


class SubidaDiario(models.Model):
    fecha = models.DateTimeField(default=timezone.now)
    huellas = models.JSONField(default=dict)         # {"diario_decisiones.csv": sha256, "investing.csv": sha256}

    class Meta:
        ordering = ["-fecha"]
