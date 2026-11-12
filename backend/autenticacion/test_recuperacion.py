import re
from unittest.mock import patch

from django.core import mail
from django.test import override_settings
from rest_framework.test import APITestCase

from usuarios.models import CodigoRecuperacion, Colegio, Usuario

CON_GMAIL = override_settings(CORREO_USUARIO='proyecto@gmail.com', CORREO_PASSWORD='clave-de-prueba')
URL_SOLICITAR = '/api/auth/password-reset/'
URL_CONFIRMAR = '/api/auth/password-reset/confirm/'
MENSAJE = 'Si el correo está registrado, recibirás un código de recuperación.'


@CON_GMAIL
class RecuperacionPasswordTests(APITestCase):
    def setUp(self):
        colegio = Colegio.objects.create(nombre='Colegio Recuperación')
        self.usuarios = {
            rol: Usuario.objects.create_user(
                username=f'{rol}@example.com', email=f'{rol}@example.com', password='ClaveVieja123',
                rol=rol, colegio=colegio if rol == 'admin_colegio' else None,
            )
            for rol in ('apoderado', 'conductor', 'delegado', 'admin_colegio')
        }

    def solicitar(self, email, rol=None):
        if rol is None:
            rol = Usuario.objects.filter(email=email).values_list('rol', flat=True).first() or 'apoderado'
            rol = 'admin' if rol.startswith('admin') else rol
        return self.client.post(URL_SOLICITAR, {'email': email, 'rol': rol}, format='json')

    def codigo_del_correo(self):
        return re.search(r'\b(\d{6})\b', mail.outbox[-1].body).group(1)

    def test_envia_el_codigo_por_correo(self):
        respuesta = self.solicitar('apoderado@example.com')

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.data['message'], MENSAJE)
        self.assertEqual(len(mail.outbox), 1)
        correo = mail.outbox[0]
        self.assertEqual(correo.to, ['apoderado@example.com'])
        self.assertIn('Rutas Seguras', correo.from_email)
        self.assertTrue(correo.alternatives, 'debe incluir la versión con diseño')
        self.assertTrue(CodigoRecuperacion.objects.filter(codigo=self.codigo_del_correo(), usado=False).exists())

    def test_correo_inexistente_responde_lo_mismo_y_no_envia(self):
        respuesta = self.solicitar('nadie@example.com')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.data['message'], MENSAJE)
        self.assertEqual(len(mail.outbox), 0)

    def test_si_falla_el_envio_responde_lo_mismo_y_no_guarda_codigo(self):
        with patch('django.core.mail.EmailMultiAlternatives.send', side_effect=OSError('Gmail caído')):
            respuesta = self.solicitar('apoderado@example.com')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.data['message'], MENSAJE)
        self.assertFalse(CodigoRecuperacion.objects.exists())

    def test_otro_tipo_de_cuenta_responde_igual_y_no_envia(self):
        for email, pantalla in (
            ('conductor@example.com', 'apoderado'),
            ('apoderado@example.com', 'conductor'),
            ('apoderado@example.com', 'admin'),
            ('admin_colegio@example.com', 'delegado'),
        ):
            with self.subTest(email=email, pantalla=pantalla):
                respuesta = self.solicitar(email, pantalla)
                self.assertEqual(respuesta.status_code, 200)
                self.assertEqual(respuesta.data['message'], MENSAJE)
        self.assertEqual(len(mail.outbox), 0)

    def test_sin_tipo_de_cuenta_pide_actualizar(self):
        respuesta = self.client.post(URL_SOLICITAR, {'email': 'apoderado@example.com'}, format='json')
        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(len(mail.outbox), 0)

    def test_superusuario_recupera_desde_el_panel(self):
        Usuario.objects.create_superuser(
            username='root@example.com', email='root@example.com', password='ClaveVieja123',
        )
        self.solicitar('root@example.com', 'admin')
        self.assertEqual(mail.outbox[-1].to, ['root@example.com'])

    def test_cuenta_desactivada_no_recibe_codigo(self):
        Usuario.objects.filter(email='conductor@example.com').update(is_active=False)
        self.assertEqual(self.solicitar('conductor@example.com').data['message'], MENSAJE)
        self.assertEqual(len(mail.outbox), 0)

    def test_todos_los_roles_recuperan_su_contrasena(self):
        for rol, usuario in self.usuarios.items():
            with self.subTest(rol=rol):
                self.solicitar(usuario.email)
                respuesta = self.client.post(URL_CONFIRMAR, {
                    'email': usuario.email, 'codigo': self.codigo_del_correo(), 'nueva_password': 'ClaveNueva456',
                }, format='json')
                self.assertEqual(respuesta.status_code, 200, respuesta.data)
                usuario.refresh_from_db()
                self.assertTrue(usuario.check_password('ClaveNueva456'))

    def test_un_codigo_nuevo_invalida_el_anterior(self):
        self.solicitar('apoderado@example.com')
        primero = self.codigo_del_correo()
        self.solicitar('apoderado@example.com')
        respuesta = self.client.post(URL_CONFIRMAR, {
            'email': 'apoderado@example.com', 'codigo': primero, 'nueva_password': 'ClaveNueva456',
        }, format='json')
        if primero != self.codigo_del_correo():
            self.assertEqual(respuesta.status_code, 400)


@override_settings(CORREO_USUARIO='', CORREO_PASSWORD='', DEBUG=True)
class RecuperacionSinGmailTests(APITestCase):
    def test_en_desarrollo_muestra_el_codigo_en_la_terminal(self):
        Usuario.objects.create_user(
            username='a@example.com', email='a@example.com', password='ClaveVieja123', rol='apoderado',
        )
        with patch('builtins.print') as imprimir:
            respuesta = self.client.post(URL_SOLICITAR, {'email': 'a@example.com', 'rol': 'apoderado'}, format='json')

        self.assertEqual(respuesta.data['message'], MENSAJE)
        self.assertEqual(len(mail.outbox), 0)
        texto = ' '.join(str(arg) for llamada in imprimir.call_args_list for arg in llamada.args)
        codigo = CodigoRecuperacion.objects.get().codigo
        self.assertIn(codigo, texto)
