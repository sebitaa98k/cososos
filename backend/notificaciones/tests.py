from unittest.mock import patch

from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from usuarios.models import FCMToken, Notificacion, PerfilApoderado, Usuario
from usuarios.push_service import crear_y_despachar_notificacion


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class NotificacionesFCMTests(APITestCase):
    def setUp(self):
        self.usuario = Usuario.objects.create_user(
            username='apoderado-fcm', email='apoderado-fcm@example.com',
            password='test1234', rol='apoderado',
        )
        self.apoderado = PerfilApoderado.objects.create(
            usuario=self.usuario, rut='11.111.111-1',
        )
        self.otro_usuario = Usuario.objects.create_user(
            username='otro-fcm', email='otro-fcm@example.com',
            password='test1234', rol='apoderado',
        )
        self.otro_apoderado = PerfilApoderado.objects.create(
            usuario=self.otro_usuario, rut='22.222.222-2',
        )

    def crear_notificacion(self):
        return crear_y_despachar_notificacion(
            apoderado=self.apoderado,
            titulo='Abordaje confirmado',
            mensaje='El estudiante abordo el furgon.',
            tipo='estudiante_abordo',
        )

    @patch('usuarios.push_service.messaging.send')
    @patch('usuarios.push_service.obtener_firebase_app', return_value=object())
    def test_guarda_notificacion_e_intenta_enviar_fcm(self, _firebase_app, enviar):
        FCMToken.objects.create(usuario=self.usuario, token='token-activo')

        notificacion = self.crear_notificacion()

        self.assertTrue(Notificacion.objects.filter(pk=notificacion.pk).exists())
        enviar.assert_called_once()
        self.assertEqual(enviar.call_args.args[0].token, 'token-activo')

    @patch('usuarios.push_service.messaging.send')
    @patch('usuarios.push_service.obtener_firebase_app', return_value=object())
    def test_push_va_al_canal_de_avisos_con_prioridad_alta(self, _firebase_app, enviar):
        # Canal de importancia alta en la app: el aviso aparece flotando (heads-up), no solo en la barra.
        FCMToken.objects.create(usuario=self.usuario, token='token-activo')

        self.crear_notificacion()

        android = enviar.call_args.args[0].android
        self.assertEqual(android.priority, 'high')
        self.assertEqual(android.notification.channel_id, 'avisos_rutas')

    @patch('usuarios.push_service.messaging.send', side_effect=RuntimeError('FCM no disponible'))
    @patch('usuarios.push_service.obtener_firebase_app', return_value=object())
    def test_fallo_firebase_conserva_notificacion(self, _firebase_app, _enviar):
        FCMToken.objects.create(usuario=self.usuario, token='token-con-fallo')

        notificacion = self.crear_notificacion()

        self.assertIsNotNone(notificacion)
        self.assertTrue(Notificacion.objects.filter(pk=notificacion.pk).exists())

    @patch('usuarios.push_service.messaging.send')
    @patch('usuarios.push_service.obtener_firebase_app', return_value=object())
    def test_solo_envia_a_tokens_activos_del_usuario(self, _firebase_app, enviar):
        FCMToken.objects.create(usuario=self.usuario, token='token-activo')
        FCMToken.objects.create(usuario=self.usuario, token='token-inactivo', is_active=False)
        FCMToken.objects.create(usuario=self.otro_usuario, token='token-ajeno')

        self.crear_notificacion()

        self.assertEqual(enviar.call_count, 1)
        self.assertEqual(enviar.call_args.args[0].token, 'token-activo')

    @patch(
        'usuarios.push_service.messaging.send',
        side_effect=RuntimeError('Requested entity was not found'),
    )
    @patch('usuarios.push_service.obtener_firebase_app', return_value=object())
    def test_token_invalido_queda_inactivo(self, _firebase_app, _enviar):
        token = FCMToken.objects.create(usuario=self.usuario, token='token-vencido')

        self.crear_notificacion()

        token.refresh_from_db()
        self.assertFalse(token.is_active)

    def test_usuario_no_puede_desactivar_token_ajeno(self):
        token = FCMToken.objects.create(usuario=self.otro_usuario, token='token-ajeno')
        self.client.force_authenticate(self.usuario)

        response = self.client.delete(
            reverse('fcm-token-register'), {'token': token.token}, format='json'
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        token.refresh_from_db()
        self.assertTrue(token.is_active)

    def test_usuario_puede_desactivar_token_propio(self):
        token = FCMToken.objects.create(usuario=self.usuario, token='token-propio')
        self.client.force_authenticate(self.usuario)

        response = self.client.delete(
            reverse('fcm-token-register'), {'token': token.token}, format='json'
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        token.refresh_from_db()
        self.assertFalse(token.is_active)
