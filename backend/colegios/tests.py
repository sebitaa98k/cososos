from unittest.mock import Mock, patch

from rest_framework import status
from rest_framework.test import APITestCase

from usuarios.models import Colegio, Usuario


class ColegioApiTests(APITestCase):
    def setUp(self):
        self.admin = Usuario.objects.create_user(
            username='plataforma@rutas.test',
            email='plataforma@rutas.test',
            password='clave-segura',
            rol='admin_plataforma',
        )
        self.colegio_uno = Colegio.objects.create(nombre='Colegio Uno', activo=True)
        self.colegio_dos = Colegio.objects.create(nombre='Colegio Dos', activo=True)
        self.client.force_authenticate(self.admin)

    def test_admin_plataforma_lista_todos_los_colegios_aun_con_contexto(self):
        response = self.client.get(
            '/api/colegios/',
            HTTP_X_COLEGIO_ID=str(self.colegio_uno.id),
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        ids = {item['id'] for item in response.data}
        self.assertTrue({self.colegio_uno.id, self.colegio_dos.id}.issubset(ids))

    @patch('colegios.views.requests.get')
    def test_busqueda_direccion_se_realiza_desde_django(self, get_mock):
        nominatim_response = Mock()
        nominatim_response.raise_for_status.return_value = None
        nominatim_response.json.return_value = [
            {
                'lat': '-33.4489',
                'lon': '-70.6693',
                'display_name': 'Alameda 100, Santiago, Chile',
            }
        ]
        get_mock.return_value = nominatim_response

        response = self.client.get('/api/geo/coincidencias/', {'query': 'Alameda 100', 'limite': 6})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['total'], 1)
        self.assertEqual(response.data['coincidencias'][0]['nombreCompleto'], 'Alameda 100, Santiago, Chile')
        self.assertEqual(response.data['coincidencias'][0]['latitud'], -33.4489)

    @patch('colegios.views.requests.get')
    def test_busqueda_direccion_entrega_partes_de_la_direccion(self, get_mock):
        nominatim_response = Mock()
        nominatim_response.raise_for_status.return_value = None
        nominatim_response.json.return_value = [
            {
                'lat': '-33.4489',
                'lon': '-70.6693',
                'display_name': 'Avenida Matta, Santiago, Región Metropolitana, Chile',
                'address': {'road': 'Avenida Matta', 'city': 'Santiago'},
            }
        ]
        get_mock.return_value = nominatim_response

        response = self.client.get('/api/geo/coincidencias/', {'query': 'Av Matta 1234'})

        coincidencia = response.data['coincidencias'][0]
        self.assertEqual(coincidencia['calle'], 'Avenida Matta')
        self.assertEqual(coincidencia['numero'], '')
        self.assertEqual(coincidencia['comuna'], 'Santiago')

    def test_busqueda_direccion_requiere_autenticacion(self):
        self.client.force_authenticate(user=None)

        response = self.client.get('/api/geo/coincidencias/', {'query': 'Alameda 100'})

        self.assertIn(response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))
