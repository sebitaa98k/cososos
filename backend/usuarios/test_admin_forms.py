from rest_framework import status
from rest_framework.test import APITestCase

from usuarios.models import Colegio, Estudiante, PerfilApoderado, Sede, Usuario


class ConductorColegioTests(APITestCase):
    def setUp(self):
        self.colegio_uno = Colegio.objects.create(nombre='Colegio Conductores Uno', activo=True)
        self.colegio_dos = Colegio.objects.create(nombre='Colegio Conductores Dos', activo=True)
        self.admin_plataforma = Usuario.objects.create_user(
            username='plataforma-conductores@test.cl',
            email='plataforma-conductores@test.cl',
            password='clave-segura',
            rol='admin_plataforma',
        )
        self.admin_colegio = Usuario.objects.create_user(
            username='admin-colegio-conductores@test.cl',
            email='admin-colegio-conductores@test.cl',
            password='clave-segura',
            rol='admin_colegio',
            colegio=self.colegio_uno,
        )

    @staticmethod
    def payload(email, rut, colegio_id):
        return {
            'nombre': 'Conductor',
            'apellido': 'Prueba',
            'rut': rut,
            'email': email,
            'telefono': '912345678',
            'licencia_conducir': 'Clase A2',
            'password': 'clave123',
            'colegio_id': colegio_id,
        }

    def test_admin_plataforma_puede_elegir_colegio_en_formulario(self):
        self.client.force_authenticate(self.admin_plataforma)
        response = self.client.post(
            '/api/conductores/',
            self.payload('conductor-plataforma@test.cl', '11111111-1', self.colegio_dos.id),
            format='json',
            HTTP_X_COLEGIO_ID=str(self.colegio_uno.id),
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        conductor = Usuario.objects.get(email='conductor-plataforma@test.cl')
        self.assertEqual(conductor.colegio_id, self.colegio_dos.id)
        self.assertEqual(conductor.perfil_conductor.colegio_id, self.colegio_dos.id)

    def test_admin_colegio_no_puede_asignar_conductor_a_otro_colegio(self):
        self.client.force_authenticate(self.admin_colegio)
        response = self.client.post(
            '/api/conductores/',
            self.payload('conductor-colegio@test.cl', '22222222-2', self.colegio_dos.id),
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        conductor = Usuario.objects.get(email='conductor-colegio@test.cl')
        self.assertEqual(conductor.colegio_id, self.colegio_uno.id)


class RegistroEstudianteAdminTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio Estudiantes', activo=True)
        self.sede = Sede.objects.create(colegio=self.colegio, nombre='Sede Central')
        self.admin = Usuario.objects.create_user(
            username='plataforma-estudiantes@test.cl',
            email='plataforma-estudiantes@test.cl',
            password='clave-segura',
            rol='admin_plataforma',
        )
        self.usuario_apoderado = Usuario.objects.create_user(
            username='apoderado-estudiantes@test.cl',
            email='apoderado-estudiantes@test.cl',
            password='clave-segura',
            first_name='Ana',
            last_name='Apoderada',
            rol='apoderado',
            colegio=self.colegio,
        )
        self.perfil_apoderado = PerfilApoderado.objects.create(
            usuario=self.usuario_apoderado,
            colegio=self.colegio,
            rut='12345678-5',
            telefono='912345678',
        )
        self.client.force_authenticate(self.admin)

    def test_lista_apoderados_entrega_id_del_perfil(self):
        response = self.client.get('/api/apoderados/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        apoderado = next(item for item in response.data if item['id'] == self.usuario_apoderado.id)
        self.assertEqual(apoderado['perfil_id'], self.perfil_apoderado.id)

    def test_admin_registra_estudiante_con_perfil_de_apoderado(self):
        response = self.client.post('/api/estudiantes/', {
            'nombre': 'Estudiante',
            'apellido': 'Prueba',
            'rut': '23456789-6',
            'fecha_nacimiento': '2015-05-10',
            'colegio': self.colegio.id,
            'sede': self.sede.id,
            'curso': '5 Básico',
            'direccion_principal': 'Calle de Prueba 123',
            'latitud': -33.4489,
            'longitud': -70.6693,
            'apoderado': self.perfil_apoderado.id,
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        estudiante = Estudiante.objects.get(rut='23456789-6')
        self.assertEqual(estudiante.apoderado_id, self.perfil_apoderado.id)
        self.assertEqual(estudiante.colegio_id, self.colegio.id)

    def test_admin_recibe_error_controlado_si_falta_apoderado(self):
        response = self.client.post('/api/estudiantes/', {
            'nombre': 'Sin',
            'apellido': 'Apoderado',
            'rut': '34567890-7',
            'fecha_nacimiento': '2015-05-10',
            'colegio': self.colegio.id,
            'curso': '5 Básico',
            'direccion_principal': 'Calle de Prueba 456',
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('apoderado', response.data['errors'])


class RegistroApoderadoConEstudiantesTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio Apoderados', activo=True)
        self.sede = Sede.objects.create(colegio=self.colegio, nombre='Sede Central')
        self.admin = Usuario.objects.create_user(
            username='admin-apoderados@test.cl',
            email='admin-apoderados@test.cl',
            password='clave-segura',
            rol='admin_colegio',
            colegio=self.colegio,
        )
        self.client.force_authenticate(self.admin)

    def test_crea_apoderado_y_estudiante_en_la_misma_solicitud(self):
        response = self.client.post('/api/apoderados/', {
            'nombre_completo': 'María Apoderada',
            'rut': '11111111-1',
            'usuario': 'maria-apoderada@test.cl',
            'telefono': '912345678',
            'estudiantes': [{
                'nombre_completo': 'Lucas Apoderado',
                'rut': '22222222-2',
                'fecha_nacimiento': '2015-05-10',
                'curso': '5 Básico',
                'sede': self.sede.id,
                'direccion_retiro': 'Calle de Prueba 123',
                'comuna': 'Santiago',
                'region': 'Metropolitana de Santiago',
                'latitud': -33.4489,
                'longitud': -70.6693,
            }],
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        apoderado = Usuario.objects.get(email='maria-apoderada@test.cl')
        estudiante = Estudiante.objects.get(rut='22222222-2')
        self.assertEqual(estudiante.apoderado_id, apoderado.perfil_apoderado.id)
        self.assertEqual(estudiante.colegio_id, self.colegio.id)
        self.assertEqual(response.data['apoderado']['estudiantes'][0]['rut'], '22222222-2')

    def test_error_de_estudiante_revierte_tambien_el_apoderado(self):
        response = self.client.post('/api/apoderados/', {
            'nombre_completo': 'Apoderado Inválido',
            'rut': '33333333-3',
            'usuario': 'rollback@test.cl',
            'telefono': '912345678',
            'estudiantes': [{'nombre_completo': 'Hijo Incompleto'}],
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Usuario.objects.filter(email='rollback@test.cl').exists())


class AdminPlataformaCreaApoderadoTests(APITestCase):
    """El admin de plataforma debe elegir el colegio (selector de arriba) para crear un apoderado."""

    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio Plataforma Apoderados', activo=True)
        self.admin = Usuario.objects.create_user(
            username='plataforma-apoderados@test.cl', email='plataforma-apoderados@test.cl',
            password='clave-segura', rol='admin_plataforma',
        )
        self.client.force_authenticate(self.admin)
        self.datos = {
            'nombre': 'Rosa', 'apellido': 'Apoderada', 'rut': '11111111-1',
            'usuario': 'rosa-apoderada@test.cl', 'telefono': '912345678',
        }

    def test_sin_colegio_elegido_no_crea_al_apoderado(self):
        response = self.client.post('/api/apoderados/', self.datos, format='json')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
        self.assertIn('Elige un colegio', response.data['message'])
        self.assertFalse(Usuario.objects.filter(email='rosa-apoderada@test.cl').exists())

    def test_con_colegio_elegido_crea_al_apoderado_y_habilita_su_rut(self):
        from usuarios.models import RutHabilitado

        response = self.client.post(
            '/api/apoderados/', self.datos, format='json', HTTP_X_COLEGIO_ID=str(self.colegio.id),
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        perfil = PerfilApoderado.objects.get(usuario__email='rosa-apoderada@test.cl')
        self.assertEqual(perfil.colegio_id, self.colegio.id)
        entrada = RutHabilitado.objects.get(colegio=self.colegio, rut=perfil.rut)
        self.assertEqual(entrada.apoderado, perfil)
        self.assertTrue(entrada.activo)
