"""El administrador de plataforma edita las cuentas de los administradores de colegio."""
from rest_framework.test import APITestCase

from usuarios.models import Colegio, Usuario


class EditarAdministradorColegioTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio A')
        self.plataforma = Usuario.objects.create_user(
            username='plataforma@example.com', email='plataforma@example.com', password='Password123!',
            rol='admin_plataforma',
        )
        self.admin = Usuario.objects.create_user(
            username='admin@example.com', email='admin@example.com', password='Password123!',
            rol='admin_colegio', colegio=self.colegio, first_name='Ana', last_name='Pérez',
        )
        self.url = f'/api/colegios/{self.colegio.id}/administradores/{self.admin.id}/'

    def test_edita_nombre_apellido_correo_y_contrasena(self):
        self.client.force_authenticate(self.plataforma)
        respuesta = self.client.patch(self.url, {
            'nombre': 'Ana María', 'apellido': 'Pérez Soto', 'email': 'ana.perez@example.com', 'password': 'Nueva1234',
        }, format='json')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.admin.refresh_from_db()
        self.assertEqual((self.admin.first_name, self.admin.last_name), ('Ana María', 'Pérez Soto'))
        self.assertEqual(self.admin.email, 'ana.perez@example.com')
        self.assertTrue(self.admin.check_password('Nueva1234'))
        self.assertTrue(self.admin.debe_cambiar_password)

    def test_sin_contrasena_se_mantiene_la_actual(self):
        self.client.force_authenticate(self.plataforma)
        self.client.patch(self.url, {'nombre': 'Ana', 'apellido': 'Rojas', 'email': 'admin@example.com'}, format='json')
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password('Password123!'))

    def test_un_admin_de_colegio_no_puede_editar(self):
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.patch(self.url, {'nombre': 'X'}, format='json').status_code, 403)

    def test_crear_exige_apellido(self):
        self.client.force_authenticate(self.plataforma)
        respuesta = self.client.post(f'/api/colegios/{self.colegio.id}/administradores/', {
            'nombre': 'Luis', 'email': 'luis@example.com', 'password': 'Clave1234',
        }, format='json')
        self.assertEqual(respuesta.status_code, 400)
