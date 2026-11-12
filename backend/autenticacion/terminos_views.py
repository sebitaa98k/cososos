from django.db.models import Q
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from usuarios.models import AceptacionTerminos, Usuario
from usuarios.permissions import IsAdministrador
from autenticacion.serializers import UsuarioResponseSerializer
from usuarios.terminos import (
    TITULO,
    VERSION_VIGENTE,
    debe_aceptar_terminos,
    registrar_aceptacion,
    texto_terminos,
)
from usuarios.view_common import get_colegio_id_for_request, queryset_usuarios_por_colegio

LIMITE_REGISTROS = 200


class TerminosVigentesView(APIView):
    """Público: el apoderado los lee antes de tener una cuenta."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({'version': VERSION_VIGENTE, 'titulo': TITULO, 'contenido': texto_terminos()})


class AceptarTerminosView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        usuario = request.user
        if not debe_aceptar_terminos(usuario):
            return Response({
                'message': 'No tienes términos pendientes.',
                'usuario': UsuarioResponseSerializer(usuario).data,
            })
        if request.data.get('version') != VERSION_VIGENTE:
            return Response(
                {'message': 'Los términos cambiaron. Vuelve a leerlos y acéptalos.'},
                status=409,
            )
        if request.data.get('acepta_terminos') is not True or request.data.get('acepta_biometria') is not True:
            return Response(
                {'message': 'Debes aceptar los términos y el uso de datos biométricos para continuar.'},
                status=400,
            )

        registrar_aceptacion(usuario, 'ingreso', request)
        return Response({
            'message': 'Términos aceptados.',
            'usuario': UsuarioResponseSerializer(usuario).data,
        })


def _datos_aceptacion(item):
    return {
        'id': item.id,
        'nombre': item.nombre,
        'rut': item.rut,
        'email': item.email,
        'colegio_nombre': item.colegio_nombre,
        'version': item.version,
        'huella_texto': item.huella_texto,
        'acepta_biometria': item.acepta_biometria,
        'origen': item.origen,
        'origen_nombre': item.get_origen_display(),
        'ip': item.ip,
        'dispositivo': item.dispositivo,
        'aceptado_en': item.aceptado_en,
    }


def _datos_pendiente(usuario):
    perfil = getattr(usuario, 'perfil_apoderado', None)
    return {
        'id': usuario.id,
        'nombre': usuario.get_full_name(),
        'rut': (perfil.rut or '') if perfil else '',
        'email': usuario.email,
        'colegio_nombre': usuario.colegio.nombre if usuario.colegio_id else '',
        'debe_cambiar_password': usuario.debe_cambiar_password,
    }


class AuditoriaTerminosView(APIView):
    """Quiénes aceptaron y quiénes siguen pendientes. Es solo de lectura."""

    permission_classes = [IsAdministrador]

    def get(self, request):
        colegio_id = get_colegio_id_for_request(request)
        aceptaciones = AceptacionTerminos.objects.all()
        pendientes = Usuario.objects.select_related('perfil_apoderado', 'colegio').filter(
            rol='apoderado', is_active=True, is_superuser=False, is_staff=False,
        ).exclude(terminos_version_aceptada=VERSION_VIGENTE)

        if colegio_id:
            aceptaciones = aceptaciones.filter(colegio_id=colegio_id)
            pendientes = queryset_usuarios_por_colegio(pendientes, colegio_id, 'apoderado')

        buscar = (request.query_params.get('buscar') or '').strip()
        if buscar:
            aceptaciones = aceptaciones.filter(
                Q(nombre__icontains=buscar) | Q(rut__icontains=buscar) | Q(email__icontains=buscar)
            )
            pendientes = pendientes.filter(
                Q(first_name__icontains=buscar) | Q(last_name__icontains=buscar)
                | Q(email__icontains=buscar) | Q(perfil_apoderado__rut__icontains=buscar)
            )

        return Response({
            'version_vigente': VERSION_VIGENTE,
            'limite': LIMITE_REGISTROS,
            'aceptaciones': [_datos_aceptacion(item) for item in aceptaciones[:LIMITE_REGISTROS]],
            'pendientes': [_datos_pendiente(item) for item in pendientes.order_by('-id')[:LIMITE_REGISTROS]],
        })
