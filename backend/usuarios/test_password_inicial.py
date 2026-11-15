from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from usuarios.models import Colegio, Usuario
from usuarios.password_inicial import generar_password_inicial


class ReglaPasswordInicialTests(SimpleTestCase):
    def test_iniciales_en_mayuscula_y_cuatro_digitos_del_rut(self):
        self.assertEqual(generar_password_inicial('Sebastián', 'Delso', '20.123.456-5'), 'SD2012')

    def test_quita_tildes_pero_conserva_la_enie(self):
        self.assertEqual(generar_password_inicial('Ñandú', 'Pérez', '12.345.678-5'), 'ÑP1234')
        self.assertEqual(generar_password_inicial('ángela', 'ñuñoa', '9876543-3'), 'AÑ9876')
        self.assertEqual(generar_password_inicial('Úrsula', 'Öhler', '11111111-1'), 'UO1111')


class CambioObligatorioTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio Claves', activo=True)
        self.admin = Usuario.objects.create_user(
            username='admin-claves@test.cl', email='admin-claves@test.cl',
            password='clave-segura', rol='admin_colegio', colegio=self.colegio,
        )

    def _crear_conductor(self):
        self.client.force_authenticate(self.admin)
        respuesta = self.client.post('/api/conductores/', {
            'nombre': 'Álvaro', 'apellido': 'Núñez', 'rut': '15.603.923-3',
            'email': 'alvaro@test.cl', 'password': 'la-ignora',
        }, format='json')
        self.client.force_authenticate(None)
        return respuesta

    def _login(self, password):
        return self.client.post('/api/auth/login/', {'email': 'alvaro@test.cl', 'password': password}, format='json')

    def test_la_cuenta_creada_por_el_admin_usa_la_regla_y_debe_cambiarla(self):
        respuesta = self._crear_conductor()
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertEqual(respuesta.data['password_inicial'], 'AN1560')

        self.assertEqual(self._login('la-ignora').status_code, 400)
        login = self._login('AN1560')
        self.assertEqual(login.status_code, 200, login.data)
        self.assertTrue(login.data['usuario']['debe_cambiar_password'])

        token = login.data['token']
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        bloqueada = self.client.get('/api/notificaciones/')
        self.assertEqual(bloqueada.status_code, 403)
        self.assertEqual(bloqueada.data['code'], 'debe_cambiar_password')

        cambio = self.client.post('/api/auth/cambiar-password/', {
            'password_actual': 'AN1560', 'nueva_password': 'MiClaveNueva1',
        }, format='json')
        self.assertEqual(cambio.status_code, 200, cambio.data)
        self.assertFalse(cambio.data['usuario']['debe_cambiar_password'])
        self.assertNotEqual(self.client.get('/api/notificaciones/').status_code, 403)

    def test_validaciones_del_cambio(self):
        self._crear_conductor()
        token = self._login('AN1560').data['token']
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        url = '/api/auth/cambiar-password/'
        casos = [
            {'password_actual': 'mala', 'nueva_password': 'MiClaveNueva1'},
            {'password_actual': 'AN1560', 'nueva_password': 'AN1560'},
            {'password_actual': 'AN1560', 'nueva_password': 'corta'},
        ]
        for datos in casos:
            self.assertEqual(self.client.post(url, datos, format='json').status_code, 400, datos)
        self.assertTrue(Usuario.objects.get(email='alvaro@test.cl').debe_cambiar_password)

    def test_las_cuentas_existentes_no_quedan_bloqueadas(self):
        self.assertFalse(self.admin.debe_cambiar_password)
        self.client.force_authenticate(None)
        login = self.client.post(
            '/api/auth/login-admin/', {'email': 'admin-claves@test.cl', 'password': 'clave-segura'}, format='json',
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {login.data['token']}")
        self.assertEqual(self.client.get('/api/conductores/').status_code, 200)

    def test_editar_sin_password_no_la_cambia(self):
        self._crear_conductor()
        conductor = Usuario.objects.get(email='alvaro@test.cl')
        self.client.force_authenticate(self.admin)
        self.client.patch(f'/api/conductores/{conductor.id}/', {'telefono': '912345678'}, format='json')
        conductor.refresh_from_db()
        self.assertTrue(conductor.check_password('AN1560'))


class ApoderadoSinHijosEnListaTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio Lista', activo=True)
        self.otro = Colegio.objects.create(nombre='Colegio Ajeno', activo=True)
        self.admin = Usuario.objects.create_user(
            username='admin-lista@test.cl', email='admin-lista@test.cl',
            password='clave-segura', rol='admin_colegio', colegio=self.colegio,
        )
        self.admin_otro = Usuario.objects.create_user(
            username='admin-ajeno@test.cl', email='admin-ajeno@test.cl',
            password='clave-segura', rol='admin_colegio', colegio=self.otro,
        )

    def test_apoderado_recien_creado_aparece_solo_en_su_colegio(self):
        self.client.force_authenticate(self.admin)
        creado = self.client.post('/api/apoderados/', {
            'nombre_completo': 'Fran Muñoz', 'rut': '16.111.222-4',
            'usuario': 'fran@test.cl', 'telefono': '912345678',
        }, format='json')
        self.assertEqual(creado.status_code, 201, creado.data)
        self.assertEqual(creado.data['password_inicial'], 'FM1611')
        self.assertTrue(Usuario.objects.get(email='fran@test.cl').debe_cambiar_password)

        lista = self.client.get('/api/apoderados/')
        self.assertEqual([a['email'] for a in lista.data], ['fran@test.cl'])

        self.client.force_authenticate(self.admin_otro)
        self.assertEqual(self.client.get('/api/apoderados/').data, [])


class NombresSeparadosTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio Nombres', activo=True)
        self.admin = Usuario.objects.create_user(
            username='admin-nombres@test.cl', email='admin-nombres@test.cl',
            password='clave-segura', rol='admin_colegio', colegio=self.colegio,
        )
        self.client.force_authenticate(self.admin)

    def test_dos_nombres_y_dos_apellidos_no_se_mezclan(self):
        creado = self.client.post('/api/conductores/', {
            'nombre': 'Juan Carlos', 'apellido': 'Pérez Soto', 'rut': '14.222.333-3',
            'email': 'jc@test.cl',
        }, format='json')
        self.assertEqual(creado.status_code, 201, creado.data)
        self.assertEqual(creado.data['password_inicial'], 'JP1422')
        conductor = Usuario.objects.get(email='jc@test.cl')
        self.assertEqual((conductor.first_name, conductor.last_name), ('Juan Carlos', 'Pérez Soto'))

        self.client.patch(f'/api/conductores/{conductor.id}/', {
            'first_name': 'Juan Pablo', 'last_name': 'Díaz Rojas',
        }, format='json')
        conductor.refresh_from_db()
        self.assertEqual((conductor.first_name, conductor.last_name), ('Juan Pablo', 'Díaz Rojas'))

    def test_apoderado_con_nombres_separados(self):
        creado = self.client.post('/api/apoderados/', {
            'nombre': 'Ana María', 'apellido': 'Ñuñez Rojas', 'rut': '13.111.222-K',
            'usuario': 'ana@test.cl', 'telefono': '912345678',
        }, format='json')
        self.assertEqual(creado.status_code, 201, creado.data)
        self.assertEqual(creado.data['password_inicial'], 'AÑ1311')
        usuario = Usuario.objects.get(email='ana@test.cl')
        self.assertEqual((usuario.first_name, usuario.last_name), ('Ana María', 'Ñuñez Rojas'))
