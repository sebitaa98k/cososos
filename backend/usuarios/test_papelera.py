"""Papelera: nada se borra; se desactiva y se reactiva desde el panel."""
from datetime import date

from rest_framework.test import APITestCase

from usuarios.models import (
    Colegio, Estudiante, Furgon, PerfilApoderado, PerfilConductor, PersonaAutorizada, Ruta, RutHabilitado, Sede, Usuario,
)
from usuarios.pruebas import asignar_sede
from usuarios.terminos import VERSION_VIGENTE


def _usuario(email, rol, colegio):
    return Usuario.objects.create_user(
        username=email, email=email, password='Password123!', rol=rol, colegio=colegio,
        first_name=email.split('@')[0], terminos_version_aceptada=VERSION_VIGENTE,
    )


class PapeleraTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio A', plan=Colegio.PLAN_AVANZADO)
        self.otro_colegio = Colegio.objects.create(nombre='Colegio B')
        self.sede = Sede.objects.create(colegio=self.colegio, nombre='Sede A')
        self.admin = _usuario('admin@example.com', 'admin_colegio', self.colegio)
        self.apoderado_user = _usuario('apo@example.com', 'apoderado', self.colegio)
        self.apoderado = PerfilApoderado.objects.create(usuario=self.apoderado_user, colegio=self.colegio, rut='22222222-2')
        self.conductor_user = _usuario('cond@example.com', 'conductor', self.colegio)
        self.conductor = PerfilConductor.objects.create(usuario=self.conductor_user, colegio=self.colegio, rut='11111111-1')
        self.estudiante = Estudiante.objects.create(
            apoderado=self.apoderado, colegio=self.colegio, sede=self.sede, nombre='Seba', apellido='Test',
            rut='30000001-0', fecha_nacimiento=date(2015, 1, 1), curso='5', direccion_principal='Calle 1',
        )
        self.furgon = Furgon.objects.create(colegio=self.colegio, sede=self.sede, patente='PAPE01', marca_modelo='Van')
        self.ruta = Ruta.objects.create(
            nombre='Ida', colegio=self.colegio, sede=self.sede, conductor_perfil=self.conductor, furgon=self.furgon,
        )
        self.ruta.estudiantes.add(self.estudiante)
        # Crear, desactivar y reactivar sedes es de la plataforma.
        self.plataforma = _usuario('plataforma@example.com', 'admin_plataforma', None)
        self.client.force_authenticate(self.admin)

    def _papelera(self):
        respuesta = self.client.get('/api/papelera/')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        return {grupo['tipo']: [item['nombre'] for item in grupo['items']] for grupo in respuesta.data}

    def _reactivar(self, tipo, pk):
        return self.client.post(f'/api/papelera/{tipo}/{pk}/reactivar/')

    def test_desactivar_un_estudiante_no_lo_borra_y_lo_quita_de_sus_rutas(self):
        respuesta = self.client.delete(f'/api/estudiantes/{self.estudiante.id}/')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertTrue(Estudiante.todos.filter(pk=self.estudiante.pk, activo=False).exists())
        self.assertFalse(Estudiante.objects.filter(pk=self.estudiante.pk).exists())
        self.assertEqual(self.ruta.estudiantes.count(), 0)
        self.assertIn('Seba Test', self._papelera()['estudiante'])
        self.assertNotIn(self.estudiante.id, [e['id'] for e in self.client.get('/api/estudiantes/').data])

    def test_reactivar_un_estudiante(self):
        self.client.delete(f'/api/estudiantes/{self.estudiante.id}/')
        respuesta = self._reactivar('estudiante', self.estudiante.id)
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertTrue(Estudiante.objects.filter(pk=self.estudiante.pk).exists())
        self.assertEqual(self._papelera()['estudiante'], [])

    def test_una_sede_con_cosas_activas_no_se_desactiva(self):
        self.client.force_authenticate(self.plataforma)
        respuesta = self.client.delete(f'/api/sedes/{self.sede.id}/')
        self.assertEqual(respuesta.status_code, 409, respuesta.data)
        self.assertIn('estudiante', respuesta.data['message'])
        self.sede.refresh_from_db()
        self.assertTrue(self.sede.activa)

    def test_una_sede_vacia_se_desactiva_y_se_reactiva(self):
        self.client.force_authenticate(self.plataforma)
        vacia = Sede.objects.create(colegio=self.colegio, nombre='Sede vacía')
        self.assertEqual(self.client.delete(f'/api/sedes/{vacia.id}/').status_code, 200)
        self.assertTrue(Sede.objects.filter(pk=vacia.pk, activa=False).exists())
        self.assertIn('Sede vacía', self._papelera()['sede'])
        self.assertEqual(self._reactivar('sede', vacia.id).status_code, 200)

    def test_una_sede_con_inspector_no_se_desactiva(self):
        self.client.force_authenticate(self.plataforma)
        vacia = Sede.objects.create(colegio=self.colegio, nombre='Sede con inspector')
        from usuarios.models import PerfilDelegado
        inspector = PerfilDelegado.objects.create(
            usuario=_usuario('insp@example.com', 'delegado', self.colegio), colegio=self.colegio,
            rut='15603923-3', tipo_delegado='inspector',
        )
        asignar_sede(inspector, vacia)
        self.assertEqual(self.client.delete(f'/api/sedes/{vacia.id}/').status_code, 409)

    def test_un_furgon_asignado_a_una_ruta_no_se_desactiva(self):
        respuesta = self.client.delete(f'/api/furgones/{self.furgon.id}/')
        self.assertEqual(respuesta.status_code, 409, respuesta.data)
        self.assertIn('Ida', respuesta.data['message'])

    def test_desactivar_la_ruta_libera_el_furgon_y_luego_se_reactiva(self):
        self.assertEqual(self.client.delete(f'/api/rutas-admin/{self.ruta.id}/').status_code, 200)
        self.assertFalse(Ruta.objects.filter(pk=self.ruta.pk).exists())
        self.assertEqual(self.client.delete(f'/api/furgones/{self.furgon.id}/').status_code, 200)
        # La ruta no vuelve mientras su furgón esté desactivado.
        self.assertEqual(self._reactivar('ruta', self.ruta.id).status_code, 409)
        self.assertEqual(self._reactivar('furgon', self.furgon.id).status_code, 200)
        self.assertEqual(self._reactivar('ruta', self.ruta.id).status_code, 200)

    def test_un_conductor_con_rutas_no_se_desactiva_y_sin_rutas_no_puede_ingresar(self):
        url = f'/api/conductores/{self.conductor_user.id}/'
        self.assertEqual(self.client.delete(url).status_code, 409)
        self.client.delete(f'/api/rutas-admin/{self.ruta.id}/')
        self.assertEqual(self.client.delete(url).status_code, 200)
        self.conductor_user.refresh_from_db()
        self.assertFalse(self.conductor_user.is_active)
        self.client.force_authenticate(None)
        ingreso = self.client.post('/api/auth/login/', {'email': 'cond@example.com', 'password': 'Password123!'}, format='json')
        self.assertNotEqual(ingreso.status_code, 200)

    def test_un_apoderado_con_hijos_activos_no_se_desactiva(self):
        url = f'/api/apoderados/{self.apoderado_user.id}/'
        self.assertEqual(self.client.delete(url).status_code, 409)
        self.client.delete(f'/api/estudiantes/{self.estudiante.id}/')
        self.assertEqual(self.client.delete(url).status_code, 200)
        # El hijo no vuelve mientras su apoderado esté desactivado.
        self.assertEqual(self._reactivar('estudiante', self.estudiante.id).status_code, 409)
        self.assertEqual(self._reactivar('apoderado', self.apoderado_user.id).status_code, 200)
        self.assertEqual(self._reactivar('estudiante', self.estudiante.id).status_code, 200)

    def test_el_rut_de_un_estudiante_desactivado_sigue_ocupado(self):
        self.client.delete(f'/api/estudiantes/{self.estudiante.id}/')
        datos = {
            'nombre': 'Otro', 'apellido': 'Test', 'rut': '30000001-0', 'fecha_nacimiento': '2015-01-01',
            'curso': '5', 'direccion_principal': 'Calle 1', 'apoderado': self.apoderado.id,
        }
        respuesta = self.client.post('/api/estudiantes/', datos, format='json')
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('papelera', str(respuesta.data))

    def test_rut_habilitado_desactivado_no_sirve_y_al_cargarlo_otra_vez_se_reactiva(self):
        entrada = RutHabilitado.objects.create(colegio=self.colegio, rut='12345678-5')
        self.assertEqual(self.client.delete(f'/api/apoderados/ruts-habilitados/{entrada.id}/').status_code, 200)
        entrada.refresh_from_db()
        self.assertFalse(entrada.activo)
        self.assertIn('12345678-5', self._papelera()['rut_habilitado'])
        self.client.post('/api/apoderados/ruts-habilitados/', {'ruts': '12345678-5'}, format='json')
        entrada.refresh_from_db()
        self.assertTrue(entrada.activo)

    def test_la_papelera_solo_muestra_lo_del_colegio_del_administrador(self):
        ajeno = Furgon.objects.create(colegio=self.otro_colegio, patente='AJEN01', marca_modelo='Van', activo=False)
        self.assertNotIn('AJEN01', self._papelera()['furgon'])
        self.assertEqual(self._reactivar('furgon', ajeno.id).status_code, 404)
        self.assertNotIn('colegio', self._papelera())

    def test_persona_autorizada_quitada_se_reactiva_al_agregarla_otra_vez(self):
        persona = PersonaAutorizada.objects.create(
            estudiante=self.estudiante, apoderado=self.apoderado, colegio=self.colegio, nombre='Tía', rut='14444444-2',
        )
        self.client.force_authenticate(self.apoderado_user)
        base = f'/api/estudiantes/{self.estudiante.id}/personas-autorizadas/'
        self.assertEqual(self.client.delete(f'{base}{persona.id}/').status_code, 204)
        self.assertEqual(self.client.get(base).data, [])
        respuesta = self.client.post(base, {'nombre': 'Tía Ana', 'rut': '14444444-2'}, format='json')
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        persona.refresh_from_db()
        self.assertTrue(persona.activa)
        self.assertEqual(PersonaAutorizada.objects.filter(estudiante=self.estudiante).count(), 1)


class EliminarDefinitivoTests(PapeleraTests):
    """Borrar de verdad desde la papelera: solo lo desactivado, y nunca lo que tiene historial."""

    def _eliminar(self, tipo, pk):
        return self.client.delete(f'/api/papelera/{tipo}/{pk}/')

    def test_lo_activo_no_se_puede_eliminar_definitivamente(self):
        self.assertEqual(self._eliminar('estudiante', self.estudiante.id).status_code, 404)
        self.assertTrue(Estudiante.objects.filter(pk=self.estudiante.pk).exists())

    def test_elimina_definitivamente_lo_que_esta_en_la_papelera(self):
        self.client.delete(f'/api/estudiantes/{self.estudiante.id}/')
        respuesta = self._eliminar('estudiante', self.estudiante.id)
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertFalse(Estudiante.todos.filter(pk=self.estudiante.pk).exists())
        self.assertEqual(self._papelera()['estudiante'], [])

    def test_no_elimina_lo_que_tiene_historial_de_recorridos(self):
        from rutas.abordaje import registrar_abordaje
        Ruta.objects.filter(pk=self.ruta.pk).update(estado='en_ruta')
        self.ruta.refresh_from_db()
        registrar_abordaje(self.ruta, self.estudiante, metodo='facial')
        Ruta.objects.filter(pk=self.ruta.pk).update(estado='finalizada')
        self.client.delete(f'/api/estudiantes/{self.estudiante.id}/')
        respuesta = self._eliminar('estudiante', self.estudiante.id)
        self.assertEqual(respuesta.status_code, 409, respuesta.data)
        self.assertIn('historial', respuesta.data['message'])
        self.assertTrue(Estudiante.todos.filter(pk=self.estudiante.pk).exists())

    def test_no_elimina_lo_de_otro_colegio(self):
        ajeno = Furgon.objects.create(colegio=self.otro_colegio, patente='AJEN02', marca_modelo='Van', activo=False)
        self.assertEqual(self._eliminar('furgon', ajeno.id).status_code, 404)
        self.assertTrue(Furgon.todos.filter(pk=ajeno.pk).exists())
