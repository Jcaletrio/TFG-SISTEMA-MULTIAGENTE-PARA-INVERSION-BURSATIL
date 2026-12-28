"""Formularios de acceso (sección 5 de docs/PROMPT_DJANGO_APP.md)."""

from django import forms


class FormularioAcceso(forms.Form):
    usuario = forms.CharField(label="Usuario", max_length=150,
                              widget=forms.TextInput(attrs={"autocomplete": "username", "autofocus": True}))
    contrasena = forms.CharField(label="Contraseña", strip=False,
                                 widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))
