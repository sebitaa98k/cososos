from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from .models import Usuario


class AuthenticationEndpointTests(APITestCase):
    password = 'Password123!'

    def setUp(self):
        self.usuario = Usuario.objects.create_user(
            username='usuario@example.com',
            email='usuario@example.com',
            password=self.password,
            rol='apoderado',
        )

    def test_login_sin_token_funciona(self):
        response = self.client.post(
            '/api/auth/login/',
            {'email': self.usuario.email, 'password': self.password},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['usuario']['id'], self.usuario.id)
        self.assertIn('token', response.data)

    def test_login_ignora_authorization_invalido(self):
        self.client.credentials(HTTP_AUTHORIZATION='Token token-invalido')

        response = self.client.post(
            '/api/auth/login/',
            {'email': self.usuario.email, 'password': self.password},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['usuario']['id'], self.usuario.id)

    def test_endpoint_protegido_sigue_rechazando_token_invalido(self):
        self.client.credentials(HTTP_AUTHORIZATION='Token token-invalido')

        response = self.client.get('/api/dashboard/stats/')

        self.assertEqual(response.status_code, 401)

    def test_endpoint_protegido_acepta_token_valido(self):
        self.usuario.rol = 'admin_plataforma'
        self.usuario.save(update_fields=['rol'])
        token = Token.objects.create(user=self.usuario)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

        response = self.client.get('/api/dashboard/stats/')

        self.assertEqual(response.status_code, 200)
