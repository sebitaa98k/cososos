from datetime import date

from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import Colegio, Estudiante, PerfilApoderado, Sede, Usuario


class TenantEndpointSecurityTests(TestCase):
    def setUp(self):
        self.colegio_a = Colegio.objects.create(nombre='Seguridad Colegio A')
        self.colegio_b = Colegio.objects.create(nombre='Seguridad Colegio B')
        self.sede_a = Sede.objects.create(colegio=self.colegio_a, nombre='Sede A')
        self.sede_b = Sede.objects.create(colegio=self.colegio_b, nombre='Sede B')
        self.admin_a = Usuario.objects.create_user(
            username='seguridad-admin-a@example.com', email='seguridad-admin-a@example.com',
            password='Password123!', rol='admin_colegio', colegio=self.colegio_a,
        )
        self.apoderado_user = Usuario.objects.create_user(
            username='seguridad-apoderado@example.com', email='seguridad-apoderado@example.com',
            password='Password123!', rol='apoderado',
        )
        self.apoderado = PerfilApoderado.objects.create(
            usuario=self.apoderado_user, rut='19.999.999-9'
        )
        self.estudiante_a = self.crear_estudiante('19.999.991-3', self.colegio_a, self.sede_a)
        self.estudiante_b = self.crear_estudiante('19.999.992-1', self.colegio_b, self.sede_b)
        self.client = APIClient()

    def crear_estudiante(self, rut, colegio, sede):
        return Estudiante.objects.create(
            apoderado=self.apoderado, nombre='Estudiante', apellido=colegio.nombre,
            rut=rut, fecha_nacimiento=date(2015, 1, 1), colegio=colegio, sede=sede,
            curso='5 basico', direccion_principal='Direccion 123',
        )

    def autenticar(self, usuario):
        token, _ = Token.objects.get_or_create(user=usuario)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def test_crud_administrativos_rechazan_acceso_anonimo(self):
        for url in (
            '/api/apoderados/', '/api/conductores/', '/api/delegados/',
            '/api/furgones/', '/api/estudiantes/sin-asignar/',
            '/api/dashboard/stats/',
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertIn(response.status_code, (401, 403))

    def test_admin_colegio_no_ve_estudiante_de_otro_colegio(self):
        self.autenticar(self.admin_a)
        response = self.client.get(f'/api/estudiantes/{self.estudiante_b.id}/')
        self.assertEqual(response.status_code, 404)

    def test_apoderado_multicolegio_solo_expone_hijos_del_contexto_admin(self):
        self.autenticar(self.admin_a)
        response = self.client.get(f'/api/apoderados/{self.apoderado_user.id}/')
        self.assertEqual(response.status_code, 200)
        ids = [item['id'] for item in response.data['estudiantes']]
        self.assertEqual(ids, [self.estudiante_a.id])

    def test_admin_colegio_no_puede_desvincular_estudiante_ajeno(self):
        self.autenticar(self.admin_a)
        response = self.client.post(
            '/api/delegados/desvincular-estudiante/',
            {'estudiante_id': self.estudiante_b.id}, format='json',
        )
        self.assertEqual(response.status_code, 404)
