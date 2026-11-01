from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from usuarios.asignaciones import sincronizar_conductor_de_estudiantes
from usuarios.models import Ruta
from usuarios.push_service import notificar_apoderados_de_estudiantes, notificar_inicio_ruta_agrupado
from usuarios.serializers import RutaSerializer
from usuarios.view_common import get_colegio_id_for_request

from .abordaje import registrar_ausencia


def es_administrador_rutas(user):
    return user.is_authenticated and (
        user.is_superuser or user.rol in ('admin_plataforma', 'admin_colegio')
    )


def obtener_ruta_operativa(request):
    ruta_id = request.data.get('ruta_id')
    rutas = Ruta.objects.select_related(
        'colegio', 'sede', 'furgon', 'conductor_perfil__usuario'
    ).prefetch_related(
        'estudiantes__apoderado__usuario', 'paradas_completadas',
        'estudiantes_abordados', 'estudiantes_entregados', 'estudiantes_ausentes',
    )

    if request.user.rol == 'conductor':
        perfil = getattr(request.user, 'perfil_conductor', None)
        if not perfil:
            return None
        rutas = rutas.filter(conductor_perfil=perfil)
    elif es_administrador_rutas(request.user):
        colegio_id = get_colegio_id_for_request(request)
        if colegio_id:
            rutas = rutas.filter(colegio_id=colegio_id)
    else:
        return None

    if ruta_id:
        return rutas.filter(pk=ruta_id).first()
    return rutas.filter(estado__in=('activa', 'en_ruta')).order_by('id').first()


class RutaConductorActualView(APIView):
    """Devuelve la ruta concreta asignada al conductor autenticado."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        if request.user.rol != 'conductor':
            return Response(
                {'message': 'Este endpoint es exclusivo para conductores.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        perfil = getattr(request.user, 'perfil_conductor', None)
        if not perfil:
            return Response(
                {'message': 'El conductor autenticado no tiene un perfil asociado.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        rutas = (
            Ruta.objects.select_related(
                'colegio', 'sede', 'furgon', 'conductor_perfil__usuario'
            )
            .prefetch_related(
                'estudiantes__apoderado__usuario', 'paradas_completadas',
                'estudiantes_abordados', 'estudiantes_entregados', 'estudiantes_ausentes',
            )
            .filter(
                conductor_perfil=perfil,
                estado__in=('activa', 'en_ruta', 'finalizada'),
            )
            .order_by('id')
        )

        en_ruta = list(rutas.filter(estado='en_ruta')[:2])
        if len(en_ruta) == 1:
            return Response(RutaSerializer(en_ruta[0]).data)
        if len(en_ruta) > 1:
            return Response(
                {'message': 'El conductor tiene más de una ruta marcada como en recorrido.'},
                status=status.HTTP_409_CONFLICT,
            )

        activas = list(rutas.filter(estado='activa')[:2])
        if len(activas) == 1:
            return Response(RutaSerializer(activas[0]).data)
        if len(activas) > 1:
            return Response(
                {
                    'message': (
                        'Tienes más de una ruta activa. El administrador debe dejar una sola '
                        'ruta operativa para evitar iniciar el recorrido incorrecto.'
                    )
                },
                status=status.HTTP_409_CONFLICT,
            )

        ultima_finalizada = rutas.filter(estado='finalizada').order_by('-finalizada_en', '-id').first()
        if ultima_finalizada:
            return Response(RutaSerializer(ultima_finalizada).data)

        if not rutas.exists():
            return Response(
                {'message': 'No tienes una ruta asignada actualmente.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(
            {'message': 'No tienes una ruta activa disponible.'},
            status=status.HTTP_404_NOT_FOUND,
        )


class RutaActualizarUbicacionView(APIView):
    """Recibe la posición GPS del conductor durante una ruta en curso."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        if request.user.rol != 'conductor':
            return Response(
                {'message': 'Solo el conductor puede actualizar la ubicación de la ruta.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        perfil = getattr(request.user, 'perfil_conductor', None)
        if not perfil:
            return Response(
                {'message': 'El conductor autenticado no tiene un perfil asociado.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            latitud = float(request.data.get('latitud'))
            longitud = float(request.data.get('longitud'))
            precision = request.data.get('precision_metros')
            precision = float(precision) if precision not in (None, '') else None
        except (TypeError, ValueError):
            return Response(
                {'message': 'La latitud, longitud o precisión no tienen un formato válido.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not -90 <= latitud <= 90 or not -180 <= longitud <= 180:
            return Response(
                {'message': 'Las coordenadas se encuentran fuera del rango permitido.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if precision is not None and (precision < 0 or precision > 100000):
            return Response(
                {'message': 'La precisión GPS no tiene un valor válido.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        rutas = Ruta.objects.filter(conductor_perfil=perfil, estado='en_ruta')
        ruta_id = request.data.get('ruta_id')
        if ruta_id:
            rutas = rutas.filter(pk=ruta_id)
        ruta = rutas.order_by('id').first()
        if not ruta:
            return Response(
                {'message': 'No existe una ruta en recorrido asignada al conductor.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        ruta.ultima_latitud = latitud
        ruta.ultima_longitud = longitud
        ruta.precision_gps_metros = precision
        ruta.ubicacion_actualizada_en = timezone.now()
        ruta.save(update_fields=[
            'ultima_latitud', 'ultima_longitud',
            'precision_gps_metros', 'ubicacion_actualizada_en',
        ])

        return Response({
            'message': 'Ubicación actualizada.',
            'ruta_id': ruta.id,
            'ubicacion_actualizada_en': ruta.ubicacion_actualizada_en,
        })


class RutaListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not es_administrador_rutas(request.user):
            return Response({'message': 'No tiene permisos para administrar rutas.'}, status=status.HTTP_403_FORBIDDEN)
        colegio_id = get_colegio_id_for_request(request)
        rutas = Ruta.objects.select_related(
            'colegio', 'sede', 'furgon', 'conductor_perfil__usuario'
        ).prefetch_related('estudiantes', 'paradas_completadas')
        if colegio_id:
            rutas = rutas.filter(colegio_id=colegio_id)
        return Response(RutaSerializer(rutas.order_by('-id'), many=True).data)

    def post(self, request):
        if not es_administrador_rutas(request.user):
            return Response({'message': 'No tiene permisos para crear rutas.'}, status=status.HTTP_403_FORBIDDEN)
        data = request.data.copy()
        colegio_id = get_colegio_id_for_request(request) or data.get('colegio') or data.get('colegio_id')
        if colegio_id:
            data['colegio'] = colegio_id
        serializer = RutaSerializer(data=data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class RutaDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get_object(self, request, pk):
        colegio_id = get_colegio_id_for_request(request)
        rutas = Ruta.objects.select_related(
            'colegio', 'sede', 'furgon', 'conductor_perfil__usuario'
        ).prefetch_related('estudiantes', 'paradas_completadas').filter(pk=pk)
        if colegio_id:
            rutas = rutas.filter(colegio_id=colegio_id)
        try:
            return rutas.get()
        except Ruta.DoesNotExist:
            raise Http404

    def get(self, request, pk):
        if not es_administrador_rutas(request.user):
            return Response({'message': 'No tiene permisos para administrar rutas.'}, status=status.HTTP_403_FORBIDDEN)
        return Response(RutaSerializer(self.get_object(request, pk)).data)

    def put(self, request, pk):
        if not es_administrador_rutas(request.user):
            return Response({'message': 'No tiene permisos para editar rutas.'}, status=status.HTTP_403_FORBIDDEN)
        ruta = self.get_object(request, pk)
        data = request.data.copy()
        colegio_id = get_colegio_id_for_request(request) or data.get('colegio') or data.get('colegio_id')
        if colegio_id:
            data['colegio'] = colegio_id
        serializer = RutaSerializer(ruta, data=data, partial=True, context={'request': request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    patch = put

    def delete(self, request, pk):
        if not es_administrador_rutas(request.user):
            return Response({'message': 'No tiene permisos para eliminar rutas.'}, status=status.HTTP_403_FORBIDDEN)
        ruta = self.get_object(request, pk)
        if ruta.estado == 'en_ruta':
            return Response({'message': 'No se puede eliminar una ruta en recorrido.'}, status=status.HTTP_400_BAD_REQUEST)
        estudiante_ids = list(ruta.estudiantes.values_list('id', flat=True))
        ruta.delete()
        sincronizar_conductor_de_estudiantes(estudiante_ids)
        return Response(status=status.HTTP_204_NO_CONTENT)


class RutaIniciarView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        ruta = obtener_ruta_operativa(request)
        if not ruta:
            return Response({'message': 'No existe una ruta autorizada para iniciar.'}, status=status.HTTP_404_NOT_FOUND)
        if ruta.estado == 'en_ruta':
            return Response({'message': 'La ruta ya se encuentra en recorrido.'}, status=status.HTTP_400_BAD_REQUEST)
        if ruta.estado == 'inactiva':
            return Response({'message': 'No se puede iniciar una ruta inactiva.'}, status=status.HTTP_400_BAD_REQUEST)
        if not ruta.conductor_perfil_id or not ruta.furgon_id:
            return Response({'message': 'La ruta debe tener conductor y furgón asignados.'}, status=status.HTTP_400_BAD_REQUEST)
        establecimiento = ruta.sede if ruta.sede_id else ruta.colegio
        if (establecimiento is None
                or establecimiento.latitud is None
                or establecimiento.longitud is None
                or not (establecimiento.direccion or '').strip()):
            return Response({'message': 'El colegio o sede de destino debe tener dirección y coordenadas.'}, status=status.HTTP_400_BAD_REQUEST)

        estudiantes = list(ruta.estudiantes.select_related('apoderado__usuario'))
        if not estudiantes:
            return Response({'message': 'La ruta debe tener al menos un estudiante asignado.'}, status=status.HTTP_400_BAD_REQUEST)
        if any(
            not estudiante.ubicacion_confirmada
            or estudiante.latitud is None
            or estudiante.longitud is None
            for estudiante in estudiantes
        ):
            return Response(
                {'message': 'Todos los estudiantes deben tener una ubicación confirmada.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(estudiantes) > ruta.furgon.capacidad:
            return Response({'message': 'La ruta supera la capacidad del furgón.'}, status=status.HTTP_400_BAD_REQUEST)

        # Posición del conductor al iniciar: con ella se ordena el recorrido desde el primer momento.
        try:
            latitud_inicio = float(request.data.get('latitud'))
            longitud_inicio = float(request.data.get('longitud'))
        except (TypeError, ValueError):
            latitud_inicio = longitud_inicio = None
        if latitud_inicio is not None and not (-90 <= latitud_inicio <= 90 and -180 <= longitud_inicio <= 180):
            latitud_inicio = longitud_inicio = None

        ruta.paradas_completadas.clear()
        ruta.estudiantes_ausentes.clear()
        ruta.estudiantes_entregados.clear()
        if ruta.sentido == 'hacia_colegio':
            # Quien ya subió antes de iniciar no necesita parada en su domicilio.
            ruta.paradas_completadas.add(
                *ruta.estudiantes_abordados.filter(id__in=[est.id for est in estudiantes])
            )
        ruta.estado = 'en_ruta'
        ruta.iniciada_en = timezone.now()
        ruta.finalizada_en = None
        ruta.ultima_latitud = latitud_inicio
        ruta.ultima_longitud = longitud_inicio
        ruta.precision_gps_metros = None
        ruta.ubicacion_actualizada_en = timezone.now() if latitud_inicio is not None else None
        ruta.save(update_fields=[
            'estado', 'iniciada_en', 'finalizada_en',
            'ultima_latitud', 'ultima_longitud',
            'precision_gps_metros', 'ubicacion_actualizada_en', 'updated_at',
        ])
        ruta.furgon.estado = 'en_ruta'
        ruta.furgon.save(update_fields=['estado', 'updated_at'])

        estudiantes_abordados = list(
            ruta.estudiantes_abordados.filter(id__in=[est.id for est in estudiantes])
            .select_related('apoderado__usuario')
        )
        notificados = notificar_inicio_ruta_agrupado(ruta, estudiantes_abordados)
        return Response({
            'message': 'Ruta iniciada exitosamente.',
            'ruta': RutaSerializer(ruta).data,
            'notificados': notificados,
        })


class RutaConfirmarParadaView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        ruta = obtener_ruta_operativa(request)
        if not ruta:
            return Response({'message': 'No existe una ruta autorizada.'}, status=status.HTTP_404_NOT_FOUND)
        if ruta.estado != 'en_ruta':
            return Response({'message': 'La ruta no se encuentra en recorrido.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            estudiante_id = int(request.data.get('estudiante_id'))
        except (TypeError, ValueError):
            return Response({'message': 'Debes indicar un estudiante válido.'}, status=status.HTTP_400_BAD_REQUEST)

        estudiante = ruta.estudiantes.filter(pk=estudiante_id).first()
        if not estudiante:
            return Response(
                {'message': 'El estudiante no pertenece a esta ruta.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ruta.paradas_completadas.add(estudiante)
        total = ruta.estudiantes.count()
        completadas = ruta.paradas_completadas.count()
        return Response({
            'message': 'Parada confirmada exitosamente.',
            'estudiante_id': estudiante.id,
            'completadas': completadas,
            'total': total,
            'todas_completadas': total > 0 and completadas == total,
        })


class RutaMarcarAusenteView(APIView):
    """En la ida, salta la parada de un estudiante que no se presentó y avisa a su apoderado."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        ruta = obtener_ruta_operativa(request)
        if not ruta:
            return Response({'message': 'No existe una ruta autorizada.'}, status=status.HTTP_404_NOT_FOUND)
        if ruta.estado != 'en_ruta':
            return Response({'message': 'La ruta no se encuentra en recorrido.'}, status=status.HTTP_400_BAD_REQUEST)
        if ruta.sentido != 'hacia_colegio':
            return Response(
                {'message': 'Solo se puede marcar ausencia en el recorrido de ida.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            estudiante_id = int(request.data.get('estudiante_id'))
        except (TypeError, ValueError):
            return Response({'message': 'Debes indicar un estudiante válido.'}, status=status.HTTP_400_BAD_REQUEST)

        estudiante = ruta.estudiantes.select_related('apoderado__usuario').filter(pk=estudiante_id).first()
        if not estudiante:
            return Response({'message': 'El estudiante no pertenece a esta ruta.'}, status=status.HTTP_400_BAD_REQUEST)
        if ruta.paradas_completadas.filter(pk=estudiante.pk).exists():
            return Response(
                {'message': 'La parada de este estudiante ya fue completada.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        resultado = registrar_ausencia(ruta, estudiante)
        notificacion = resultado.pop('notificacion', None)
        resultado['message'] = resultado['mensaje']
        resultado['notificado'] = notificacion is not None
        return Response(resultado)


class RutaFinalizarView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        ruta = obtener_ruta_operativa(request)
        if not ruta:
            return Response({'message': 'No existe una ruta autorizada para finalizar.'}, status=status.HTTP_404_NOT_FOUND)
        if ruta.estado != 'en_ruta':
            return Response({'message': 'La ruta no se encuentra en recorrido.'}, status=status.HTTP_400_BAD_REQUEST)

        if ruta.sentido == 'hacia_colegio':
            pendientes = ruta.estudiantes_abordados.exclude(
                pk__in=ruta.estudiantes_entregados.values('pk')
            )
            cantidad_pendientes = pendientes.count()
            if cantidad_pendientes:
                return Response({
                    'message': (
                        'Antes de finalizar, escanea el QR del delegado o inspector '
                        'del colegio para registrar la recepción de los estudiantes.'
                    ),
                    'requiere_recepcion_institucional': True,
                    'ruta_id': ruta.id,
                    'estudiantes_pendientes': cantidad_pendientes,
                }, status=status.HTTP_409_CONFLICT)

        ruta.estado = 'finalizada'
        ruta.finalizada_en = timezone.now()
        ruta.save(update_fields=['estado', 'finalizada_en', 'updated_at'])
        sincronizar_conductor_de_estudiantes(
            ruta.estudiantes.values_list('id', flat=True)
        )
        if ruta.furgon and ruta.furgon.estado == 'en_ruta':
            ruta.furgon.estado = 'disponible'
            ruta.furgon.save(update_fields=['estado', 'updated_at'])

        estudiantes_abordados = list(
            ruta.estudiantes_abordados.select_related('apoderado__usuario')
        )
        notificados = notificar_apoderados_de_estudiantes(
            estudiantes_abordados,
            titulo='Ruta finalizada',
            mensaje_template=f'La ruta {ruta.nombre} ha finalizado su recorrido.',
            tipo='ruta_finalizada',
        )
        ruta.estudiantes_abordados.clear()
        return Response({
            'message': 'Ruta finalizada exitosamente.',
            'ruta': RutaSerializer(ruta).data,
            'notificados': notificados,
        })
