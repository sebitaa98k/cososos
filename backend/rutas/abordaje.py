"""Abordaje de estudiantes durante el recorrido de ida (domicilio -> colegio).

En la ida, cada estudiante es una parada en orden. Cuando un estudiante sube
(verificado por rostro o QR) su parada queda completada automáticamente y el
conductor pasa al siguiente. Si sube alguien distinto al esperado, se acepta
igual, se saca su parada del recorrido y se avisa a su apoderado que subió
fuera de su domicilio.
"""
from django.db import transaction

from usuarios.inasistencias import anular_por_abordaje, ids_no_asisten
from django.utils import timezone
from usuarios.autorizaciones import autorizado_para_estudiante
from usuarios.models import RegistroAbordaje, RegistroEntrega, Ruta
from usuarios.optimizacion_rutas import estudiantes_en_orden
from usuarios.push_service import crear_y_despachar_notificacion

METODOS = {
    'facial': 'reconocimiento facial',
    'qr': 'código QR',
    'validacion_institucional': 'validación institucional',
}


def nombre_estudiante(estudiante):
    return f'{estudiante.nombre} {estudiante.apellido}'.strip()


def es_recorrido_de_ida(ruta):
    return ruta.sentido == 'hacia_colegio' and ruta.estado == 'en_ruta'


def ruta_en_curso_del_estudiante(conductor_perfil, estudiante):
    return Ruta.objects.filter(
        conductor_perfil=conductor_perfil,
        estudiantes=estudiante,
        estado__in=('activa', 'en_ruta'),
    ).order_by('id').first()


def ruta_iniciada_del_estudiante(conductor_perfil, estudiante):
    return Ruta.objects.filter(
        conductor_perfil=conductor_perfil,
        estudiantes=estudiante,
        estado='en_ruta',
    ).order_by('id').first()


def destino_entrega(ruta, estudiante):
    if ruta.sentido == 'hacia_colegio':
        establecimiento = ruta.sede if ruta.sede_id else ruta.colegio
        if establecimiento:
            return establecimiento.direccion_completa or establecimiento.nombre
        return ruta.destino_direccion or ruta.nombre
    return estudiante.direccion_completa or ruta.destino_direccion or ruta.nombre


def registrar_entrega(ruta, estudiante, receptor, metodo):
    """Autoriza, persiste y notifica una entrega por cualquier método."""
    autorizado = autorizado_para_estudiante(estudiante, receptor)
    if not autorizado:
        raise ValueError('La persona no está autorizada para recibir a este estudiante.')
    with transaction.atomic():
        ruta = Ruta.objects.select_for_update().select_related('colegio', 'sede', 'conductor_perfil').get(pk=ruta.pk)
        if ruta.estado != 'en_ruta':
            raise ValueError('La ruta no se encuentra en recorrido.')
        if not ruta.estudiantes.filter(pk=estudiante.pk).exists():
            raise ValueError('El estudiante no pertenece a la ruta activa del conductor.')
        if not ruta.estudiantes_abordados.filter(pk=estudiante.pk).exists():
            raise ValueError('No se puede entregar un estudiante que no haya abordado.')
        if ruta.estudiantes_entregados.filter(pk=estudiante.pk).exists():
            raise ValueError('El estudiante ya fue entregado.')

        ruta.estudiantes_entregados.add(estudiante)
        ruta.paradas_completadas.add(estudiante)

        destino = destino_entrega(ruta, estudiante)
        registro = RegistroEntrega.objects.create(
            estudiante=estudiante,
            conductor=ruta.conductor_perfil,
            ruta=ruta,
            colegio=ruta.colegio,
            persona_autorizada=autorizado['autorizacion'],
            perfil_delegado=autorizado['perfil'] if autorizado['tipo'] != 'apoderado' else None,
            tipo_receptor=autorizado['tipo'],
            receptor_nombre=autorizado['nombre'],
            receptor_rut=autorizado['rut'],
            metodo_validacion=metodo,
            destino=destino,
        )

    hora = timezone.localtime(registro.entregado_en).strftime('%H:%M')
    verbo = 'fue recibido por el delegado' if autorizado['tipo'] == 'delegado_institucional' else 'fue entregado a'
    mensaje = f"{nombre_estudiante(estudiante)} {verbo} {registro.receptor_nombre} en {destino} a las {hora}."
    notificacion = crear_y_despachar_notificacion(
        apoderado=estudiante.apoderado,
        titulo='Estudiante entregado',
        mensaje=mensaje,
        tipo='estudiante_llego',
        estudiante=estudiante,
    )

    return {
        'estudiante_id': estudiante.id,
        'estudiante_nombre': nombre_estudiante(estudiante),
        'estado': 'entregado',
        'entregado': True,
        'registro_entrega_id': registro.id,
        'receptor': registro.receptor_nombre,
        'tipo_receptor': registro.tipo_receptor,
        'metodo_validacion': registro.metodo_validacion,
        'destino': registro.destino,
        'notificacion': notificacion,
    }


def paradas_pendientes(ruta):
    """
    Estudiantes que aún no suben, en el mismo orden óptimo en que se muestran las paradas.
    Quienes tienen aviso de inasistencia del apoderado no son parte del recorrido.
    """
    completadas = set(ruta.paradas_completadas.values_list('id', flat=True))
    no_asisten = ids_no_asisten(ruta)
    return [
        estudiante for estudiante in estudiantes_en_orden(ruta)
        if estudiante.id not in completadas and estudiante.id not in no_asisten
    ]


def _aviso_al_apoderado_por_subida_con_aviso(estudiante, via):
    nombre = nombre_estudiante(estudiante)
    return crear_y_despachar_notificacion(
        apoderado=estudiante.apoderado,
        titulo='Subió al furgón',
        mensaje=(
            f'{nombre} subió al furgón (verificado por {via}) aunque habías avisado que hoy '
            'no lo usaría. Se anuló tu aviso de inasistencia.'
        ),
        tipo='estudiante_abordo',
        estudiante=estudiante,
    )


def info_parada(estudiante):
    if estudiante is None:
        return None
    return {
        'estudiante_id': estudiante.id,
        'estudiante_nombre': nombre_estudiante(estudiante),
        'direccion': estudiante.direccion_completa,
    }


def resumen_siguiente(ruta, pendientes=None):
    pendientes = paradas_pendientes(ruta) if pendientes is None else pendientes
    siguiente = pendientes[0] if pendientes else None
    return {
        'siguiente_parada': info_parada(siguiente),
        'todas_completadas': siguiente is None,
        'destino': (ruta.sede.nombre if ruta.sede_id else (ruta.colegio.nombre if ruta.colegio_id else '')),
    }


def texto_siguiente(resumen):
    siguiente = resumen['siguiente_parada']
    if siguiente:
        return f"Siguiente: {siguiente['estudiante_nombre']}."
    destino = resumen.get('destino')
    return f'Dirigiéndose al colegio{f" ({destino})" if destino else ""}.'


def _registrar_auditoria_abordaje(ruta, estudiante, metodo, delegado=None):
    if not ruta.conductor_perfil_id or not ruta.colegio_id:
        raise ValueError('La ruta debe tener conductor y colegio para registrar el abordaje.')
    registro, _ = RegistroAbordaje.objects.get_or_create(
        ruta=ruta,
        estudiante=estudiante,
        defaults={
            'conductor': ruta.conductor_perfil,
            'colegio': ruta.colegio,
            'delegado': delegado,
            'metodo_validacion': metodo,
        },
    )
    return registro


def registrar_abordaje(ruta, estudiante, metodo='facial', delegado=None):
    """
    Registra que el estudiante subió al furgón. En la ida además completa su
    parada, detecta si subió fuera de su domicilio y avisa a su apoderado.
    Devuelve el resumen que la app del conductor muestra en pantalla.
    """
    nombre = nombre_estudiante(estudiante)

    via = METODOS.get(metodo, metodo)

    if not es_recorrido_de_ida(ruta):
        # Vuelta, o ruta aún no iniciada: se mantiene el registro simple de abordaje.
        with transaction.atomic():
            ruta = Ruta.objects.select_for_update().select_related(
                'colegio', 'conductor_perfil'
            ).get(pk=ruta.pk)
            if ruta.estudiantes_abordados.filter(pk=estudiante.pk).exists():
                return {
                    'mensaje': f'{nombre} ya había subido al furgón.',
                    'estudiante_id': estudiante.id,
                    'estudiante_nombre': nombre,
                    'fuera_de_domicilio': False,
                    'tenia_aviso_inasistencia': False,
                    'ya_registrado': True,
                    'siguiente_parada': None,
                    'todas_completadas': False,
                    'notificacion': None,
                }
            ruta.estudiantes_abordados.add(estudiante)
            _registrar_auditoria_abordaje(ruta, estudiante, metodo, delegado)
            tenia_aviso = anular_por_abordaje(ruta, estudiante)
        notificacion = _aviso_al_apoderado_por_subida_con_aviso(estudiante, via) if tenia_aviso else None
        aviso = ' Tenía aviso de inasistencia: se anuló y se avisó a su apoderado.' if tenia_aviso else ''
        return {
            'mensaje': f'{nombre} subió al furgón.{aviso}',
            'estudiante_id': estudiante.id,
            'estudiante_nombre': nombre,
            'fuera_de_domicilio': False,
            'tenia_aviso_inasistencia': tenia_aviso,
            'ya_registrado': False,
            'siguiente_parada': None,
            'todas_completadas': False,
            'notificacion': notificacion,
        }

    with transaction.atomic():
        # Bloquea la ruta para que dos escaneos simultáneos no calculen mal la siguiente parada.
        ruta = Ruta.objects.select_for_update().select_related('colegio', 'sede').get(pk=ruta.pk)
        pendientes = paradas_pendientes(ruta)
        ids_pendientes = {pendiente.id for pendiente in pendientes}

        if estudiante.id not in ids_pendientes and ruta.estudiantes_abordados.filter(pk=estudiante.pk).exists():
            resumen = resumen_siguiente(ruta, pendientes)
            return {
                'mensaje': f'{nombre} ya había subido al furgón. {texto_siguiente(resumen)}',
                'estudiante_id': estudiante.id,
                'estudiante_nombre': nombre,
                'fuera_de_domicilio': False,
                'ya_registrado': True,
                **resumen,
            }

        esperado = pendientes[0] if pendientes else None
        # También es "fuera de domicilio" si se había marcado ausente y luego sube en otro punto.
        fuera_de_domicilio = esperado is None or esperado.id != estudiante.id

        ruta.estudiantes_abordados.add(estudiante)
        ruta.paradas_completadas.add(estudiante)
        ruta.estudiantes_ausentes.remove(estudiante)
        _registrar_auditoria_abordaje(ruta, estudiante, metodo, delegado)
        # Si el apoderado había avisado que no asistiría, el rostro/QR confirma que sí está.
        tenia_aviso = anular_por_abordaje(ruta, estudiante)
        pendientes = [pendiente for pendiente in pendientes if pendiente.id != estudiante.id]
        resumen = resumen_siguiente(ruta, pendientes)

    if tenia_aviso:
        notificacion = _aviso_al_apoderado_por_subida_con_aviso(estudiante, via)
        return {
            'mensaje': (
                f'{nombre} subió. Tenía aviso de inasistencia: se anuló y se avisó a su apoderado. '
                f'{texto_siguiente(resumen)}'
            ),
            'estudiante_id': estudiante.id,
            'estudiante_nombre': nombre,
            'fuera_de_domicilio': fuera_de_domicilio,
            'tenia_aviso_inasistencia': True,
            'ya_registrado': False,
            'notificacion': notificacion,
            **resumen,
        }

    if fuera_de_domicilio:
        titulo = 'Subió fuera de su domicilio'
        mensaje_apoderado = (
            f'{nombre} subió al furgón fuera de su domicilio (verificado por {via}). '
            'El conductor ya no pasará por su casa.'
        )
    else:
        titulo = 'Estudiante abordó'
        mensaje_apoderado = f'{nombre} subió al furgón en su domicilio (verificado por {via}).'

    notificacion = crear_y_despachar_notificacion(
        apoderado=estudiante.apoderado,
        titulo=titulo,
        mensaje=mensaje_apoderado,
        tipo='estudiante_abordo',
        estudiante=estudiante,
    )

    aviso = ' Se avisó a su apoderado que subió fuera de su domicilio.' if fuera_de_domicilio else ''
    return {
        'mensaje': f'{nombre} subió.{aviso} {texto_siguiente(resumen)}',
        'estudiante_id': estudiante.id,
        'estudiante_nombre': nombre,
        'fuera_de_domicilio': fuera_de_domicilio,
        'tenia_aviso_inasistencia': False,
        'ya_registrado': False,
        'notificacion': notificacion,
        **resumen,
    }


def registrar_ausencia(ruta, estudiante):
    """El estudiante no salió a tiempo: se salta su parada y se avisa a su apoderado."""
    nombre = nombre_estudiante(estudiante)
    with transaction.atomic():
        ruta = Ruta.objects.select_for_update().select_related('colegio', 'sede').get(pk=ruta.pk)
        ruta.paradas_completadas.add(estudiante)
        ruta.estudiantes_ausentes.add(estudiante)
        resumen = resumen_siguiente(ruta)

    notificacion = crear_y_despachar_notificacion(
        apoderado=estudiante.apoderado,
        titulo='No se presentó al furgón',
        mensaje=(
            f'El conductor pasó por el domicilio de {nombre} y no se presentó. '
            'El furgón continuó su recorrido.'
        ),
        tipo='estudiante_ausente',
        estudiante=estudiante,
    )
    return {
        'mensaje': f'{nombre} marcado como ausente. {texto_siguiente(resumen)}',
        'estudiante_id': estudiante.id,
        'estudiante_nombre': nombre,
        'notificacion': notificacion,
        **resumen,
    }
