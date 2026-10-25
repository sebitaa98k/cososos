from datetime import date

from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import (
    Colegio, Estudiante, Furgon, PerfilApoderado, PerfilConductor,
    PersonaAutorizada, Ruta, Usuario,
)


class DashboardAlertasTests(TestCase):
    def setUp(self):
        self.colegio_a = Colegio.objects.create(nombre='Colegio Alertas A')
        self.colegio_b = Colegio.objects.create(nombre='Colegio Alertas B')
        self.admin_a = Usuario.objects.create_user(
            username='alertas-admin-a@example.com',
            email='alertas-admin-a@example.com',
            password='Password123!',
            rol='admin_colegio',
            colegio=self.colegio_a,
        )
        self.client = APIClient()
        token = Token.objects.create(user=self.admin_a)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

        self.apoderado_a = self._crear_apoderado(
            self.colegio_a, 'alertas-apoderado-a@example.com', '11.111.111-1'
        )
        self.apoderado_b = self._crear_apoderado(
            self.colegio_b, 'alertas-apoderado-b@example.com', '22.222.222-2'
        )
        self.conductor_a = self._crear_conductor(
            self.colegio_a, 'alertas-conductor-a@example.com', '33.333.333-3'
        )
        self.conductor_b = self._crear_conductor(
            self.colegio_b, 'alertas-conductor-b@example.com', '44.444.444-4'
        )

    def _crear_apoderado(self, colegio, email, rut):
        usuario = Usuario.objects.create_user(
            username=email, email=email, password='Password123!',
            rol='apoderado', colegio=colegio,
        )
        return PerfilApoderado.objects.create(usuario=usuario, colegio=colegio, rut=rut)

    def _crear_conductor(self, colegio, email, rut):
        usuario = Usuario.objects.create_user(
            username=email, email=email, password='Password123!',
            rol='conductor', colegio=colegio,
        )
        return PerfilConductor.objects.create(usuario=usuario, colegio=colegio, rut=rut)

    def _crear_estudiante(self, colegio, apoderado, rut, **campos):
        valores = {
            'apoderado': apoderado,
            'colegio': colegio,
            'nombre': 'Estudiante',
            'apellido': colegio.nombre,
            'rut': rut,
            'fecha_nacimiento': date(2015, 1, 1),
            'curso': '5 basico',
            'direccion_principal': 'Calle vigente 123',
            'latitud': '-33.448890',
            'longitud': '-70.669265',
            'ubicacion_confirmada': True,
            'embedding_facial': [0.1] * 128,
        }
        valores.update(campos)
        return Estudiante.objects.create(**valores)

    def _crear_persona_autorizada(self, estudiante, rut):
        return PersonaAutorizada.objects.create(
            estudiante=estudiante,
            apoderado=estudiante.apoderado,
            colegio=estudiante.colegio,
            nombre='Persona autorizada vigente',
            rut=rut,
            activa=True,
        )

    def test_cinco_conteos_usan_relaciones_actuales_y_no_textos_legacy(self):
        completo = self._crear_estudiante(
            self.colegio_a, self.apoderado_a, '10.000.001-9',
            conductor=None,
            persona_autorizada='',
            rut_persona_autorizada='',
        )
        self._crear_persona_autorizada(completo, '55.555.555-5')

        incompleto = self._crear_estudiante(
            self.colegio_a, self.apoderado_a, '10.000.002-7',
            conductor=self.conductor_a,
            embedding_facial=None,
            direccion_principal='',
            latitud=None,
            longitud=None,
            ubicacion_confirmada=False,
            persona_autorizada='Texto legacy presente',
            rut_persona_autorizada='66.666.666-6',
        )

        furgon_asignado = Furgon.objects.create(
            colegio=self.colegio_a, patente='ALRT10', marca_modelo='Asignado',
            conductor_asignado='',
        )
        furgon_sin_conductor = Furgon.objects.create(
            colegio=self.colegio_a, patente='ALRT11', marca_modelo='Sin conductor',
            conductor_asignado='Texto legacy presente',
        )
        ruta_asignada = Ruta.objects.create(
            nombre='Ruta asignada', colegio=self.colegio_a,
            conductor_perfil=self.conductor_a, conductor='',
            furgon=furgon_asignado, estado='activa',
        )
        ruta_asignada.estudiantes.add(completo)
        ruta_sin_conductor = Ruta.objects.create(
            nombre='Ruta sin conductor', colegio=self.colegio_a,
            conductor_perfil=None, conductor='Texto legacy presente',
            furgon=furgon_sin_conductor, estado='activa',
        )
        ruta_sin_conductor.estudiantes.add(incompleto)

        response = self.client.get('/api/dashboard/stats/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['alertas'], {
            'estudiantes_sin_biometria': 1,
            'estudiantes_sin_conductor': 1,
            'estudiantes_datos_incompletos': 1,
            'furgones_sin_conductor': 1,
            'rutas_sin_conductor': 1,
        })

    def test_cinco_conteos_quedan_aislados_por_colegio(self):
        estudiante_b = self._crear_estudiante(
            self.colegio_b, self.apoderado_b, '20.000.001-8',
            embedding_facial=None,
            direccion_principal='',
            latitud=None,
            longitud=None,
            ubicacion_confirmada=False,
        )
        furgon_b = Furgon.objects.create(
            colegio=self.colegio_b, patente='ALRT20', marca_modelo='Ajeno',
        )
        ruta_b = Ruta.objects.create(
            nombre='Ruta ajena sin conductor', colegio=self.colegio_b,
            furgon=furgon_b, estado='activa',
        )
        ruta_b.estudiantes.add(estudiante_b)

        response = self.client.get('/api/dashboard/stats/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['alertas'], {
            'estudiantes_sin_biometria': 0,
            'estudiantes_sin_conductor': 0,
            'estudiantes_datos_incompletos': 0,
            'furgones_sin_conductor': 0,
            'rutas_sin_conductor': 0,
        })
