"""Cada inspector tiene una sola sede (obligatoria) y una sede puede tener varios inspectores."""
from datetime import date

from django.db import IntegrityError
from rest_framework.test import APITestCase

from usuarios.autorizaciones import autorizado_para_estudiante, inspector_atiende
from usuarios.models import (
    Colegio, DelegadoSede, Estudiante, PerfilApoderado, PerfilDelegado, Sede, Usuario,
)
from usuarios.terminos import VERSION_VIGENTE


def _usuario(email, rol, colegio):
    return Usuario.objects.create_user(
        username=email, email=email, password='Password123!', rol=rol, colegio=colegio,
        first_name='Nombre', terminos_version_aceptada=VERSION_VIGENTE,
    )


class InspectorSedeTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio A', plan=Colegio.PLAN_AVANZADO)
        self.sede_a = Sede.objects.create(colegio=self.colegio, nombre='Sede A')
        self.sede_b = Sede.objects.create(colegio=self.colegio, nombre='Sede B')
        self.admin = _usuario('admin@example.com', 'admin_colegio', self.colegio)
        apoderado = PerfilApoderado.objects.create(
            usuario=_usuario('apo@example.com', 'apoderado', self.colegio), colegio=self.colegio, rut='22222222-2',
        )
        self.alumno_a = self._estudiante(apoderado, 'A', '30000001-1', self.sede_a)
        self.alumno_b = self._estudiante(apoderado, 'B', '30000002-2', self.sede_b)
        self.alumno_sin_sede = self._estudiante(apoderado, 'C', '30000003-3', None)

    def _estudiante(self, apoderado, nombre, rut, sede):
        return Estudiante.objects.create(
            apoderado=apoderado, colegio=self.colegio, sede=sede, nombre=nombre, apellido='Test', rut=rut,
            fecha_nacimiento=date(2015, 1, 1), curso='5', direccion_principal='Calle 1',
        )

    def _inspector(self, email, rut, sede):
        perfil = PerfilDelegado.objects.create(
            usuario=_usuario(email, 'delegado', self.colegio), colegio=self.colegio, rut=rut, tipo_delegado='inspector',
        )
        DelegadoSede.objects.create(delegado=perfil, sede=sede)
        return perfil

    def _crear_por_api(self, **extra):
        self.client.force_authenticate(self.admin)
        datos = {
            'nombre': 'Nuevo', 'apellido': 'Inspector', 'rut': '15603923-3', 'email': 'nuevo@example.com',
            'telefono': '+56911111111', 'tipo_delegado': 'sede', **extra,
        }
        return self.client.post('/api/delegados/', datos, format='json')

    def test_una_sede_puede_tener_varios_inspectores_y_cualquiera_recibe(self):
        uno = self._inspector('i1@example.com', '11111111-1', self.sede_a)
        otro = self._inspector('i2@example.com', '12222222-2', self.sede_a)
        self.assertTrue(autorizado_para_estudiante(self.alumno_a, uno))
        self.assertTrue(autorizado_para_estudiante(self.alumno_a, otro))

    def test_el_inspector_no_recibe_a_estudiantes_de_otra_sede(self):
        inspector = self._inspector('i1@example.com', '11111111-1', self.sede_a)
        self.assertFalse(inspector_atiende(inspector, self.alumno_b))
        self.assertIsNone(autorizado_para_estudiante(self.alumno_b, inspector))

    def test_un_estudiante_sin_sede_lo_recibe_cualquier_inspector_del_colegio(self):
        inspector = self._inspector('i1@example.com', '11111111-1', self.sede_b)
        self.assertTrue(inspector_atiende(inspector, self.alumno_sin_sede))

    def test_un_inspector_no_puede_tener_dos_sedes(self):
        inspector = self._inspector('i1@example.com', '11111111-1', self.sede_a)
        with self.assertRaises(IntegrityError):
            DelegadoSede.objects.create(delegado=inspector, sede=self.sede_b)

    def test_no_se_crea_un_inspector_sin_sede(self):
        respuesta = self._crear_por_api()
        self.assertEqual(respuesta.status_code, 400, respuesta.data)
        self.assertFalse(Usuario.objects.filter(email='nuevo@example.com').exists())

    def test_se_crea_el_inspector_con_su_sede_aunque_la_sede_ya_tenga_otro(self):
        self._inspector('i1@example.com', '11111111-1', self.sede_a)
        respuesta = self._crear_por_api(sede_id=self.sede_a.id)
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertEqual(DelegadoSede.objects.filter(sede=self.sede_a).count(), 2)

    def test_el_tipo_de_delegado_no_se_cambia_al_editar(self):
        inspector = self._inspector('i1@example.com', '11111111-1', self.sede_a)
        self.client.force_authenticate(self.admin)
        url = f'/api/delegados/{inspector.usuario_id}/'

        cambio = self.client.patch(url, {'tipo_delegado': 'autorizado', 'first_name': 'Otro'}, format='json')

        self.assertEqual(cambio.status_code, 400)
        inspector.refresh_from_db()
        inspector.usuario.refresh_from_db()
        self.assertEqual(inspector.tipo_delegado, 'inspector')
        self.assertNotEqual(inspector.usuario.first_name, 'Otro')
        # Mandar el mismo tipo (como hace el formulario) sí deja guardar.
        mismo = self.client.patch(url, {'tipo_delegado': 'sede', 'telefono': '+56922222222'}, format='json')
        self.assertEqual(mismo.status_code, 200, mismo.data)

    def test_se_puede_cambiar_de_sede_pero_no_quitarla(self):
        inspector = self._inspector('i1@example.com', '11111111-1', self.sede_a)
        self.client.force_authenticate(self.admin)
        url = f'/api/delegados/{inspector.usuario_id}/'
        cambio = self.client.patch(url, {'sede_id': self.sede_b.id}, format='json')
        self.assertEqual(cambio.status_code, 200, cambio.data)
        self.assertEqual(inspector.sedes_responsable.get().sede, self.sede_b)
        quitar = self.client.patch(url, {'sede_id': None}, format='json')
        self.assertEqual(quitar.status_code, 200, quitar.data)
        # Enviar la sede vacía no la borra: el inspector conserva la que tenía.
        self.assertEqual(inspector.sedes_responsable.get().sede, self.sede_b)

    def test_la_sede_muestra_sus_inspectores(self):
        self._inspector('i1@example.com', '11111111-1', self.sede_a)
        self._inspector('i2@example.com', '12222222-2', self.sede_a)
        self.client.force_authenticate(self.admin)
        respuesta = self.client.get(f'/api/colegios/{self.colegio.id}/sedes/')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        datos = {sede['nombre']: sede for sede in respuesta.data}
        self.assertEqual(len(datos['Sede A']['inspectores']), 2)
        self.assertEqual(datos['Sede B']['inspectores'], [])

    def test_el_dashboard_avisa_las_sedes_sin_inspector(self):
        self._inspector('i1@example.com', '11111111-1', self.sede_a)
        self.client.force_authenticate(self.admin)
        respuesta = self.client.get('/api/dashboard/stats/')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(respuesta.data['alertas']['sedes_sin_inspector'], 1)
