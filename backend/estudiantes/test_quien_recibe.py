from datetime import date

from rest_framework.test import APITestCase

from usuarios.pruebas import asignar_sede
from usuarios.models import Colegio, Estudiante, Sede, PerfilApoderado, PerfilDelegado, PersonaAutorizada, Usuario


def _usuario(email, rol, colegio, nombre=''):
    return Usuario.objects.create_user(
        username=email, email=email, password='Password123!', rol=rol, colegio=colegio, first_name=nombre,
    )


class QuienRecibeTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio Recibe', activo=True)
        self.admin = _usuario('admin-recibe@test.cl', 'admin_colegio', self.colegio)
        apoderado = PerfilApoderado.objects.create(
            usuario=_usuario('apo-recibe@test.cl', 'apoderado', self.colegio, 'Ana'),
            colegio=self.colegio, rut='22222222-2',
        )
        asignar_sede(PerfilDelegado.objects.create(
            usuario=_usuario('inspector-recibe@test.cl', 'delegado', self.colegio, 'Natalia'),
            colegio=self.colegio, rut='15603923-3', tipo_delegado='inspector',
        ))
        self.estudiante = Estudiante.objects.create(
            apoderado=apoderado, colegio=self.colegio, nombre='Seba', apellido='Test', rut='33333333-3',
            fecha_nacimiento=date(2015, 1, 1), curso='5 basico', direccion_principal='Calle 2',
            sede=Sede.objects.get(colegio=self.colegio),  # la del inspector
            latitud='-33.440000', longitud='-70.650000',
            persona_autorizada='Dato Antiguo', rut_persona_autorizada='44444444-4',
        )
        PersonaAutorizada.objects.create(
            estudiante=self.estudiante, apoderado=apoderado, colegio=self.colegio,
            nombre='Felipe', rut='55555555-5',
        )
        self.url = f'/api/estudiantes/{self.estudiante.id}/'
        self.client.force_authenticate(self.admin)

    def test_el_detalle_informa_quien_puede_recibirlo(self):
        datos = self.client.get(self.url).data
        self.assertEqual(datos['inspectores'], ['Natalia'])
        self.assertIn({'nombre': 'Felipe', 'rut': '55555555-5'}, datos['personas_autorizadas'])

    def test_guardar_el_formulario_no_borra_los_datos_antiguos(self):
        respuesta = self.client.patch(self.url, {'curso': '6 basico'}, format='json')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.estudiante.refresh_from_db()
        self.assertEqual(self.estudiante.persona_autorizada, 'Dato Antiguo')
