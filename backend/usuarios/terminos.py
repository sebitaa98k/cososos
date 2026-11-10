"""Términos y condiciones: versión vigente y constancia de aceptación del apoderado."""
import hashlib
from pathlib import Path

from django.db import transaction

# Para publicar otra versión: agregar su archivo en terminos_textos y cambiar este valor.
VERSION_VIGENTE = '1.0'
TITULO = 'Términos y condiciones de uso'
_CARPETA_TEXTOS = Path(__file__).resolve().parent / 'terminos_textos'


def texto_terminos(version=VERSION_VIGENTE):
    return (_CARPETA_TEXTOS / f'v{version}.md').read_text(encoding='utf-8')


def huella_texto(texto):
    return hashlib.sha256(texto.encode('utf-8')).hexdigest()


def debe_aceptar_terminos(usuario):
    return (
        usuario.rol == 'apoderado'
        and not usuario.is_superuser
        and not usuario.is_staff
        and usuario.terminos_version_aceptada != VERSION_VIGENTE
    )


def biometria_autorizada(estudiante):
    """El apoderado ya autorizó el uso de la biometría en alguna versión de los términos."""
    return bool(estudiante.apoderado.usuario.terminos_version_aceptada)


@transaction.atomic
def registrar_aceptacion(usuario, origen, request):
    """Guarda la constancia y deja de exigir los términos a esta cuenta."""
    from .models import AceptacionTerminos

    perfil = getattr(usuario, 'perfil_apoderado', None)
    colegio = usuario.colegio or (perfil.colegio if perfil else None)
    aceptacion, _ = AceptacionTerminos.objects.get_or_create(
        usuario=usuario,
        version=VERSION_VIGENTE,
        defaults={
            'colegio': colegio,
            'colegio_nombre': colegio.nombre if colegio else '',
            'rut': (perfil.rut or '') if perfil else '',
            'nombre': usuario.get_full_name(),
            'email': usuario.email,
            'huella_texto': huella_texto(texto_terminos()),
            'acepta_biometria': True,
            'origen': origen,
            'ip': request.META.get('REMOTE_ADDR') or None,
            'dispositivo': (request.META.get('HTTP_USER_AGENT') or '')[:255],
        },
    )
    usuario.terminos_version_aceptada = VERSION_VIGENTE
    usuario.save(update_fields=['terminos_version_aceptada'])
    return aceptacion
