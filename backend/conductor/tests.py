from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from usuarios.models import Colegio, PerfilConductor, Usuario


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CredencialesConductorTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio credenciales')
        self.admin = Usuario.objects.create_user(
            username='admin-credenciales',
            email='admin-credenciales@example.com',
            password='admin1234',
            rol='admin_colegio',
            colegio=self.colegio,
        )
        self.client.force_authenticate(self.admin)

    def test_creacion_codifica_password_y_permite_login(self):
        response = self.client.post(
            reverse('conductores-list-create'),
            {
                'nombre': 'Carlos',
                'apellido': 'Conductor',
                'rut': '12.345.678-5',
                'email': 'carlos-test@example.com',
                'telefono': '912345678',
                'licencia_conducir': 'Clase A2',
                'password': 'conductor1234',
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)

        # La contraseña escrita en el formulario se ignora: se usa la regla institucional.
        conductor = Usuario.objects.get(email='carlos-test@example.com')
        self.assertEqual(response.data['password_inicial'], 'CC1234')
        self.assertNotEqual(conductor.password, 'CC1234')
        self.assertTrue(conductor.check_password('CC1234'))
        self.assertTrue(conductor.debe_cambiar_password)

        self.client.force_authenticate(user=None)
        response = self.client.post(
            reverse('login'),
            {'email': conductor.email, 'password': 'CC1234'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['usuario']['rol'], 'conductor')

    def test_edicion_sin_password_conserva_credencial(self):
        conductor = Usuario.objects.create_user(
            username='conductor-edicion@example.com',
            email='conductor-edicion@example.com',
            password='clave-original-1234',
            rol='conductor',
            colegio=self.colegio,
        )

        response = self.client.patch(
            reverse('conductor-detail', args=[conductor.id]),
            {'nombre': 'Nombre actualizado', 'telefono': '987654321'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)

        conductor.refresh_from_db()
        self.assertTrue(conductor.check_password('clave-original-1234'))

    def test_edicion_con_password_codifica_la_nueva_credencial(self):
        conductor = Usuario.objects.create_user(
            username='conductor-cambio@example.com',
            email='conductor-cambio@example.com',
            password='clave-original-1234',
            rol='conductor',
            colegio=self.colegio,
        )

        response = self.client.patch(
            reverse('conductor-detail', args=[conductor.id]),
            {'password': 'clave-nueva-1234'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)

        conductor.refresh_from_db()
        self.assertFalse(conductor.check_password('clave-original-1234'))
        self.assertTrue(conductor.check_password('clave-nueva-1234'))


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ConsultaEstudiantesConductorTests(APITestCase):
    def setUp(self):
        colegio = Colegio.objects.create(nombre='Colegio conductores')
        self.conductor = Usuario.objects.create_user(
            username='conductor-propio@example.com',
            email='conductor-propio@example.com',
            password='clave1234',
            rol='conductor',
            colegio=colegio,
        )
        PerfilConductor.objects.create(usuario=self.conductor, colegio=colegio)
        self.otro_conductor = Usuario.objects.create_user(
            username='otro-conductor@example.com',
            email='otro-conductor@example.com',
            password='clave1234',
            rol='conductor',
            colegio=colegio,
        )
        PerfilConductor.objects.create(usuario=self.otro_conductor, colegio=colegio)
        self.client.force_authenticate(self.conductor)

    def test_conductor_puede_consultar_sus_propios_estudiantes(self):
        response = self.client.get(
            reverse('conductor-estudiantes-list', args=[self.conductor.id])
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)

    def test_conductor_no_puede_consultar_estudiantes_de_otro(self):
        response = self.client.get(
            reverse('conductor-estudiantes-list', args=[self.otro_conductor.id])
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN, response.data)
