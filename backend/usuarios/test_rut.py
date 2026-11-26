"""Todos los RUT se guardan como 12345678-9 y solo se aceptan RUT reales (dígito verificador correcto)."""
from datetime import date

from rest_framework.test import APITestCase

from usuarios.models import Colegio, Estudiante, PerfilApoderado, PerfilConductor, RutHabilitado, Usuario
from usuarios.rut import digito_verificador, formatear_rut, rut_valido
from usuarios.terminos import VERSION_VIGENTE


class RutTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio A')
        self.admin = Usuario.objects.create_user(
            username='admin@example.com', email='admin@example.com', password='Password123!',
            rol='admin_colegio', colegio=self.colegio,
        )
        self.client.force_authenticate(self.admin)

    def test_digito_verificador(self):
        self.assertEqual(digito_verificador('12345678'), '5')
        self.assertEqual(digito_verificador('11111111'), '1')
        self.assertTrue(rut_valido('12345678-5'))
        self.assertFalse(rut_valido('12345678-9'))
        self.assertEqual(formatear_rut('12.345.678-k'), '12345678-K')

    def test_se_guarda_siempre_sin_puntos_y_con_guion(self):
        usuario = Usuario.objects.create_user(
            username='c@example.com', email='c@example.com', password='x', rol='conductor', colegio=self.colegio,
        )
        perfil = PerfilConductor.objects.create(usuario=usuario, colegio=self.colegio, rut='12.345.678-5')
        perfil.refresh_from_db()
        self.assertEqual(perfil.rut, '12345678-5')

    def test_el_panel_rechaza_un_rut_con_digito_verificador_incorrecto(self):
        datos = {
            'nombre': 'Luis', 'apellido': 'Pizarro', 'rut': '12.345.678-9', 'email': 'luis@example.com',
            'telefono': '+56911111111', 'licencia_conducir': 'A3',
        }
        respuesta = self.client.post('/api/conductores/', datos, format='json')
        self.assertEqual(respuesta.status_code, 400, respuesta.data)
        self.assertIn('dígito verificador', str(respuesta.data))

    def test_el_panel_acepta_un_rut_real_con_puntos_y_lo_guarda_normalizado(self):
        datos = {
            'nombre': 'Luis', 'apellido': 'Pizarro', 'rut': '12.345.678-5', 'email': 'luis@example.com',
            'telefono': '+56911111111', 'licencia_conducir': 'A3',
        }
        respuesta = self.client.post('/api/conductores/', datos, format='json')
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertTrue(PerfilConductor.objects.filter(rut='12345678-5').exists())

    def test_la_carga_de_rut_habilitados_separa_los_invalidos(self):
        respuesta = self.client.post(
            '/api/apoderados/ruts-habilitados/', {'ruts': '12.345.678-5\n12345678-9'}, format='json',
        )
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertEqual(respuesta.data['formato_invalido'], ['12345678-9'])
        self.assertTrue(RutHabilitado.objects.filter(rut='12345678-5').exists())

    def test_persona_autorizada_con_rut_invalido_es_rechazada(self):
        apoderado_user = Usuario.objects.create_user(
            username='a@example.com', email='a@example.com', password='x', rol='apoderado',
            colegio=self.colegio, terminos_version_aceptada=VERSION_VIGENTE,
        )
        apoderado = PerfilApoderado.objects.create(usuario=apoderado_user, colegio=self.colegio, rut='22222222-2')
        estudiante = Estudiante.objects.create(
            apoderado=apoderado, colegio=self.colegio, nombre='Seba', apellido='Test', rut='33333333-3',
            fecha_nacimiento=date(2015, 1, 1), curso='5', direccion_principal='Calle 1',
        )
        self.client.force_authenticate(apoderado_user)
        url = f'/api/estudiantes/{estudiante.id}/personas-autorizadas/'
        self.assertEqual(self.client.post(url, {'nombre': 'Tía', 'rut': '14444444-5'}, format='json').status_code, 400)
        ok = self.client.post(url, {'nombre': 'Tía', 'rut': '12.345.678-5'}, format='json')
        self.assertEqual(ok.status_code, 201, ok.data)
        self.assertEqual(ok.data['rut'], '12345678-5')
