"""Conductor y furgón se conectan solo por la ruta: un furgón tiene un conductor, y la ruta puede quedar incompleta."""
from datetime import date

from rest_framework.test import APITestCase

from usuarios.models import Colegio, Estudiante, Furgon, PerfilApoderado, PerfilConductor, Ruta, Sede, Usuario


def _usuario(email, rol, colegio, nombre=''):
    return Usuario.objects.create_user(
        username=email, email=email, password='Password123!', rol=rol, colegio=colegio, first_name=nombre,
    )


class FurgonConductorTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio A', plan=Colegio.PLAN_AVANZADO, direccion='Calle 1', latitud='-33.45', longitud='-70.66')
        self.sede = Sede.objects.create(
            colegio=self.colegio, nombre='Sede A', direccion='Calle 2', latitud='-33.44', longitud='-70.65',
        )
        self.admin = _usuario('admin@example.com', 'admin_colegio', self.colegio)
        self.luis_user = _usuario('luis@example.com', 'conductor', self.colegio, 'Luis')
        self.luis = PerfilConductor.objects.create(usuario=self.luis_user, colegio=self.colegio, rut='11111111-1')
        self.carmen = PerfilConductor.objects.create(
            usuario=_usuario('carmen@example.com', 'conductor', self.colegio, 'Carmen'), colegio=self.colegio, rut='22222222-2',
        )
        apoderado = PerfilApoderado.objects.create(
            usuario=_usuario('apo@example.com', 'apoderado', self.colegio), colegio=self.colegio, rut='33333333-3',
        )
        self.estudiante = Estudiante.objects.create(
            apoderado=apoderado, colegio=self.colegio, sede=self.sede, nombre='Seba', apellido='Test', rut='44444444-4',
            fecha_nacimiento=date(2015, 1, 1), curso='5', direccion_principal='Calle 3',
            latitud='-33.43', longitud='-70.64', ubicacion_confirmada=True,
        )
        self.furgon_1 = Furgon.objects.create(colegio=self.colegio, sede=self.sede, patente='FURG01', marca_modelo='Van')
        self.furgon_2 = Furgon.objects.create(colegio=self.colegio, sede=self.sede, patente='FURG02', marca_modelo='Van')
        self.client.force_authenticate(self.admin)

    def _crear_ruta(self, nombre, conductor=None, furgon=None):
        return self.client.post('/api/rutas-admin/', {
            'nombre': nombre, 'colegio': self.colegio.id, 'sede': self.sede.id,
            'conductor_id': conductor.id if conductor else None, 'furgon': furgon.id if furgon else None,
            'estudiantes': [self.estudiante.id], 'sentido': 'hacia_colegio', 'hora_programada': '07:30',
            'estado': 'activa',
        }, format='json')

    def test_la_ruta_se_puede_guardar_sin_conductor_ni_furgon(self):
        respuesta = self._crear_ruta('Ruta incompleta')
        self.assertEqual(respuesta.status_code, 201, respuesta.data)

    def test_sin_furgon_no_se_puede_iniciar(self):
        ruta_id = self._crear_ruta('Ida Luis', conductor=self.luis).data['id']
        self.client.force_authenticate(self.luis_user)
        respuesta = self.client.post('/api/rutas/iniciar/', {'ruta_id': ruta_id}, format='json')
        self.assertEqual(respuesta.status_code, 400, respuesta.data)
        self.assertIn('furgón', respuesta.data['message'])

    def test_un_furgon_solo_puede_tener_un_conductor(self):
        self.assertEqual(self._crear_ruta('Ida Luis', self.luis, self.furgon_1).status_code, 201)
        # Otra ruta del mismo conductor con el mismo furgón: permitido.
        self.assertEqual(self._crear_ruta('Vuelta Luis', self.luis, self.furgon_1).status_code, 201)
        respuesta = self._crear_ruta('Ida Carmen', self.carmen, self.furgon_1)
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('solo puede tener un conductor', str(respuesta.data['furgon']))

    def test_intercambiar_furgones_dejando_uno_en_blanco(self):
        ruta_luis = self._crear_ruta('Ida Luis', self.luis, self.furgon_1).data['id']
        ruta_carmen = self._crear_ruta('Ida Carmen', self.carmen, self.furgon_2).data['id']
        url = '/api/rutas-admin/{}/'
        self.assertEqual(self.client.patch(url.format(ruta_luis), {'furgon': None}, format='json').status_code, 200)
        self.assertEqual(self.client.patch(url.format(ruta_carmen), {'furgon': self.furgon_1.id}, format='json').status_code, 200)
        self.assertEqual(self.client.patch(url.format(ruta_luis), {'furgon': self.furgon_2.id}, format='json').status_code, 200)
        self.assertEqual(Ruta.objects.get(pk=ruta_carmen).furgon, self.furgon_1)
        self.assertEqual(Ruta.objects.get(pk=ruta_luis).furgon, self.furgon_2)

    def test_el_furgon_muestra_el_conductor_de_sus_rutas_y_exige_sede(self):
        self._crear_ruta('Ida Luis', self.luis, self.furgon_1)
        lista = {f['patente']: f for f in self.client.get('/api/furgones/').data}
        self.assertEqual(lista['FURG01']['conductor'], 'Luis')
        self.assertIsNone(lista['FURG02']['conductor'])
        sin_sede = self.client.post('/api/furgones/', {
            'patente': 'FURG03', 'marca_modelo': 'Van', 'capacidad': 10, 'estado': 'disponible',
        }, format='json')
        self.assertEqual(sin_sede.status_code, 400)
        self.assertIn('sede', sin_sede.data)

    def test_el_dashboard_avisa_las_rutas_sin_furgon(self):
        self._crear_ruta('Ida Luis', conductor=self.luis)
        alertas = self.client.get('/api/dashboard/stats/').data['alertas']
        self.assertEqual(alertas['rutas_sin_furgon'], 1)
