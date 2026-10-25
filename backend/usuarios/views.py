from .view_common import *  # noqa: F401,F403
from datetime import datetime, time
from zoneinfo import ZoneInfo

from django.db.models import Exists, OuterRef

from .asignaciones import ESTADOS_RUTA_VIGENTE
from .models import PersonaAutorizada

class DashboardStatsView(APIView):
    permission_classes = [IsAdministrador]

    def get(self, request):
        colegio_id = get_colegio_id_for_request(request)

        estudiantes_qs = Estudiante.objects.all()
        conductores_qs = Usuario.objects.filter(rol='conductor')
        apoderados_qs = Usuario.objects.filter(rol='apoderado', is_superuser=False, is_staff=False)
        furgones_qs = Furgon.objects.all()
        rutas_qs = Ruta.objects.all()

        if colegio_id:
            estudiantes_qs = estudiantes_qs.filter(colegio_id=colegio_id)
            conductores_qs = conductores_qs.filter(colegio_id=colegio_id)
            apoderados_qs = apoderados_qs.filter(colegio_id=colegio_id)
            furgones_qs = furgones_qs.filter(colegio_id=colegio_id)
            rutas_qs = rutas_qs.filter(colegio_id=colegio_id)

        data = {
            'estudiantes': estudiantes_qs.count(),
            'conductores': conductores_qs.count(),
            'apoderados': apoderados_qs.count(),
            'furgones': furgones_qs.count(),
            'rutas': rutas_qs.count()
        }

        # Para consultas en contexto de colegio (admin_colegio o filtro por colegio), incluir alertas operativas del colegio
        if colegio_id:
            delegados_qs = queryset_usuarios_por_colegio(
                Usuario.objects.filter(rol='delegado', is_superuser=False, is_staff=False),
                colegio_id,
                'delegado',
            )

            zona_santiago = ZoneInfo('America/Santiago')
            hoy_santiago = timezone.now().astimezone(zona_santiago).date()
            inicio_dia = datetime.combine(hoy_santiago, time.min, tzinfo=zona_santiago)
            fin_dia = datetime.combine(hoy_santiago, time.max, tzinfo=zona_santiago)

            rutas_en_recorrido = rutas_qs.filter(estado='en_ruta')
            estudiantes_a_bordo = Estudiante.objects.filter(
                rutas_abordadas__in=rutas_en_recorrido,
                colegio_id=colegio_id,
            ).distinct().count()
            recorridos_completados = rutas_qs.filter(
                finalizada_en__range=(inicio_dia, fin_dia),
            ).count()
            incidencias_hoy = Emergencia.objects.filter(
                conductor__colegio_id=colegio_id,
                creado_en__range=(inicio_dia, fin_dia),
            ).count()

            data['colegio_nombre'] = Colegio.objects.filter(
                pk=colegio_id,
            ).values_list('nombre', flat=True).first()
            data['delegados'] = delegados_qs.count()
            data['operacion_hoy'] = {
                'rutas_en_recorrido': rutas_en_recorrido.count(),
                'estudiantes_a_bordo': estudiantes_a_bordo,
                'recorridos_completados': recorridos_completados,
                'incidencias': incidencias_hoy,
            }

            embeddings = estudiantes_qs.values_list('embedding_facial', flat=True)
            sin_biometria = sum(1 for emb in embeddings if not (emb and len(emb) == 128))

            rutas_vigentes_con_conductor = Ruta.objects.filter(
                estudiantes=OuterRef('pk'),
                estado__in=ESTADOS_RUTA_VIGENTE,
                conductor_perfil__isnull=False,
            )
            sin_conductor = estudiantes_qs.annotate(
                tiene_conductor_vigente=Exists(rutas_vigentes_con_conductor),
            ).filter(tiene_conductor_vigente=False).count()

            personas_autorizadas_activas = PersonaAutorizada.objects.filter(
                estudiante=OuterRef('pk'),
                activa=True,
            )
            datos_incompletos = estudiantes_qs.annotate(
                tiene_persona_autorizada=Exists(personas_autorizadas_activas),
            ).filter(
                Q(tiene_persona_autorizada=False) |
                Q(direccion_principal__isnull=True) | Q(direccion_principal='') |
                Q(ubicacion_confirmada=False) |
                Q(latitud__isnull=True) | Q(longitud__isnull=True)
            ).count()

            rutas_vigentes_del_furgon = Ruta.objects.filter(
                furgon=OuterRef('pk'),
                estado__in=ESTADOS_RUTA_VIGENTE,
                conductor_perfil__isnull=False,
            )
            furgones_sin_conductor = furgones_qs.annotate(
                tiene_conductor_vigente=Exists(rutas_vigentes_del_furgon),
            ).filter(tiene_conductor_vigente=False).count()

            rutas_sin_conductor = rutas_qs.filter(conductor_perfil__isnull=True).count()

            data['alertas'] = {
                'estudiantes_sin_biometria': sin_biometria,
                'estudiantes_sin_conductor': sin_conductor,
                'estudiantes_datos_incompletos': datos_incompletos,
                'furgones_sin_conductor': furgones_sin_conductor,
                'rutas_sin_conductor': rutas_sin_conductor,
            }

        # En modo global (sin colegio_id), incluir conteo total de colegios registrados
        if not colegio_id:
            data['colegios'] = Colegio.objects.count()

        return Response(data, status=status.HTTP_200_OK)
