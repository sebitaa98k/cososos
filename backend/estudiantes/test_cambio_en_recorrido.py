from datetime import date

from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from usuarios.models import Colegio, Estudiante, PerfilApoderado, Ruta, Sede, Usuario


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CambioDeSedeEnRecorridoTests(APITestCase):
    """Mientras su ruta está en curso, el estudiante no puede cambiar de sede ni de colegio."""

    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio Recorrido', plan=Colegio.PLAN_AVANZADO)
        self.sede_a = Sede.objects.create(colegio=self.colegio, nombre='Sede A')
        self.sede_b = Sede.objects.create(colegio=self.colegio, nombre='Sede B')
        self.admin = Usuario.objects.create_user(
            username='admin-rec', email='admin-rec@example.com', password='test1234',
            rol='admin_colegio', colegio=self.colegio,
        )
        apoderado_user = Usuario.objects.create_user(
            username='apo-rec', email='apo-rec@example.com', password='test1234',
            rol='apoderado', colegio=self.colegio,
        )
        apoderado = PerfilApoderado.objects.create(usuario=apoderado_user, colegio=self.colegio, rut='11.111.111-1')
        self.estudiante = Estudiante.objects.create(
            apoderado=apoderado, colegio=self.colegio, sede=self.sede_a, nombre='Ana', apellido='Prueba',
            rut='22.222.222-2', fecha_nacimiento=date(2015, 1, 1), curso='5A', direccion_principal='Calle 123',
            latitud=-33.45, longitud=-70.66,
        )
        self.ruta = Ruta.objects.create(nombre='Ruta Mañana', colegio=self.colegio, sede=self.sede_a, estado='en_ruta')
        self.ruta.estudiantes.add(self.estudiante)
        self.url = reverse('estudiante-detail', args=[self.estudiante.id])
        self.client.force_authenticate(self.admin)

    def test_no_deja_cambiar_la_sede_con_la_ruta_en_curso(self):
        respuesta = self.client.patch(self.url, {'sede': self.sede_b.id}, format='json')

        self.assertEqual(respuesta.status_code, status.HTTP_409_CONFLICT)
        self.assertIn('Ruta Mañana', respuesta.data['message'])
        self.estudiante.refresh_from_db()
        self.assertEqual(self.estudiante.sede_id, self.sede_a.id)

    def test_otros_datos_se_pueden_editar_con_la_ruta_en_curso(self):
        # El formulario manda la misma sede de siempre: eso no es un cambio.
        respuesta = self.client.patch(self.url, {'sede': self.sede_a.id, 'curso': '6B'}, format='json')

        self.assertEqual(respuesta.status_code, status.HTTP_200_OK, respuesta.data)
        self.estudiante.refresh_from_db()
        self.assertEqual(self.estudiante.curso, '6B')

    def test_con_la_ruta_detenida_si_deja_cambiar_la_sede(self):
        self.ruta.estado = 'activa'
        self.ruta.save(update_fields=['estado'])

        respuesta = self.client.patch(self.url, {'sede': self.sede_b.id}, format='json')

        self.assertEqual(respuesta.status_code, status.HTTP_200_OK, respuesta.data)
        self.estudiante.refresh_from_db()
        self.assertEqual(self.estudiante.sede_id, self.sede_b.id)
