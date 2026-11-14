"""RUT de apoderados: formato único y lista de RUT que cada colegio habilita."""
import re

from django.utils import timezone
from rest_framework import serializers

_FORMATO_RUT = re.compile(r'^\d{7,8}-[\dK]$')
MENSAJE_RUT_NO_HABILITADO = 'Este RUT no está habilitado en este colegio. Contacta al establecimiento.'


def formatear_rut(valor):
    """Deja el RUT como 12345678-9. No valida el dígito verificador."""
    limpio = re.sub(r'[\s.\-]', '', str(valor or '')).upper()
    if len(limpio) < 2:
        return limpio
    return f'{limpio[:-1]}-{limpio[-1]}'


def rut_tiene_formato(rut):
    return bool(_FORMATO_RUT.match(rut or ''))


def reservar_rut_habilitado(perfil, colegio, exigir_disponible=False, creado_por=None):
    """Marca el RUT como usado por la cuenta. Un administrador no necesita cargarlo antes."""
    from .models import RutHabilitado

    if colegio is None:
        return None
    entrada = RutHabilitado.objects.select_for_update().filter(colegio=colegio, rut=perfil.rut).first()
    # Un RUT en la papelera ya no sirve para registrarse.
    if exigir_disponible and (entrada is None or entrada.apoderado_id or not entrada.activo):
        raise serializers.ValidationError({'rut': MENSAJE_RUT_NO_HABILITADO})
    if entrada is None:
        entrada = RutHabilitado(colegio=colegio, rut=perfil.rut, creado_por=creado_por)
    entrada.apoderado = perfil
    entrada.usado_en = timezone.now()
    entrada.activo = True
    entrada.desactivado_en = None
    entrada.save()
    return entrada
