import logging
import os
from typing import List, Optional

import firebase_admin
from firebase_admin import messaging

from .models import PerfilApoderado, Estudiante, Notificacion, FCMToken

logger = logging.getLogger(__name__)


def obtener_firebase_app():
    """Inicializa Firebase de forma perezosa sin impedir el arranque local."""
    if not os.getenv('GOOGLE_APPLICATION_CREDENTIALS'):
        logger.warning(
            'FCM no configurado: falta GOOGLE_APPLICATION_CREDENTIALS. '
            'La notificacion se conservara solamente en la base de datos.'
        )
        return None

    try:
        return firebase_admin.get_app()
    except ValueError:
        try:
            return firebase_admin.initialize_app()
        except Exception as exc:
            logger.error('No fue posible inicializar Firebase Admin: %s', exc)
            return None


def _es_error_token_invalido(exc: Exception) -> bool:
    tipos_token_invalido = tuple(
        tipo for tipo in (
            getattr(messaging, 'UnregisteredError', None),
            getattr(messaging, 'SenderIdMismatchError', None),
        ) if isinstance(tipo, type)
    )
    if tipos_token_invalido and isinstance(exc, tipos_token_invalido):
        return True
    mensaje = str(exc).lower()
    return any(indicio in mensaje for indicio in (
        'unregistered', 'invalid-registration-token',
        'requested entity was not found', 'sender id mismatch',
    ))


def crear_y_despachar_notificacion(
    apoderado: Optional[PerfilApoderado],
    titulo: str,
    mensaje: str,
    tipo: str,
    estudiante: Optional[Estudiante] = None
) -> Optional[Notificacion]:
    """
    1. Registra la notificación en la base de datos de Django para el apoderado (si existe).
    2. Si el estudiante tiene un apoderado no pasado explícitamente, lo recupera de estudiante.apoderado.
    3. Notifica a los FCMTokens del apoderado y también a la persona delegada autorizada si existe.
    4. Maneja excepciones para evitar que errores en notificaciones rompan la acción del conductor.
    """
    if not apoderado and estudiante and hasattr(estudiante, 'apoderado'):
        apoderado = estudiante.apoderado

    notificacion = None
    if apoderado:
        try:
            notificacion = Notificacion.objects.create(
                apoderado=apoderado,
                destinatario=apoderado.usuario,
                estudiante=estudiante,
                titulo=titulo,
                mensaje=mensaje,
                tipo=tipo
            )
        except Exception as e:
            logger.error(f"Error registrando Notificacion en BD: {e}")

        try:
            fcm_tokens = FCMToken.objects.filter(usuario=apoderado.usuario, is_active=True)
            for token_obj in fcm_tokens:
                despachar_fcm_push(token_obj, titulo, mensaje, tipo, notificacion.id if notificacion else 0)
        except Exception as e:
            logger.error(f"Error despachando FCM Tokens para apoderado: {e}")

    # Notificar también a la persona autorizada (Delegado) si está registrada en el sistema
    if estudiante and estudiante.rut_persona_autorizada:
        try:
            rut_clean = estudiante.rut_persona_autorizada.replace('.', '').replace('-', '').upper()
            from .models import PerfilDelegado
            delegados = PerfilDelegado.objects.filter(rut__isnull=False)
            for del_obj in delegados:
                if del_obj.rut and del_obj.rut.replace('.', '').replace('-', '').upper() == rut_clean:
                    del_tokens = FCMToken.objects.filter(usuario=del_obj.usuario, is_active=True)
                    for t in del_tokens:
                        despachar_fcm_push(t, titulo, mensaje, tipo, notificacion.id if notificacion else 0)
        except Exception as e:
            logger.error(f"Error despachando notificación a delegado: {e}")

    return notificacion


def crear_y_despachar_notificacion_usuario(usuario, titulo, mensaje, tipo='aviso_sistema', estudiante=None):
    """Persiste y envía una notificación informativa a cualquier usuario."""
    notificacion = Notificacion.objects.create(
        destinatario=usuario, titulo=titulo, mensaje=mensaje,
        tipo=tipo, estudiante=estudiante,
    )
    for token_obj in FCMToken.objects.filter(usuario=usuario, is_active=True):
        despachar_fcm_push(token_obj, titulo, mensaje, tipo, notificacion.id)
    return notificacion


def despachar_fcm_push(
    token_obj: FCMToken,
    titulo: str,
    mensaje: str,
    tipo: str,
    notificacion_id: int
) -> bool:
    """
    Despacha la notificación Push al FCM Token.
    Si se detecta que el token caducó o fue anulado en el dispositivo,
    se desactiva automáticamente (is_active=False).
    """
    try:
        # Intenta usar firebase_admin si está configurado en el proyecto
        firebase_app = obtener_firebase_app()
        if firebase_app is None:
            return False

        message = messaging.Message(
            notification=messaging.Notification(
                title=titulo,
                body=mensaje,
            ),
            data={
                'notificacion_id': str(notificacion_id),
                'tipo': tipo,
                'click_action': 'FLUTTER_NOTIFICATION_CLICK'
            },
            token=token_obj.token,
        )
        messaging.send(message, app=firebase_app)
        logger.info(f"Push enviado exitosamente a {token_obj.usuario.email}")
        return True

    except ImportError as exc:
        logger.error('Firebase Admin no esta disponible: %s', exc)
        return False

    except Exception as exc:
        if _es_error_token_invalido(exc):
            logger.warning(f"Desactivando token de dispositivo inactivo/expirado para {token_obj.usuario.email}")
            token_obj.is_active = False
            token_obj.save(update_fields=['is_active'])
        else:
            logger.error(f"Error despachando Push a {token_obj.usuario.email}: {exc}")
        return False


def notificar_apoderados_de_estudiantes(
    estudiantes: List[Estudiante],
    titulo: str,
    mensaje_template: str,
    tipo: str
):
    """
    Notifica automáticamente a los apoderados de una lista de estudiantes.
    `mensaje_template` puede incluir `{nombre_estudiante}` si aplica.
    """
    apoderados_procesados = set()

    for est in estudiantes:
        apoderado = est.apoderado
        mensaje_personalizado = mensaje_template.format(
            nombre_estudiante=f"{est.nombre} {est.apellido}".strip()
        ) if '{nombre_estudiante}' in mensaje_template else mensaje_template

        crear_y_despachar_notificacion(
            apoderado=apoderado,
            titulo=titulo,
            mensaje=mensaje_personalizado,
            tipo=tipo,
            estudiante=est
        )
        apoderados_procesados.add(apoderado.id)

    return len(apoderados_procesados)


def notificar_inicio_ruta_agrupado(ruta, estudiantes):
    """Envia un solo aviso por apoderado con los hijos que abordaron esta ruta."""
    grupos = {}
    for estudiante in estudiantes:
        if estudiante.apoderado_id:
            grupos.setdefault(estudiante.apoderado_id, []).append(estudiante)

    for grupo in grupos.values():
        nombres = [f'{est.nombre} {est.apellido}'.strip() for est in grupo]
        if len(nombres) == 1:
            sujetos = nombres[0]
            mensaje = f'{sujetos} abordó el furgón y comenzó la ruta {ruta.nombre}.'
        else:
            sujetos = ', '.join(nombres[:-1]) + f' y {nombres[-1]}'
            mensaje = f'{sujetos} abordaron el furgón y comenzaron la ruta {ruta.nombre}.'

        crear_y_despachar_notificacion(
            apoderado=grupo[0].apoderado,
            titulo='Ruta iniciada',
            mensaje=mensaje,
            tipo='ruta_iniciada',
        )

    return len(grupos)
