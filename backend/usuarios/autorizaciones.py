def normalizar_rut(rut):
    return (rut or '').replace('.', '').replace('-', '').upper().strip()


def autorizado_para_estudiante(estudiante, perfil):
    from .models import DelegadoSede, PerfilApoderado, PerfilDelegado, PersonaAutorizada

    if isinstance(perfil, PerfilApoderado):
        if estudiante.apoderado_id == perfil.id:
            return {'tipo': 'apoderado', 'nombre': perfil.usuario.get_full_name() or perfil.usuario.email,
                    'rut': perfil.rut or '', 'perfil': perfil, 'autorizacion': None}
        return None
    if not isinstance(perfil, PerfilDelegado):
        return None
    nombre = perfil.usuario.get_full_name() or perfil.usuario.email
    if perfil.tipo_delegado == 'inspector':
        if perfil.colegio_id != estudiante.colegio_id:
            return None
        sedes = DelegadoSede.objects.filter(delegado=perfil, activo=True)
        if sedes.exists() and not sedes.filter(sede_id=estudiante.sede_id).exists():
            return None
        return {'tipo': 'delegado_institucional', 'nombre': nombre, 'rut': perfil.rut or '',
                'perfil': perfil, 'autorizacion': None}
    autorizacion = PersonaAutorizada.objects.filter(
        estudiante=estudiante, apoderado=estudiante.apoderado, colegio_id=estudiante.colegio_id,
        activa=True,
    ).filter(rut=perfil.rut).first()
    if not autorizacion:
        rut = normalizar_rut(perfil.rut)
        autorizacion = next((item for item in estudiante.personas_autorizadas.filter(activa=True)
                             if normalizar_rut(item.rut) == rut), None)
    if not autorizacion and normalizar_rut(estudiante.rut_persona_autorizada) == normalizar_rut(perfil.rut):
        autorizacion, _ = PersonaAutorizada.objects.get_or_create(
            estudiante=estudiante,
            rut=estudiante.rut_persona_autorizada,
            defaults={
                'apoderado': estudiante.apoderado, 'colegio': estudiante.colegio,
                'perfil_delegado': perfil,
                'nombre': estudiante.persona_autorizada or nombre,
            },
        )
    if not autorizacion:
        return None
    if autorizacion.perfil_delegado_id != perfil.id:
        autorizacion.perfil_delegado = perfil
        autorizacion.save(update_fields=['perfil_delegado', 'updated_at'])
    return {'tipo': 'persona_autorizada', 'nombre': autorizacion.nombre or nombre,
            'rut': autorizacion.rut, 'perfil': perfil, 'autorizacion': autorizacion}


def perfiles_receptores_autorizados(estudiante):
    from .models import DelegadoSede, PerfilDelegado
    perfiles = []
    vistos = set()
    for autorizado in estudiante.personas_autorizadas.filter(activa=True).select_related('perfil_delegado'):
        perfil = autorizado.perfil_delegado
        if perfil and perfil.id not in vistos:
            perfiles.append(perfil); vistos.add(perfil.id)
    rut_legacy = normalizar_rut(estudiante.rut_persona_autorizada)
    if rut_legacy:
        for perfil in PerfilDelegado.objects.filter(tipo_delegado='autorizado'):
            if normalizar_rut(perfil.rut) == rut_legacy and perfil.id not in vistos:
                perfiles.append(perfil); vistos.add(perfil.id)
    inspectores = PerfilDelegado.objects.filter(tipo_delegado='inspector', colegio_id=estudiante.colegio_id)
    for perfil in inspectores:
        sedes = DelegadoSede.objects.filter(delegado=perfil, activo=True)
        if (not sedes.exists() or sedes.filter(sede_id=estudiante.sede_id).exists()) and perfil.id not in vistos:
            perfiles.append(perfil); vistos.add(perfil.id)
    return perfiles


def notificar_actualizacion_autorizados(estudiante):
    from .models import Ruta
    from .push_service import crear_y_despachar_notificacion_usuario
    rutas = Ruta.objects.filter(
        estudiantes=estudiante, estado__in=('activa', 'en_ruta'),
        colegio_id=estudiante.colegio_id,
        conductor_perfil__isnull=False,
    ).select_related('conductor_perfil__usuario').distinct()
    for ruta in rutas:
        crear_y_despachar_notificacion_usuario(
            ruta.conductor_perfil.usuario,
            'Personas autorizadas actualizadas',
            f'Se actualizó la información de recepción de {estudiante.nombre} {estudiante.apellido} para la ruta {ruta.nombre}.',
            estudiante=estudiante,
        )
