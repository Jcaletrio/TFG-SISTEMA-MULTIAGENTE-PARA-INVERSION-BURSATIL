"""Formularios de acceso (sección 5 de docs/PROMPT_DJANGO_APP.md) y de Mi cuenta (6.15).

Solo comprueban la forma de cada campo; las reglas (bloqueo por intentos, códigos, Key Vault y validadores de
contraseña con el usuario) están en global.py. Ningún campo secreto se vuelve a pintar en la página tras un error.
"""

import re

from django import forms

from tfg_engine.trade_republic.key_vault import RE_PIN, RE_TELEFONO

ENTRADA = "campo__entrada"


def _texto(autocompletar, **attrs):
    return forms.TextInput(attrs={"class": ENTRADA, "autocomplete": autocompletar, **attrs})


def _secreto(autocompletar, **attrs):
    return forms.PasswordInput(attrs={"class": ENTRADA, "autocomplete": autocompletar, **attrs})


def normalizar_codigo(texto: str, grupos: int) -> str:
    """«abcd efgh» o «ABCDEFGH» → «ABCD-EFGH»; vacío si no tiene la forma."""
    limpio = re.sub(r"[^A-Za-z0-9]", "", texto or "").upper()
    if len(limpio) != 4 * grupos:
        return ""
    return "-".join(limpio[i:i + 4] for i in range(0, len(limpio), 4))


class _ConContrasenaNueva(forms.Form):
    """Contraseña nueva y repetida: que coincidan (los validadores de Django se pasan en global.py, con el usuario)."""

    def clean(self):
        datos = super().clean()
        a, b = datos.get("contrasena"), datos.get("repetir")
        if a and b and a != b:
            self.add_error("repetir", "Las dos contraseñas no coinciden.")
        return datos


class FormularioAcceso(forms.Form):
    usuario = forms.CharField(label="Usuario", max_length=150, widget=_texto("username", autofocus=True))
    contrasena = forms.CharField(label="Contraseña", strip=False, widget=_secreto("current-password"))


class FormularioRecuperar(_ConContrasenaNueva):
    usuario = forms.CharField(label="Usuario", max_length=150, widget=_texto("username", autofocus=True))
    codigo = forms.CharField(label="Código de recuperación", max_length=20,
                             widget=_texto("one-time-code", placeholder="XXXX-XXXX", spellcheck="false",
                                           autocapitalize="characters"))
    contrasena = forms.CharField(label="Nueva contraseña", strip=False, widget=_secreto("new-password"))
    repetir = forms.CharField(label="Repite la contraseña", strip=False, widget=_secreto("new-password"))

    def clean_codigo(self):
        codigo = normalizar_codigo(self.cleaned_data["codigo"], 2)
        if not codigo:
            raise forms.ValidationError("El código tiene la forma XXXX-XXXX.")
        return codigo


class _ConTelefonoYPin(forms.Form):
    """Teléfono de Trade Republic con el prefijo (+34…) y PIN de 4 cifras. El teléfono se deja sin espacios."""

    telefono = forms.CharField(label="Teléfono", max_length=20,
                               widget=_secreto("off", placeholder="+34…", inputmode="tel"))
    pin = forms.CharField(label="PIN", max_length=4, widget=_secreto("off", placeholder="4 cifras", inputmode="numeric"))

    def clean_telefono(self):
        telefono = re.sub(r"[\s().-]", "", self.cleaned_data["telefono"])
        if not RE_TELEFONO.match(telefono):
            raise forms.ValidationError("El teléfono va con el prefijo, como +34600111222.")
        return telefono

    def clean_pin(self):
        if not RE_PIN.match(self.cleaned_data["pin"]):
            raise forms.ValidationError("El PIN son 4 cifras.")
        return self.cleaned_data["pin"]


class FormularioAlta(_ConContrasenaNueva, _ConTelefonoYPin):
    codigo_alta = forms.CharField(label="Código de alta", max_length=20,
                                  widget=_texto("off", placeholder="XXXX-XXXX-XXXX", spellcheck="false",
                                                autocapitalize="characters", autofocus=True))
    nombre = forms.CharField(label="Nombre", max_length=150, widget=_texto("name"))
    usuario = forms.CharField(label="Usuario", max_length=150, widget=_texto("username"))
    contrasena = forms.CharField(label="Contraseña", strip=False, widget=_secreto("new-password"))
    repetir = forms.CharField(label="Repite la contraseña", strip=False, widget=_secreto("new-password"))
    field_order = ["codigo_alta", "nombre", "usuario", "contrasena", "repetir", "telefono", "pin"]

    def clean_codigo_alta(self):
        codigo = normalizar_codigo(self.cleaned_data["codigo_alta"], 3)
        if not codigo:
            raise forms.ValidationError("El código de alta tiene la forma XXXX-XXXX-XXXX.")
        return codigo

    def clean_usuario(self):
        usuario = self.cleaned_data["usuario"].strip()
        if not re.fullmatch(r"[\w.@+-]+", usuario):
            raise forms.ValidationError("Solo letras, números y . @ + - _ (sin espacios).")
        return usuario


class FormularioTelefonoYPin(_ConTelefonoYPin):
    """«Cambiar el teléfono y el PIN» de Trade Republic: con la contraseña de la aplicación."""

    actual = forms.CharField(label="Contraseña de la aplicación", strip=False, widget=_secreto("current-password"))
    field_order = ["actual", "telefono", "pin"]


class FormularioCambiarContrasena(_ConContrasenaNueva):
    actual = forms.CharField(label="Contraseña actual", strip=False, widget=_secreto("current-password"))
    contrasena = forms.CharField(label="Nueva contraseña", strip=False, widget=_secreto("new-password"))
    repetir = forms.CharField(label="Repite la contraseña", strip=False, widget=_secreto("new-password"))


class FormularioCodigosNuevos(forms.Form):
    actual = forms.CharField(label="Contraseña actual", strip=False, widget=_secreto("current-password"))
