from datetime import date

from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import (
    Colegio, Estudiante, Furgon, PerfilApoderado, PerfilConductor,
    PerfilDelegado, PersonaAutorizada, Ruta, Usuario,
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
            # Su apoderado autorizó la biometría de este hijo: sin rostro, cuenta como pendiente.
            'autoriza_biometria': True,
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
            self.colegio_a, self.apoderado_a, '10.000.001-6',
            conductor=None,
            persona_autorizada='',
            rut_persona_autorizada='',
        )
        self._crear_persona_autorizada(completo, '55.555.555-5')

        incompleto = self._crear_estudiante(
            self.colegio_a, self.apoderado_a, '10.000.002-4',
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
            'sedes_sin_inspector': 0,
            'rutas_sin_furgon': 0,
        })

    def test_cinco_conteos_quedan_aislados_por_colegio(self):
        estudiante_b = self._crear_estudiante(
            self.colegio_b, self.apoderado_b, '20.000.001-3',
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
            'sedes_sin_inspector': 0,
            'rutas_sin_furgon': 0,
        })

    def test_activa_en_ruta_y_finalizada_son_asignaciones_operacionales(self):
        casos = (
            ('activa', self.conductor_a, 'ALOP01'),
            ('en_ruta', self.conductor_a, 'ALOP02'),
            ('finalizada', self.conductor_a, 'ALOP03'),
            ('finalizada', None, 'ALOP04'),
            ('inactiva', None, 'ALOP05'),
        )
        for indice, (estado, conductor, patente) in enumerate(casos, start=1):
            estudiante = self._crear_estudiante(
                self.colegio_a, self.apoderado_a, f'30.000.00{indice}-{indice}'
            )
            self._crear_persona_autorizada(estudiante, f'40.000.00{indice}-{indice}')
            furgon = Furgon.objects.create(
                colegio=self.colegio_a, patente=patente, marca_modelo=estado,
            )
            ruta = Ruta.objects.create(
                nombre=f'Ruta {estado} {indice}', colegio=self.colegio_a,
                conductor_perfil=conductor, furgon=furgon, estado=estado,
            )
            ruta.estudiantes.add(estudiante)

        Furgon.objects.create(
            colegio=self.colegio_a, patente='ALOP06', marca_modelo='Mantenimiento',
            estado='mantenimiento',
        )
        Furgon.objects.create(
            colegio=self.colegio_a, patente='ALOP07', marca_modelo='Operativo sin ruta',
            estado='disponible',
        )

        alertas = self.client.get('/api/dashboard/stats/').data['alertas']
        # Solo quedan sin conductor la ruta finalizada sin conductor y la inactiva.
        self.assertEqual(alertas['estudiantes_sin_conductor'], 2)
        self.assertEqual(alertas['furgones_sin_conductor'], 3)
        self.assertEqual(alertas['rutas_sin_conductor'], 1)

    def test_alertas_desaparecen_al_crear_asignacion_operacional(self):
        estudiante = self._crear_estudiante(
            self.colegio_a, self.apoderado_a, '31.000.001-9'
        )
        self._crear_persona_autorizada(estudiante, '41.000.001-6')
        furgon = Furgon.objects.create(
            colegio=self.colegio_a, patente='ALRS01', marca_modelo='Resolución',
        )

        antes = self.client.get('/api/dashboard/stats/').data['alertas']
        self.assertEqual(antes['estudiantes_sin_conductor'], 1)
        self.assertEqual(antes['furgones_sin_conductor'], 1)

        ruta = Ruta.objects.create(
            nombre='Ruta operacional válida', colegio=self.colegio_a,
            conductor_perfil=self.conductor_a, furgon=furgon, estado='activa',
        )
        ruta.estudiantes.add(estudiante)

        despues = self.client.get('/api/dashboard/stats/').data['alertas']
        self.assertEqual(despues['estudiantes_sin_conductor'], 0)
        self.assertEqual(despues['furgones_sin_conductor'], 0)

    def test_eliminar_conductor_reactiva_alertas_operacionales(self):
        estudiante = self._crear_estudiante(
            self.colegio_a, self.apoderado_a, '32.000.001-7'
        )
        self._crear_persona_autorizada(estudiante, '42.000.001-4')
        furgon = Furgon.objects.create(
            colegio=self.colegio_a, patente='ALED01', marca_modelo='Eliminación',
        )
        ruta = Ruta.objects.create(
            nombre='Ruta pierde conductor', colegio=self.colegio_a,
            conductor_perfil=self.conductor_a, furgon=furgon, estado='en_ruta',
        )
        ruta.estudiantes.add(estudiante)

        self.conductor_a.delete()

        alertas = self.client.get('/api/dashboard/stats/').data['alertas']
        self.assertEqual(alertas['estudiantes_sin_conductor'], 1)
        self.assertEqual(alertas['furgones_sin_conductor'], 1)
        self.assertEqual(alertas['rutas_sin_conductor'], 1)

    def test_embedding_invalido_no_produce_error_y_se_marca_pendiente(self):
        embeddings = ([0.1] * 128, [0.1] * 127, {'valor': 0.1}, 'x' * 128)
        for indice, embedding in enumerate(embeddings, start=1):
            estudiante = self._crear_estudiante(
                self.colegio_a, self.apoderado_a, f'33.000.00{indice}-{indice}',
                embedding_facial=embedding,
            )
            self._crear_persona_autorizada(estudiante, f'43.000.00{indice}-{indice}')

        response = self.client.get('/api/dashboard/stats/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['alertas']['estudiantes_sin_biometria'], 3)

    def test_sin_autorizacion_del_apoderado_no_es_pendiente(self):
        # Su apoderado no autorizó la biometría de este hijo: usa QR, no le falta nada.
        self._crear_estudiante(
            self.colegio_a, self.apoderado_a, '34.000.001-1', embedding_facial=None, autoriza_biometria=False,
        )

        response = self.client.get('/api/dashboard/stats/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['alertas']['estudiantes_sin_biometria'], 0)

    def test_relaciones_cross_colegio_no_alteran_contadores(self):
        estudiante_a = self._crear_estudiante(
            self.colegio_a, self.apoderado_a, '34.000.001-3'
        )
        self._crear_persona_autorizada(estudiante_a, '44.000.001-0')
        furgon_a = Furgon.objects.create(
            colegio=self.colegio_a, patente='ALCC01', marca_modelo='Colegio A',
        )
        ruta_b = Ruta.objects.create(
            nombre='Ruta inconsistente B', colegio=self.colegio_b,
            conductor_perfil=self.conductor_b, furgon=furgon_a, estado='activa',
        )
        ruta_b.estudiantes.add(estudiante_a)

        alertas = self.client.get('/api/dashboard/stats/').data['alertas']
        self.assertEqual(alertas['estudiantes_sin_conductor'], 1)
        self.assertEqual(alertas['furgones_sin_conductor'], 1)
        self.assertEqual(alertas['rutas_sin_conductor'], 0)

    def test_persona_autorizada_no_es_obligatoria_en_datos_de_entrega(self):
        sin_autorizada = self._crear_estudiante(
            self.colegio_a, self.apoderado_a, '36.000.001-K',
            persona_autorizada='', rut_persona_autorizada='',
        )
        ruta = Ruta.objects.create(
            nombre='Ruta opcional', colegio=self.colegio_a,
            conductor_perfil=self.conductor_a, estado='activa',
        )
        ruta.estudiantes.add(sin_autorizada)

        response = self.client.get('/api/dashboard/stats/')
        self.assertEqual(response.data['alertas']['estudiantes_datos_incompletos'], 0)
        listado = {item['id']: item for item in self.client.get('/api/estudiantes/').data}
        self.assertTrue(listado[sin_autorizada.id]['datos_entrega_completos'])

    def test_detalle_muestra_personas_autorizadas_reales_sin_inspector(self):
        estudiante = self._crear_estudiante(self.colegio_a, self.apoderado_a, '36.000.002-8')
        self._crear_persona_autorizada(estudiante, '46.000.001-7')
        usuario = Usuario.objects.create_user(
            username='inspector-alertas@example.com', email='inspector-alertas@example.com',
            password='Password123!', rol='delegado', colegio=self.colegio_a,
        )
        PerfilDelegado.objects.create(
            usuario=usuario, colegio=self.colegio_a, rut='46.000.002-5', tipo_delegado='inspector',
        )
        estudiante.persona_autorizada = 'Inspector'
        estudiante.rut_persona_autorizada = '46.000.002-5'
        estudiante.save(update_fields=['persona_autorizada', 'rut_persona_autorizada'])

        listado = {item['id']: item for item in self.client.get('/api/estudiantes/').data}
        self.assertEqual(
            listado[estudiante.id]['personas_autorizadas'],
            [{'nombre': 'Persona Autorizada Vigente', 'rut': '46000001-7'}],
        )

    def test_listado_expone_las_mismas_condiciones_de_alerta(self):
        completo = self._crear_estudiante(
            self.colegio_a, self.apoderado_a, '35.000.001-1'
        )
        self._crear_persona_autorizada(completo, '45.000.001-9')
        incompleto = self._crear_estudiante(
            self.colegio_a, self.apoderado_a, '35.000.002-K',
            embedding_facial={'tipo': 'incorrecto'}, direccion_principal='',
            ubicacion_confirmada=False, latitud=None, longitud=None,
            persona_autorizada='Texto legacy', rut_persona_autorizada='55.000.002-4',
        )
        ruta = Ruta.objects.create(
            nombre='Ruta listado', colegio=self.colegio_a,
            conductor_perfil=self.conductor_a, estado='activa',
        )
        ruta.estudiantes.add(completo)

        response = self.client.get('/api/estudiantes/')
        por_id = {item['id']: item for item in response.data}

        self.assertTrue(por_id[completo.id]['tiene_biometria'])
        self.assertTrue(por_id[completo.id]['datos_entrega_completos'])
        self.assertTrue(por_id[completo.id]['tiene_conductor_operacional'])
        self.assertFalse(por_id[incompleto.id]['tiene_biometria'])
        self.assertFalse(por_id[incompleto.id]['datos_entrega_completos'])
        self.assertFalse(por_id[incompleto.id]['tiene_conductor_operacional'])
