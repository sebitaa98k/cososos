from .view_common import *  # noqa: F401,F403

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
            embeddings = estudiantes_qs.values_list('embedding_facial', flat=True)
            sin_biometria = sum(1 for emb in embeddings if not (emb and len(emb) == 128))

            sin_conductor = estudiantes_qs.filter(conductor__isnull=True).count()

            datos_incompletos = estudiantes_qs.filter(
                Q(persona_autorizada__isnull=True) | Q(persona_autorizada='') |
                Q(rut_persona_autorizada__isnull=True) | Q(rut_persona_autorizada='') |
                Q(direccion_principal='')
            ).count()

            furgones_sin_conductor = furgones_qs.filter(
                Q(conductor_asignado__isnull=True) | Q(conductor_asignado='')
            ).count()

            rutas_sin_conductor = rutas_qs.filter(
                Q(conductor__isnull=True) | Q(conductor='')
            ).count()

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

