from datetime import date

from rest_framework.test import APITestCase

from usuarios.pruebas import asignar_sede
from usuarios.models import (
    Colegio,
    Estudiante,
    PerfilApoderado,
    PerfilConductor,
    PerfilDelegado,
    PersonaAutorizada,
    Ruta,
    Usuario,
)


class FinalizarYContactosTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio Paradas')
        self.conductor_user = self._usuario('conductor-paradas@example.com', 'conductor')
        self.conductor = PerfilConductor.objects.create(
            usuario=self.conductor_user, colegio=self.colegio, rut='11.111.111-1',
        )
        apoderado_user = self._usuario('apoderado-paradas@example.com', 'apoderado', 'Ana', 'Apoderada')
        self.apoderado = PerfilApoderado.objects.create(
            usuario=apoderado_user, colegio=self.colegio, rut='22.222.222-2',
        )
        self.inspector_user = self._usuario('natalia-paradas@example.com', 'delegado', 'Natalia')
        asignar_sede(PerfilDelegado.objects.create(
            usuario=self.inspector_user, colegio=self.colegio, rut='15603923-3', tipo_delegado='inspector',
        ))
        self.seba = self._estudiante('Seba', '33.333.333-3')
        self.otro = self._estudiante('Otro', '44.444.444-4')
        self.ruta = Ruta.objects.create(
            nombre='Ruta', colegio=self.colegio, conductor_perfil=self.conductor,
            sentido='desde_colegio', estado='en_ruta',
        )
        self.ruta.estudiantes.add(self.seba, self.otro)
        self.client.force_authenticate(self.conductor_user)

    def _usuario(self, email, rol, nombre='', apellido=''):
        return Usuario.objects.create_user(
            username=email, email=email, password='Password123!', rol=rol,
            colegio=self.colegio, first_name=nombre, last_name=apellido,
        )

    def _estudiante(self, nombre, rut):
        return Estudiante.objects.create(
            apoderado=self.apoderado, colegio=self.colegio, nombre=nombre, apellido='Test', rut=rut,
            fecha_nacimiento=date(2015, 1, 1), curso='5 basico', direccion_principal='Calle 1',
        )

    def _finalizar(self):
        return self.client.post('/api/rutas/finalizar/', {'ruta_id': self.ruta.id}, format='json')

    def test_vuelta_recien_iniciada_no_se_puede_finalizar(self):
        respuesta = self._finalizar()
        self.assertEqual(respuesta.status_code, 409, respuesta.data)
        self.assertIn('Seba', respuesta.data['message'])
        self.ruta.refresh_from_db()
        self.assertEqual(self.ruta.estado, 'en_ruta')

    def test_vuelta_se_finaliza_con_todos_marcados_no_subio(self):
        for estudiante in (self.seba, self.otro):
            respuesta = self.client.post(
                '/api/rutas/marcar-ausente/',
                {'ruta_id': self.ruta.id, 'estudiante_id': estudiante.id}, format='json',
            )
            self.assertEqual(respuesta.status_code, 200, respuesta.data)
        respuesta = self._finalizar()
        self.assertEqual(respuesta.status_code, 200, respuesta.data)

    def test_ida_con_casas_pendientes_no_finaliza_ni_recibe_el_inspector(self):
        self.ruta.sentido = 'hacia_colegio'
        self.ruta.save(update_fields=['sentido', 'updated_at'])
        self.ruta.estudiantes_abordados.add(self.seba)
        self.ruta.paradas_completadas.add(self.seba)

        respuesta = self._finalizar()
        self.assertEqual(respuesta.status_code, 409)
        self.assertNotIn('requiere_recepcion_institucional', respuesta.data)
        self.assertIn('Otro', respuesta.data['message'])

        self.client.force_authenticate(self.inspector_user)
        qr = self.client.post('/api/rutas/generar-qr-entrega/', {}, format='json').data['qr_payload']
        self.client.force_authenticate(self.conductor_user)
        consulta = self.client.post('/api/rutas/consultar-qr-entrega/', {'qr_payload': qr}, format='json')
        self.assertEqual(consulta.status_code, 409)
        confirmacion = self.client.post(
            '/api/rutas/confirmar-entrega-multiple/',
            {'estudiante_ids': [self.seba.id], 'qr_payload': qr}, format='json',
        )
        self.assertEqual(confirmacion.status_code, 409)
        self.assertFalse(self.ruta.estudiantes_entregados.exists())

    def test_ida_completa_pide_recepcion_del_inspector(self):
        self.ruta.sentido = 'hacia_colegio'
        self.ruta.save(update_fields=['sentido', 'updated_at'])
        self.ruta.estudiantes_abordados.add(self.seba, self.otro)
        self.ruta.paradas_completadas.add(self.seba, self.otro)
        respuesta = self._finalizar()
        self.assertEqual(respuesta.status_code, 409)
        self.assertTrue(respuesta.data['requiere_recepcion_institucional'])

    def test_paradas_separan_apoderado_autorizados_e_inspector(self):
        for nombre, rut in (('Felipe', '21900121-1'), ('Abuela', '9.999.999-9'), ('Natalia', '15.603.923-3')):
            PersonaAutorizada.objects.create(
                estudiante=self.seba, apoderado=self.apoderado, colegio=self.colegio, nombre=nombre, rut=rut,
            )
        self.seba.persona_autorizada = 'Natalia'
        self.seba.rut_persona_autorizada = '15603923-3'
        self.seba.save(update_fields=['persona_autorizada', 'rut_persona_autorizada'])

        ruta = self.client.get('/api/rutas/mi-ruta/')
        self.assertEqual(ruta.status_code, 200)
        paradas = {parada['estudiante_id']: parada for parada in ruta.data['paradas']}

        seba = paradas[self.seba.id]
        self.assertEqual(sorted(p['nombre'] for p in seba['personas_autorizadas']), ['Abuela', 'Felipe'])
        self.assertEqual(seba['inspectores'], ['Natalia'])
        self.assertEqual(seba['apoderado_nombre'], 'Ana Apoderada')
        self.assertEqual(paradas[self.otro.id]['personas_autorizadas'], [])
        self.assertEqual(paradas[self.otro.id]['inspectores'], ['Natalia'])

    def test_apoderado_no_registra_a_un_inspector_como_autorizado(self):
        self.client.force_authenticate(self.apoderado.usuario)
        respuesta = self.client.post(
            f'/api/estudiantes/{self.seba.id}/personas-autorizadas/',
            {'nombre': 'Natalia', 'rut': '15.603.923-3'}, format='json',
        )
        self.assertEqual(respuesta.status_code, 400)
        self.assertFalse(PersonaAutorizada.objects.exists())
