from datetime import date, timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import (
    Colegio, Emergencia, Estudiante, Furgon, PerfilApoderado, PerfilConductor,
    PerfilDelegado, Ruta, Sede, Usuario,
)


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

    def test_dashboard_operacional_aisla_metricas_por_colegio(self):
        conductor_a_user = Usuario.objects.create_user(
            username='dashboard-conductor-a@example.com', email='dashboard-conductor-a@example.com',
            password='Password123!', rol='conductor', colegio=self.colegio_a,
        )
        conductor_b_user = Usuario.objects.create_user(
            username='dashboard-conductor-b@example.com', email='dashboard-conductor-b@example.com',
            password='Password123!', rol='conductor', colegio=self.colegio_b,
        )
        conductor_a = PerfilConductor.objects.create(usuario=conductor_a_user, colegio=self.colegio_a)
        conductor_b = PerfilConductor.objects.create(usuario=conductor_b_user, colegio=self.colegio_b)

        ruta_a = Ruta.objects.create(
            nombre='Ruta A en curso', colegio=self.colegio_a,
            conductor_perfil=conductor_a, estado='en_ruta', iniciada_en=timezone.now(),
        )
        ruta_a.estudiantes.add(self.estudiante_a)
        ruta_a.estudiantes_abordados.add(self.estudiante_a)
        ruta_b = Ruta.objects.create(
            nombre='Ruta B en curso', colegio=self.colegio_b,
            conductor_perfil=conductor_b, estado='en_ruta', iniciada_en=timezone.now(),
        )
        ruta_b.estudiantes.add(self.estudiante_b)
        ruta_b.estudiantes_abordados.add(self.estudiante_b)
        ruta_b.estudiantes_entregados.add(self.estudiante_b)
        Ruta.objects.create(
            nombre='Ruta A finalizada', colegio=self.colegio_a, estado='finalizada',
            finalizada_en=timezone.now(),
        )
        Ruta.objects.create(
            nombre='Ruta A antigua', colegio=self.colegio_a, estado='finalizada',
            finalizada_en=timezone.now() - timedelta(days=2),
        )

        Emergencia.objects.create(
            conductor=conductor_b, colegio=self.colegio_a,
            tipo_emergencia='Retraso', descripcion='Incidencia A',
        )
        Emergencia.objects.create(
            conductor=conductor_b, colegio=self.colegio_b,
            tipo_emergencia='Retraso', descripcion='Incidencia B',
        )

        delegado_a_user = Usuario.objects.create_user(
            username='dashboard-delegado-a@example.com', email='dashboard-delegado-a@example.com',
            password='Password123!', rol='delegado', colegio=self.colegio_a,
        )
        delegado_b_user = Usuario.objects.create_user(
            username='dashboard-delegado-b@example.com', email='dashboard-delegado-b@example.com',
            password='Password123!', rol='delegado', colegio=self.colegio_b,
        )
        PerfilDelegado.objects.create(usuario=delegado_a_user, colegio=self.colegio_a, rut='18.111.111-1')
        PerfilDelegado.objects.create(usuario=delegado_b_user, colegio=self.colegio_b, rut='18.222.222-2')

        self.autenticar(self.admin_a)
        response = self.client.get('/api/dashboard/stats/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['colegio_nombre'], self.colegio_a.nombre)
        self.assertEqual(response.data['delegados'], 1)
        self.assertEqual(response.data['operacion_hoy'], {
            'rutas_en_recorrido': 1,
            'estudiantes_a_bordo': 1,
            'recorridos_completados': 1,
            'incidencias': 1,
        })

        ruta_a.estudiantes_entregados.add(self.estudiante_a)
        response = self.client.get('/api/dashboard/stats/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['operacion_hoy']['estudiantes_a_bordo'], 0)

    def test_dashboard_cuenta_registros_principales_con_relacion_multicolegio(self):
        Usuario.objects.create_user(
            username='contador-conductor-a@example.com', email='contador-conductor-a@example.com',
            password='Password123!', rol='conductor', colegio=self.colegio_a,
        )
        Usuario.objects.create_user(
            username='contador-conductor-b@example.com', email='contador-conductor-b@example.com',
            password='Password123!', rol='conductor', colegio=self.colegio_b,
        )
        Furgon.objects.create(colegio=self.colegio_a, patente='CNTD11', marca_modelo='Conteo A')
        Furgon.objects.create(colegio=self.colegio_b, patente='CNTD22', marca_modelo='Conteo B')
        Ruta.objects.create(nombre='Conteo ruta A', colegio=self.colegio_a, estado='activa')
        Ruta.objects.create(nombre='Conteo ruta B', colegio=self.colegio_b, estado='activa')

        # El usuario no tiene colegio directo, pero es apoderado en ambos contextos por sus hijos.
        self.assertIsNone(self.apoderado_user.colegio_id)
        self.autenticar(self.admin_a)
        response = self.client.get('/api/dashboard/stats/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['estudiantes'], 1)
        self.assertEqual(response.data['conductores'], 1)
        self.assertEqual(response.data['apoderados'], 1)
        self.assertEqual(response.data['furgones'], 1)
        self.assertEqual(response.data['rutas'], 1)
