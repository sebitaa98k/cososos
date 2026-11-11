from datetime import timedelta
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from usuarios.models import (
    CodigoQREntrega,
    DelegadoSede,
    Emergencia,
    Estudiante,
    PerfilDelegado,
    Ruta,
)
from usuarios.push_service import crear_y_despachar_notificacion
from usuarios.serializers import NotificacionSerializer, RutaSerializer
from usuarios.view_common import get_colegio_id_for_request
from usuarios.asignaciones import estudiantes_del_conductor
from usuarios.autorizaciones import autorizado_para_estudiante, estudiantes_autorizados_de, normalizar_rut
from usuarios.inasistencias import ids_no_asisten
from usuarios.push_service import notificar_delegados
from .auditoria import registrar_evento
from .abordaje import (
    faltan_paradas_antes_del_colegio,
    ordenar_entrega_vuelta,
    registrar_abordaje,
    registrar_entrega,
    ruta_en_curso_del_estudiante,
    ruta_iniciada_del_estudiante,
)
import json
from django.core import signing
from django.db import transaction
from usuarios.models import RegistroAbordaje


QR_SALT = 'rutas-seguras-entrega-v1'
QR_DURACION_SEGUNDOS = 300
QR_TIPOS = {
    'abordaje': 'RUTAS_SEGURAS_ABORDAJE',
    'entrega': 'RUTAS_SEGURAS_ENTREGA',
}
MENSAJE_QR_GENERAL_SOLO_IDA = (
    'El QR general de la persona autorizada solo sirve para subir en la ida. '
    'Para entregar, debe mostrar el QR de cada estudiante.'
)


MENSAJE_FALTAN_PARADAS = 'Aún faltan casas por pasar. El inspector recibe a los estudiantes al terminar el recorrido.'


def _vuelven_al_colegio(ruta):
    """En la vuelta, el inspector solo recibe a quienes nadie recibió en su casa."""
    return (
        ruta.sentido == 'desde_colegio'
        and ruta.estudiantes_no_recibidos.exclude(pk__in=ruta.estudiantes_entregados.values('pk')).exists()
    )


def qr_general_no_sirve_en_vuelta(codigo, persona):
    """Con más de un estudiante a su nombre, en la vuelta se entrega con el QR de cada uno."""
    return (
        not codigo.estudiante_id
        and isinstance(persona, PerfilDelegado)
        and persona.tipo_delegado != 'inspector'
        and len(estudiantes_autorizados_de(persona)) > 1
    )


def obtener_conductor_autenticado(request):
    if request.user.rol != 'conductor':
        return None
    return getattr(request.user, 'perfil_conductor', None)


def obtener_codigo_qr_firmado(qr_payload, bloquear=False, proposito_esperado=None):
    try:
        contenido = json.loads(qr_payload) if isinstance(qr_payload, str) else qr_payload
        token = contenido.get('token') if isinstance(contenido, dict) else None
        if (
            not isinstance(contenido, dict)
            or contenido.get('tipo') not in QR_TIPOS.values()
            or not token
        ):
            return None, 'El codigo QR no fue emitido por Rutas Seguras.'
        firmado = signing.loads(token, salt=QR_SALT, max_age=QR_DURACION_SEGUNDOS)
        proposito = firmado.get('proposito', 'entrega')
        if proposito not in QR_TIPOS or contenido.get('tipo') != QR_TIPOS[proposito]:
            return None, 'El codigo QR no fue emitido por Rutas Seguras.'
        if proposito_esperado and proposito != proposito_esperado:
            return None, f'El codigo QR no es valido para {proposito_esperado}.'
        queryset = CodigoQREntrega.objects.select_related(
            'usuario', 'estudiante', 'usuario__perfil_apoderado', 'usuario__perfil_delegado'
        )
        if bloquear:
            queryset = queryset.select_for_update()
        codigo = queryset.filter(pk=firmado.get('codigo_id')).first()
    except (ValueError, TypeError, signing.BadSignature, signing.SignatureExpired):
        return None, 'El codigo QR es invalido o ha expirado.'
    if not codigo or codigo.usado_en:
        return None, 'El codigo QR ya fue utilizado o no existe.'
    if codigo.expira_en <= timezone.now():
        return None, 'El codigo QR ha expirado.'
    return codigo, None


class GenerarQREntregaView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if request.user.rol not in ('apoderado', 'delegado'):
            return Response({'message': 'Solo apoderados y delegados pueden generar este QR.'}, status=403)

        proposito = request.data.get('proposito', 'entrega')
        if proposito not in QR_TIPOS:
            return Response({'message': 'El propósito solicitado para el QR no es válido.'}, status=400)

        estudiante = None
        estudiante_id = request.data.get('estudiante_id')
        if estudiante_id:
            delegado = getattr(request.user, 'perfil_delegado', None)
            if delegado and delegado.tipo_delegado != 'inspector' and proposito == 'entrega':
                estudiante = Estudiante.objects.filter(pk=estudiante_id).first()
                if not estudiante or not autorizado_para_estudiante(estudiante, delegado):
                    raise Http404
            elif not hasattr(request.user, 'perfil_apoderado'):
                return Response({'message': 'No puedes generar un QR individual.'}, status=403)
            else:
                estudiante = Estudiante.objects.filter(
                    pk=estudiante_id, apoderado=request.user.perfil_apoderado
                ).first()
                if not estudiante:
                    raise Http404
        if proposito == 'abordaje' and estudiante is None:
            return Response(
                {'message': 'El QR de abordaje debe identificar a un estudiante.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        expira_en = timezone.now() + timedelta(seconds=QR_DURACION_SEGUNDOS)
        codigo = CodigoQREntrega.objects.create(
            usuario=request.user, estudiante=estudiante, expira_en=expira_en
        )
        token = signing.dumps(
            {'codigo_id': str(codigo.id), 'proposito': proposito},
            salt=QR_SALT,
            compress=True,
        )
        return Response({
            'qr_payload': json.dumps({'tipo': QR_TIPOS[proposito], 'token': token}),
            'valido_hasta': int(expira_en.timestamp() * 1000),
            'duracion_segundos': QR_DURACION_SEGUNDOS,
            'proposito': proposito,
        }, status=201)

class RutaEscanearQRView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request):
        conductor_perfil = obtener_conductor_autenticado(request)
        if not conductor_perfil:
            return Response({'message': 'Solo un conductor autorizado puede registrar escaneos.'}, status=status.HTTP_403_FORBIDDEN)
        qr_payload = request.data.get('qr_payload')
        codigo, error = obtener_codigo_qr_firmado(
            qr_payload,
            bloquear=True,
            proposito_esperado='abordaje',
        )
        if error:
            return Response({'message': error}, status=status.HTTP_400_BAD_REQUEST)

        estudiante = codigo.estudiante
        if not estudiante or estudiante.apoderado.usuario_id != codigo.usuario_id:
            return Response({'message': 'El QR no identifica a un estudiante autorizado.'}, status=400)

        ruta = ruta_iniciada_del_estudiante(conductor_perfil, estudiante)
        if not ruta:
            return Response(
                {'message': 'El estudiante no pertenece a la ruta activa del conductor.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if ruta.estudiantes_abordados.filter(pk=estudiante.pk).exists():
            # El QR no se consume: queda disponible si se escaneó por error.
            siguiente_paso = (
                'Para entregarlo, escanea el QR del apoderado o de la persona autorizada.'
                if ruta.sentido == 'desde_colegio'
                else 'Este QR ya no es necesario: escanea el del estudiante que falta.'
            )
            return Response(
                {
                    'message': f'{estudiante.nombre} {estudiante.apellido} ya subió al furgón. {siguiente_paso}',
                    'ya_registrado': True,
                },
                status=status.HTTP_409_CONFLICT,
            )
        if ruta.sentido == 'desde_colegio':
            return Response(
                {'message': 'En la vuelta, si falla la biometría, la subida se valida con el QR del inspector.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        consumido = CodigoQREntrega.objects.filter(
            pk=codigo.pk,
            usado_en__isnull=True,
            expira_en__gt=timezone.now(),
        ).update(usado_en=timezone.now())
        if consumido != 1:
            return Response(
                {'message': 'El codigo QR ya fue utilizado o ha expirado.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        abordaje = registrar_abordaje(ruta, estudiante, metodo='qr')
        notificacion = abordaje.pop('notificacion', None)

        return Response({
            'message': abordaje['mensaje'],
            'estudiante': f"{estudiante.nombre} {estudiante.apellido}",
            'abordaje': abordaje,
            'notificacion': NotificacionSerializer(notificacion).data if notificacion else None
        }, status=status.HTTP_200_OK)


def _contexto_validacion_institucional(request, bloquear=False):
    conductor = obtener_conductor_autenticado(request)
    if not conductor:
        return None, ('Solo un conductor autorizado puede validar el abordaje.', 403)

    try:
        ruta_id = int(request.data.get('ruta_id'))
        estudiante_id = int(request.data.get('estudiante_id'))
    except (TypeError, ValueError):
        return None, ('La ruta y el estudiante son obligatorios.', 400)

    codigo, error = obtener_codigo_qr_firmado(
        request.data.get('qr_payload'),
        bloquear=bloquear,
        proposito_esperado='entrega',
    )
    if error:
        return None, (error, 400)
    if codigo.estudiante_id:
        return None, ('El QR debe pertenecer a un delegado institucional.', 400)

    delegado = getattr(codigo.usuario, 'perfil_delegado', None)
    if (
        not codigo.usuario.is_active
        or not delegado
        or delegado.tipo_delegado != 'inspector'
    ):
        return None, ('El QR no pertenece a un delegado institucional activo.', 403)

    rutas = Ruta.objects.select_related('colegio', 'sede', 'conductor_perfil').filter(
        pk=ruta_id,
        conductor_perfil=conductor,
        sentido='desde_colegio',
        estado__in=('activa', 'en_ruta'),
    )
    if bloquear:
        rutas = rutas.select_for_update()
    ruta = rutas.first()
    if not ruta:
        return None, ('La ruta seleccionada no admite validacion institucional de abordaje.', 400)

    estudiante = ruta.estudiantes.select_related('colegio', 'sede', 'apoderado').filter(
        pk=estudiante_id,
        colegio_id=ruta.colegio_id,
    ).first()
    if not estudiante:
        return None, ('El estudiante no pertenece a la ruta y colegio seleccionados.', 403)
    if delegado.colegio_id != ruta.colegio_id:
        return None, ('El delegado no corresponde al colegio de la ruta.', 403)

    sedes_delegado = DelegadoSede.objects.filter(delegado=delegado, activo=True)
    if sedes_delegado.exists() and not sedes_delegado.filter(
        sede_id=estudiante.sede_id
    ).exists():
        return None, ('El delegado no corresponde a la sede del estudiante.', 403)

    if ruta.estudiantes_abordados.filter(pk=estudiante.pk).exists():
        return None, ('El estudiante ya tiene un abordaje registrado en esta ruta.', 409)
    if ruta.reparto_iniciado_en:
        return None, ('El reparto ya comenzó: no pueden subir más estudiantes.', 409)

    return {
        'codigo': codigo,
        'ruta': ruta,
        'estudiante': estudiante,
        'delegado': delegado,
        'conductor': conductor,
    }, None


def _respuesta_contexto_institucional(contexto):
    ruta = contexto['ruta']
    estudiante = contexto['estudiante']
    delegado = contexto['delegado']
    return {
        'valido': True,
        'ruta': {'id': ruta.id, 'nombre': ruta.nombre, 'estado': ruta.estado},
        'estudiante': {
            'id': estudiante.id,
            'nombre': f'{estudiante.nombre} {estudiante.apellido}'.strip(),
            'rut': estudiante.rut,
            'curso': estudiante.curso,
        },
        'delegado': {
            'id': delegado.id,
            'nombre': delegado.usuario.get_full_name() or delegado.usuario.email,
            'rut': delegado.rut or '',
            'colegio': ruta.colegio.nombre if ruta.colegio_id else '',
            'sede': ruta.sede.nombre if ruta.sede_id else '',
        },
        'metodo_validacion': 'validacion_institucional',
    }


class RutaConsultarValidacionInstitucionalView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        contexto, error = _contexto_validacion_institucional(request)
        if error:
            mensaje, codigo_estado = error
            return Response({'valido': False, 'message': mensaje}, status=codigo_estado)
        return Response(_respuesta_contexto_institucional(contexto))


class RutaConfirmarAbordajeInstitucionalView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request):
        contexto, error = _contexto_validacion_institucional(request, bloquear=True)
        if error:
            mensaje, codigo_estado = error
            return Response({'message': mensaje}, status=codigo_estado)

        codigo = contexto['codigo']
        consumido = CodigoQREntrega.objects.filter(
            pk=codigo.pk,
            usado_en__isnull=True,
            expira_en__gt=timezone.now(),
        ).update(usado_en=timezone.now())
        if consumido != 1:
            return Response(
                {'message': 'El codigo QR ya fue utilizado o ha expirado.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        abordaje = registrar_abordaje(
            contexto['ruta'],
            contexto['estudiante'],
            metodo='validacion_institucional',
            delegado=contexto['delegado'],
        )
        notificacion = abordaje.pop('notificacion', None)
        registro = RegistroAbordaje.objects.filter(
            ruta=contexto['ruta'], estudiante=contexto['estudiante']
        ).first()
        return Response({
            'message': abordaje['mensaje'],
            'abordaje': abordaje,
            'registro_abordaje_id': registro.id,
            'metodo_validacion': registro.metodo_validacion,
            'delegado': _respuesta_contexto_institucional(contexto)['delegado'],
            'notificacion': NotificacionSerializer(notificacion).data if notificacion else None,
        })


class EmergenciaCrearView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        conductor_perfil = obtener_conductor_autenticado(request)

        if not conductor_perfil:
            return Response({'message': 'Solo conductores autorizados pueden reportar emergencias.'}, status=status.HTTP_403_FORBIDDEN)

        rutas_en_curso = Ruta.objects.select_related('colegio', 'furgon').filter(
            conductor_perfil=conductor_perfil,
            estado='en_ruta',
        )
        rutas_en_curso = list(rutas_en_curso.order_by('id')[:2])
        if not rutas_en_curso:
            return Response(
                {'message': 'Solo puedes reportar emergencias durante una ruta en curso.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(rutas_en_curso) > 1:
            return Response(
                {'message': 'Existe más de una ruta en curso para el conductor.'},
                status=status.HTTP_409_CONFLICT,
            )
        ruta = rutas_en_curso[0]
        if conductor_perfil.colegio_id and ruta.colegio_id != conductor_perfil.colegio_id:
            return Response(
                {'message': 'La ruta en curso no corresponde al colegio del conductor.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        if ruta.furgon_id and ruta.colegio_id and ruta.furgon.colegio_id not in (None, ruta.colegio_id):
            return Response(
                {'message': 'El furgón no corresponde al colegio de la ruta en curso.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        categoria = (request.data.get('categoria') or 'emergencia_ruta').strip()
        tipo_emergencia = (request.data.get('tipo_emergencia') or request.data.get('tipo') or 'Emergencia General').strip()
        descripcion = (request.data.get('descripcion') or request.data.get('detalle') or 'Situación reportada por el conductor').strip()
        estudiante_id = request.data.get('estudiante_id')

        # CASO A: Emergencia de Estudiante
        if categoria == 'emergencia_estudiante' or estudiante_id:
            if not estudiante_id:
                return Response({'message': 'Debe seleccionar un estudiante para emergencias individuales.'}, status=status.HTTP_400_BAD_REQUEST)

            estudiante = ruta.estudiantes.filter(id=estudiante_id, colegio_id=ruta.colegio_id).first()
            if not estudiante:
                return Response({'message': 'El estudiante seleccionado no pertenece a tu furgón o ruta activa.'}, status=status.HTTP_403_FORBIDDEN)

            emergencia_obj = Emergencia.objects.create(
                conductor=conductor_perfil,
                ruta=ruta,
                colegio=ruta.colegio,
                furgon=ruta.furgon,
                categoria='emergencia_estudiante',
                tipo_emergencia=tipo_emergencia,
                descripcion=descripcion,
                estudiante=estudiante
            )
            registrar_evento(
                ruta, 'emergencia', estudiante, metodo=tipo_emergencia, detalle=descripcion,
            )

            titulo_notif = f" Emergencia relacionada con {estudiante.nombre} {estudiante.apellido}"
            mensaje_notif = (
                f"Se ha reportado una emergencia relacionada con {estudiante.nombre} {estudiante.apellido}.\n"
                f"Tipo: {tipo_emergencia}\n"
                f"Descripción: {descripcion}"
            )

            crear_y_despachar_notificacion(
                apoderado=estudiante.apoderado,
                titulo=titulo_notif,
                mensaje=mensaje_notif,
                tipo="emergencia",
                estudiante=estudiante,
                ruta=ruta,
            )

            return Response({
                'message': f'Emergencia registrada para {estudiante.nombre} {estudiante.apellido}.',
                'emergencia_id': emergencia_obj.id,
                'estudiante': f"{estudiante.nombre} {estudiante.apellido}",
                'notificados': 1
            }, status=status.HTTP_200_OK)

        # CASO B: Emergencia en Ruta (Global)
        else:
            estudiantes_ruta = ruta.estudiantes.filter(colegio_id=ruta.colegio_id)
            if not estudiantes_ruta.exists():
                return Response({'message': 'No tienes estudiantes asignados para notificar.'}, status=status.HTTP_400_BAD_REQUEST)

            emergencia_obj = Emergencia.objects.create(
                conductor=conductor_perfil,
                ruta=ruta,
                colegio=ruta.colegio,
                furgon=ruta.furgon,
                categoria='emergencia_ruta',
                tipo_emergencia=tipo_emergencia,
                descripcion=descripcion
            )
            registrar_evento(ruta, 'emergencia', metodo=tipo_emergencia, detalle=descripcion)

            apoderados_unicos = set()
            for est in estudiantes_ruta:
                if est.apoderado:
                    apoderados_unicos.add(est.apoderado)

            titulo_notif = " Emergencia durante la ruta"
            mensaje_notif = (
                f"Se ha reportado una emergencia durante el recorrido de transporte escolar.\n"
                f"Tipo: {tipo_emergencia}\n"
                f"Descripción: {descripcion}"
            )

            cnt_notificados = 0
            for apod in apoderados_unicos:
                crear_y_despachar_notificacion(
                    apoderado=apod,
                    titulo=titulo_notif,
                    mensaje=mensaje_notif,
                    tipo="emergencia"
                )
                cnt_notificados += 1

            notificar_delegados(estudiantes_ruta, titulo_notif, mensaje_notif, 'emergencia', ruta)

            return Response({
                'message': 'Emergencia en ruta reportada y notificada exitosamente.',
                'emergencia_id': emergencia_obj.id,
                'notificados': cnt_notificados
            }, status=status.HTTP_200_OK)

class RutaEscaneoFacialView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        imagen_raw = request.data.get('imagen') or request.data.get('imagen_base64')
        modo = request.data.get('modo', 'abordar')
        confirmar = request.data.get('confirmar', False)

        if not imagen_raw:
            return Response({'message': 'Se requiere una imagen para procesar el escaneo facial.'}, status=status.HTTP_400_BAD_REQUEST)

        conductor_perfil = obtener_conductor_autenticado(request)

        if not conductor_perfil:
            return Response({'message': 'Acceso denegado. No se encontró perfil de conductor asociado.'}, status=status.HTTP_403_FORBIDDEN)

        from usuarios.face_recognition_service import procesar_identificacion_facial
        resultado = procesar_identificacion_facial(conductor_perfil, imagen_raw, modo=modo)

        if not resultado['coincidencia']:
            return Response(resultado, status=status.HTTP_200_OK)

        ruta_seleccionada = None
        estudiante_solicitado = request.data.get('estudiante_id')
        ruta_solicitada = request.data.get('ruta_id')
        if modo == 'abordar' and (estudiante_solicitado or ruta_solicitada):
            try:
                estudiante_solicitado = int(estudiante_solicitado)
                ruta_solicitada = int(ruta_solicitada)
            except (TypeError, ValueError):
                return Response({'message': 'La seleccion de ruta y estudiante no es valida.'}, status=400)
            ruta_seleccionada = Ruta.objects.filter(
                pk=ruta_solicitada,
                conductor_perfil=conductor_perfil,
                sentido='desde_colegio',
                estado__in=('activa', 'en_ruta'),
                estudiantes__id=estudiante_solicitado,
            ).first()
            if not ruta_seleccionada:
                return Response({'message': 'El estudiante no pertenece a la ruta seleccionada.'}, status=403)
            if resultado.get('estudiante_id') != estudiante_solicitado:
                resultado.update({
                    'coincidencia': False,
                    'evento_registrado': False,
                    'requiere_verificacion_alternativa': True,
                    'mensaje': 'El rostro no corresponde al estudiante seleccionado.',
                })
                return Response(resultado, status=status.HTTP_200_OK)

        if modo == 'entregar' and estudiante_solicitado:
            try:
                estudiante_solicitado = int(estudiante_solicitado)
            except (TypeError, ValueError):
                return Response({'message': 'La seleccion de estudiante no es valida.'}, status=400)
            if resultado.get('estudiante_id') != estudiante_solicitado:
                resultado.update({
                    'coincidencia': False,
                    'evento_registrado': False,
                    'requiere_verificacion_alternativa': True,
                    'mensaje': 'El rostro no corresponde al estudiante seleccionado.',
                })
                return Response(resultado, status=status.HTTP_200_OK)

        if confirmar:
            estudiante_id = resultado.get('estudiante_id')
            estudiante = estudiantes_del_conductor(conductor_perfil).filter(id=estudiante_id).first()

            if estudiante:
                notificacion = None
                if modo == 'abordar':
                    ruta = ruta_seleccionada or ruta_en_curso_del_estudiante(conductor_perfil, estudiante)
                    if not ruta:
                        return Response({'message': 'El estudiante no pertenece a una ruta activa.'}, status=400)
                    try:
                        abordaje = registrar_abordaje(ruta, estudiante, metodo='facial')
                    except ValueError as exc:
                        return Response({'message': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
                    notificacion = abordaje.pop('notificacion', None)
                    resultado['abordaje'] = abordaje
                else:
                    ruta = ruta_iniciada_del_estudiante(conductor_perfil, estudiante)
                    if not ruta:
                        return Response(
                            {'message': 'El estudiante no pertenece a la ruta activa del conductor.'},
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                    if ruta.sentido != 'desde_colegio':
                        return Response(
                            {'message': 'En la ida, la recepción se registra con el QR del inspector del colegio.'},
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                    try:
                        entrega = registrar_entrega(ruta, estudiante, None, 'facial')
                        notificacion = entrega.pop('notificacion', None)
                        resultado['entrega'] = entrega
                    except ValueError as exc:
                        return Response(
                            {'message': str(exc)},
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                resultado['evento_registrado'] = True
                resultado['notificacion'] = NotificacionSerializer(notificacion).data if notificacion else None

        return Response(resultado, status=status.HTTP_200_OK)

class RutaConsultarQREntregaView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        conductor = obtener_conductor_autenticado(request)
        if not conductor:
            return Response({'message': 'Solo un conductor autorizado puede validar el QR.'}, status=403)
        qr_payload = request.data.get('qr_payload') or request.data.get('texto_qr')
        codigo, error = obtener_codigo_qr_firmado(
            qr_payload, proposito_esperado='entrega'
        )
        if error:
            return Response({'message': error, 'valido': False}, status=400)

        usuario = codigo.usuario
        persona = None
        rol = ''
        if hasattr(usuario, 'perfil_apoderado'):
            persona = usuario.perfil_apoderado
            rol = 'Apoderado Titular'
        elif hasattr(usuario, 'perfil_delegado'):
            persona = usuario.perfil_delegado
            rol = 'Inspector Institucional' if persona.tipo_delegado == 'inspector' else 'Delegado Autorizado'
        if not persona:
            return Response({'message': 'El propietario del QR no esta autorizado.'}, status=400)

        rut = persona.rut or ''
        ruta = Ruta.objects.filter(conductor_perfil=conductor, estado='en_ruta').first()
        es_institucional = isinstance(persona, PerfilDelegado) and persona.tipo_delegado == 'inspector'
        # En la ida, la persona autorizada es quien manda al estudiante al furgón.
        abordaje_autorizado = (
            isinstance(persona, PerfilDelegado) and not es_institucional
            and bool(ruta) and ruta.sentido == 'hacia_colegio'
        )
        if ruta and ruta.sentido == 'desde_colegio' and qr_general_no_sirve_en_vuelta(codigo, persona):
            return Response({'message': MENSAJE_QR_GENERAL_SOLO_IDA, 'valido': False}, status=400)
        recibe_en_vuelta = es_institucional and bool(ruta) and _vuelven_al_colegio(ruta)
        if es_institucional and (
            not ruta or (ruta.sentido != 'hacia_colegio' and not recibe_en_vuelta)
            or persona.colegio_id != ruta.colegio_id
        ):
            return Response({'message': 'El QR institucional no corresponde a la ruta de ida de este colegio.'}, status=403)
        if es_institucional and faltan_paradas_antes_del_colegio(ruta):
            return Response({'message': MENSAJE_FALTAN_PARADAS, 'valido': False}, status=409)
        if ruta and not es_institucional and not abordaje_autorizado and ruta.sentido == 'hacia_colegio':
            return Response({'message': 'En la ida (casa → colegio) el apoderado no entrega estudiantes. Para registrar la subida, escanea el QR del estudiante.', 'valido': False}, status=400)
        estudiantes = ruta.estudiantes.all() if ruta else Estudiante.objects.none()
        if abordaje_autorizado:
            estudiantes = estudiantes.exclude(rutas_abordadas=ruta)
        else:
            # Solo se puede entregar a quien está a bordo y aún no fue entregado.
            estudiantes = estudiantes.filter(rutas_abordadas=ruta).exclude(rutas_entregadas=ruta)
        if codigo.estudiante_id:
            estudiantes = estudiantes.filter(pk=codigo.estudiante_id)

        autorizados = []
        for estudiante in estudiantes.select_related('apoderado'):
            if autorizado_para_estudiante(estudiante, persona):
                autorizados.append({
                    'id': estudiante.id,
                    'rut': estudiante.rut,
                    'nombre': f'{estudiante.nombre} {estudiante.apellido}',
                    'colegio': estudiante.colegio_id,
                    'curso': estudiante.curso,
                    'direccion': estudiante.direccion_completa,
                    'seleccionado': True,
                })
        if not autorizados:
            return Response(
                {'message': (
                    'Ningún estudiante autorizado por este QR falta por subir al furgón.'
                    if abordaje_autorizado
                    else 'Ningún estudiante autorizado por este QR está a bordo del furgón para ser entregado.'
                )},
                status=400,
            )
        return Response({
            'valido': True,
            'persona': {'id': persona.id, 'rut': rut, 'nombre': usuario.get_full_name() or usuario.email, 'rol': rol},
            'estudiantes': autorizados,
            'entrega_institucional': es_institucional,
            'abordaje_autorizado': abordaje_autorizado,
            'cantidad_estudiantes': len(autorizados),
        })


class RutaConfirmarEntregaMultipleView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request):
        estudiante_ids = request.data.get('estudiante_ids', [])
        qr_payload = request.data.get('qr_payload')

        if not estudiante_ids:
            return Response({'message': 'Debes seleccionar al menos un estudiante para confirmar la entrega.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            estudiante_ids = [int(estudiante_id) for estudiante_id in estudiante_ids]
        except (TypeError, ValueError):
            return Response({'message': 'La selección contiene estudiantes inválidos.'}, status=400)

        codigo, error = obtener_codigo_qr_firmado(
            qr_payload, bloquear=True, proposito_esperado='entrega'
        )
        if error:
            return Response({'message': error}, status=status.HTTP_400_BAD_REQUEST)

        persona_usuario = codigo.usuario
        persona_perfil = getattr(persona_usuario, 'perfil_apoderado', None) or getattr(persona_usuario, 'perfil_delegado', None)
        if not persona_perfil:
            return Response({'message': 'El propietario del QR no esta autorizado.'}, status=400)
        persona_nombre = persona_usuario.get_full_name() or persona_usuario.email

        conductor_perfil = obtener_conductor_autenticado(request)

        if not conductor_perfil:
            return Response({'message': 'Acceso denegado. No se encontro perfil de conductor.'}, status=status.HTTP_403_FORBIDDEN)

        ruta = (
            Ruta.objects.select_for_update()
            .filter(conductor_perfil=conductor_perfil, estado='en_ruta')
            .order_by('id')
            .first()
        )
        if not ruta:
            return Response({'message': 'El conductor no tiene una ruta en recorrido.'}, status=400)

        es_institucional = isinstance(persona_perfil, PerfilDelegado) and persona_perfil.tipo_delegado == 'inspector'
        if es_institucional and (
            (ruta.sentido != 'hacia_colegio' and not _vuelven_al_colegio(ruta))
            or persona_perfil.colegio_id != ruta.colegio_id
        ):
            return Response({'message': 'El inspector no corresponde a la ruta de ida de este colegio.'}, status=403)
        if es_institucional and faltan_paradas_antes_del_colegio(ruta):
            return Response({'message': MENSAJE_FALTAN_PARADAS}, status=409)
        abordaje_autorizado = (
            isinstance(persona_perfil, PerfilDelegado) and not es_institucional
            and ruta.sentido == 'hacia_colegio'
        )
        if ruta.sentido == 'desde_colegio' and qr_general_no_sirve_en_vuelta(codigo, persona_perfil):
            return Response({'message': MENSAJE_QR_GENERAL_SOLO_IDA}, status=400)
        if not es_institucional and not abordaje_autorizado and ruta.sentido == 'hacia_colegio':
            return Response({'message': 'En la ida (casa → colegio) el apoderado no entrega estudiantes. Para registrar la subida, escanea el QR del estudiante.'}, status=400)

        if es_institucional:
            esperados_ids = set(
                ruta.estudiantes.filter(rutas_abordadas=ruta)
                .exclude(rutas_entregadas=ruta)
                .values_list('id', flat=True)
            )
            if not esperados_ids:
                return Response({'message': 'No hay estudiantes a bordo pendientes de recepción.'}, status=400)
            if set(estudiante_ids) != esperados_ids:
                return Response({'message': 'La recepción institucional debe incluir a todos los estudiantes pendientes.'}, status=400)

        seleccionados = ruta.estudiantes.filter(id__in=estudiante_ids)
        if codigo.estudiante_id:
            seleccionados = seleccionados.filter(pk=codigo.estudiante_id)
        autorizados_ids = []
        for estudiante in seleccionados.select_related('apoderado'):
            if autorizado_para_estudiante(estudiante, persona_perfil):
                autorizados_ids.append(estudiante.id)
        if set(estudiante_ids) != set(autorizados_ids):
            return Response({'message': 'La seleccion contiene estudiantes no autorizados por este QR.'}, status=403)

        if abordaje_autorizado:
            if ruta.estudiantes_abordados.filter(id__in=estudiante_ids).exists():
                return Response({'message': 'Uno o más estudiantes ya subieron al furgón.'}, status=409)
            consumido = CodigoQREntrega.objects.filter(
                pk=codigo.pk, usado_en__isnull=True, expira_en__gt=timezone.now()
            ).update(usado_en=timezone.now())
            if consumido != 1:
                return Response({'message': 'El codigo QR ya fue utilizado o ha expirado.'}, status=400)
            abordajes = []
            for estudiante in seleccionados:
                abordaje = registrar_abordaje(ruta, estudiante, metodo='qr', delegado=persona_perfil)
                abordaje.pop('notificacion', None)
                abordajes.append(abordaje)
            return Response({
                'message': (
                    abordajes[0]['mensaje'] if len(abordajes) == 1
                    else f'{len(abordajes)} estudiantes subieron al furgón.'
                ),
                'abordajes': abordajes,
            }, status=status.HTTP_200_OK)

        # Antes de gastar el QR: una vez consumido no se puede volver a usar.
        if ruta.sentido == 'desde_colegio' and not ruta.reparto_iniciado_en:
            return Response({'message': 'Primero debes iniciar el reparto.'}, status=status.HTTP_400_BAD_REQUEST)

        abordados_ids = set(
            ruta.estudiantes_abordados.filter(id__in=estudiante_ids).values_list('id', flat=True)
        )
        if set(estudiante_ids) != abordados_ids:
            return Response(
                {'message': 'No se puede entregar un estudiante que no haya abordado.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if ruta.estudiantes_entregados.filter(id__in=estudiante_ids).exists():
            return Response({'message': 'Uno o más estudiantes ya fueron entregados.'}, status=400)
        if ruta.sentido == 'desde_colegio' and not es_institucional:
            try:
                estudiante_ids = ordenar_entrega_vuelta(ruta, estudiante_ids)
            except ValueError as exc:
                return Response({'message': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        consumido = CodigoQREntrega.objects.filter(
            pk=codigo.pk, usado_en__isnull=True, expira_en__gt=timezone.now()
        ).update(usado_en=timezone.now())
        if consumido != 1:
            return Response({'message': 'El codigo QR ya fue utilizado o ha expirado.'}, status=400)

        entregados_cnt = 0
        notificaciones_creadas = []

        seleccionados_por_id = {estudiante.id: estudiante for estudiante in seleccionados}
        entregas = []
        for est_id in estudiante_ids:
            estudiante = seleccionados_por_id[est_id]
            entrega = registrar_entrega(ruta, estudiante, persona_perfil, 'qr')
            notif = entrega.pop('notificacion', None)
            entregas.append(entrega)
            entregados_cnt += 1
            if notif:
                notificaciones_creadas.append(NotificacionSerializer(notif).data)

        if entregados_cnt == 0:
            return Response({'message': 'No se pudo registrar la entrega de ningún estudiante seleccionado.'}, status=status.HTTP_400_BAD_REQUEST)

        return Response({
            'message': f"Recepción confirmada: {entregados_cnt} estudiante(s)",
            'estudiantes_entregados': entregados_cnt,
            'entregas': entregas,
            'notificaciones': notificaciones_creadas
        }, status=status.HTTP_200_OK)


class SeguimientoView(APIView):
    """Entrega el recorrido y la última posición GPS reales de la ruta asociada."""

    permission_classes = [IsAuthenticated]

    @staticmethod
    def _ruta_prioritaria(rutas):
        for estado_ruta in ('en_ruta', 'activa', 'finalizada'):
            ruta = rutas.filter(estado=estado_ruta).order_by('-iniciada_en', '-id').first()
            if ruta:
                return ruta
        return rutas.order_by('-id').first()

    def get(self, request):
        user = request.user
        colegio_id = get_colegio_id_for_request(request)
        es_apoderado = hasattr(user, 'perfil_apoderado')
        estudiantes = Estudiante.objects.select_related(
            'apoderado__usuario', 'conductor__usuario', 'colegio', 'sede'
        )

        if es_apoderado:
            estudiantes = estudiantes.filter(apoderado=user.perfil_apoderado)
        elif hasattr(user, 'perfil_conductor'):
            estudiantes = estudiantes.filter(
                id__in=estudiantes_del_conductor(user.perfil_conductor).values('id')
            )
        elif hasattr(user, 'perfil_delegado'):
            perfil = user.perfil_delegado
            if perfil.tipo_delegado == 'inspector':
                sedes = perfil.sedes_responsable.filter(activo=True).values_list('sede_id', flat=True)
                estudiantes = estudiantes.filter(sede_id__in=sedes) if perfil.sedes_responsable.filter(activo=True).exists() else estudiantes.filter(colegio_id=perfil.colegio_id)
                estudiante_ids = list(estudiantes.values_list('id', flat=True))
            else:
                estudiante_ids = list(estudiantes.filter(
                    personas_autorizadas__perfil_delegado=perfil,
                    personas_autorizadas__activa=True,
                ).values_list('id', flat=True))
                delegado_rut = normalizar_rut(perfil.rut)
                estudiante_ids += [e.id for e in estudiantes.exclude(id__in=estudiante_ids)
                                   if delegado_rut and delegado_rut == normalizar_rut(e.rut_persona_autorizada)]
            estudiantes = Estudiante.objects.filter(id__in=estudiante_ids)
        else:
            return Response(
                {'message': 'El usuario no posee un perfil habilitado para seguimiento.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        if colegio_id and not es_apoderado:
            estudiantes = estudiantes.filter(colegio_id=colegio_id)

        if es_apoderado:
            estudiante_id = request.query_params.get('estudiante_id')
            if estudiante_id:
                try:
                    estudiante_id = int(estudiante_id)
                except (TypeError, ValueError):
                    estudiante_id = None
                estudiante = estudiantes.filter(pk=estudiante_id).first() if estudiante_id else None
                if not estudiante:
                    return Response(
                        {'message': 'Estudiante no encontrado.'},
                        status=status.HTTP_404_NOT_FOUND,
                    )
                estudiantes = estudiantes.filter(pk=estudiante.pk)
            elif estudiantes.count() > 1:
                return Response(
                    {'message': 'Debe seleccionar un estudiante para consultar su seguimiento.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        rutas = Ruta.objects.select_related(
            'colegio', 'sede', 'conductor_perfil__usuario', 'furgon'
        ).prefetch_related(
            'estudiantes__apoderado__usuario', 'paradas_completadas'
        ).filter(estudiantes__in=estudiantes).distinct()
        ruta = self._ruta_prioritaria(rutas)
        if not ruta:
            return Response(
                {'message': 'No existe una ruta asociada a los estudiantes del usuario.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        estudiante = estudiantes.filter(rutas=ruta).order_by('id').first()
        if not estudiante:
            return Response(
                {'message': 'No se encontró un estudiante asociado a esta ruta.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        conductor = ruta.conductor_perfil or estudiante.conductor
        conductor_usuario = conductor.usuario if conductor else None
        conductor_info = {
            'id': conductor.id if conductor else 0,
            'nombre': (
                conductor_usuario.get_full_name() or conductor_usuario.email
                if conductor_usuario else 'Conductor no asignado'
            ),
            'telefono': conductor.telefono if conductor else None,
        }

        estados = {
            'activa': 'no_iniciada',
            'en_ruta': 'en_camino',
            'finalizada': 'finalizada',
            'inactiva': 'pausada',
        }
        ruta_serializada = RutaSerializer(ruta).data
        tiene_gps = ruta.ultima_latitud is not None and ruta.ultima_longitud is not None
        completadas = set(ruta.paradas_completadas.values_list('id', flat=True))
        puntos_pendientes = [
            punto for punto in ruta_serializada.get('puntos_recorrido', [])
            if punto.get('tipo') != 'estudiante' or punto.get('id') not in completadas
        ]

        return Response({
            'estudiante': {
                'id': estudiante.id,
                'nombre': f'{estudiante.nombre} {estudiante.apellido}'.strip(),
                # Aviso del apoderado: hoy no usa el furgón en este tramo.
                'no_asiste_hoy': estudiante.id in ids_no_asisten(ruta),
            },
            'conductor': conductor_info,
            'ruta': {
                'id': ruta.id,
                'nombre': ruta.nombre,
                'estado': estados.get(ruta.estado, 'no_iniciada'),
                'puntos_recorrido': puntos_pendientes,
                'puntos_trazado': ruta_serializada.get('puntos_trazado', []),
            },
            'ubicacion': {
                'latitud': float(ruta.ultima_latitud) if tiene_gps else None,
                'longitud': float(ruta.ultima_longitud) if tiene_gps else None,
                'precision_metros': float(ruta.precision_gps_metros) if ruta.precision_gps_metros is not None else None,
                'ultima_actualizacion': (
                    ruta.ubicacion_actualizada_en.isoformat()
                    if ruta.ubicacion_actualizada_en else None
                ),
            },
            'llegada_estimada': None,
        })
