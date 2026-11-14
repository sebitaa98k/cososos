from datetime import date, timedelta

from django.utils import timezone
from rest_framework.test import APITestCase

from usuarios.pruebas import asignar_sede
from usuarios.models import (
    Colegio, Estudiante, EventoRecorrido, Furgon, Notificacion, PerfilApoderado, PerfilConductor, PerfilDelegado,
    PersonaAutorizada, Ruta, Usuario,
)

from .abordaje import cola_de_entrega, registrar_entrega


def _usuario(email, rol, colegio, nombre=''):
    return Usuario.objects.create_user(
        username=email, email=email, password='Password123!', rol=rol, colegio=colegio, first_name=nombre,
    )


class NoRecibidoTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(
            nombre='Colegio NR', direccion='Calle 1', latitud='-33.4500', longitud='-70.6600',
        )
        self.conductor_user = _usuario('conductor-nr@test.cl', 'conductor', self.colegio, 'Carlos')
        conductor = PerfilConductor.objects.create(
            usuario=self.conductor_user, colegio=self.colegio, rut='11111111-1',
        )
        self.apoderado = PerfilApoderado.objects.create(
            usuario=_usuario('apo-nr@test.cl', 'apoderado', self.colegio, 'Ana'),
            colegio=self.colegio, rut='22222222-2', telefono='+56911111111',
        )
        self.inspector = asignar_sede(PerfilDelegado.objects.create(
            usuario=_usuario('insp-nr@test.cl', 'delegado', self.colegio, 'Natalia'),
            colegio=self.colegio, rut='15603923-3', tipo_delegado='inspector',
        ))
        # Por cercanía al colegio: Uno, Dos, Tres.
        self.uno = self._estudiante('Uno', '33333333-3', '-33.4510')
        self.dos = self._estudiante('Dos', '44444444-4', '-33.4600')
        self.tres = self._estudiante('Tres', '55555555-5', '-33.4700')
        furgon = Furgon.objects.create(colegio=self.colegio, patente='NORE01', marca_modelo='Van', capacidad=10)
        self.ruta = Ruta.objects.create(
            nombre='Vuelta', colegio=self.colegio, conductor_perfil=conductor, furgon=furgon,
            sentido='desde_colegio', estado='en_ruta', reparto_iniciado_en=timezone.now(),
        )
        self.ruta.estudiantes.add(self.uno, self.dos, self.tres)
        self.ruta.estudiantes_abordados.add(self.uno, self.dos, self.tres)
        self.client.force_authenticate(self.conductor_user)

    def _estudiante(self, nombre, rut, latitud):
        return Estudiante.objects.create(
            apoderado=self.apoderado, colegio=self.colegio, nombre=nombre, apellido='Test', rut=rut,
            fecha_nacimiento=date(2015, 1, 1), curso='5 basico', direccion_principal='Calle 2',
            latitud=latitud, longitud='-70.6600', ubicacion_confirmada=True,
        )

    def _post(self, accion, estudiante, **datos):
        return self.client.post(
            f'/api/rutas/{accion}/', {'ruta_id': self.ruta.id, 'estudiante_id': estudiante.id, **datos}, format='json',
        )

    def _llamar(self, estudiante):
        return self._post('registrar-llamada', estudiante, contacto_id='apoderado')

    def _no_recibido(self, estudiante):
        self.assertEqual(self._llamar(estudiante).status_code, 200)
        respuesta = self._post('no-recibido', estudiante)
        self.assertEqual(respuesta.status_code, 200, respuesta.data)

    def _orden(self):
        return [e.nombre for e in cola_de_entrega(Ruta.objects.get(pk=self.ruta.pk))]

    def test_se_entrega_solo_en_el_orden_fijado(self):
        self.assertEqual(self._orden(), ['Uno', 'Dos', 'Tres'])
        with self.assertRaisesMessage(ValueError, 'Primero corresponde entregar a Uno Test'):
            registrar_entrega(self.ruta, self.tres, None, 'facial')
        registrar_entrega(self.ruta, self.uno, None, 'facial')
        self.assertEqual(self._orden(), ['Dos', 'Tres'])

    def test_contactos_muestran_telefono_y_no_al_inspector(self):
        PersonaAutorizada.objects.create(
            estudiante=self.uno, apoderado=self.apoderado, colegio=self.colegio,
            nombre='Felipe', rut='66666666-6', telefono='+56922222222',
        )
        PersonaAutorizada.objects.create(
            estudiante=self.uno, apoderado=self.apoderado, colegio=self.colegio,
            nombre='Natalia', rut=self.inspector.rut,
        )
        contactos = self._post('contactos-estudiante', self.uno).data['contactos']
        self.assertEqual(
            [(c['rol'], c['nombre'], c['telefono']) for c in contactos],
            [('Apoderado', 'Ana', '+56911111111'), ('Persona autorizada', 'Felipe', '+56922222222')],
        )

    def test_llamada_fuera_de_turno_no_habilita_no_recibido(self):
        respuesta = self._llamar(self.tres)
        self.assertFalse(respuesta.data['habilita_no_recibido'])
        self.assertTrue(EventoRecorrido.objects.filter(tipo='llamada', estudiante=self.tres).exists())
        self.assertEqual(self._post('no-recibido', self.tres).status_code, 400)

    def test_sin_llamar_no_se_puede_marcar(self):
        respuesta = self._post('no-recibido', self.uno)
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('llamar', respuesta.data['message'])

    def test_no_recibido_sigue_a_bordo_avisa_y_pasa_al_siguiente(self):
        self._no_recibido(self.uno)
        self.assertEqual(self._orden(), ['Dos', 'Tres'])
        self.assertTrue(self.ruta.estudiantes_abordados.filter(pk=self.uno.pk).exists())
        self.assertTrue(Notificacion.objects.filter(titulo='No se pudo entregar', estudiante=self.uno).exists())
        with self.assertRaisesMessage(ValueError, 'vuelve al colegio'):
            registrar_entrega(self.ruta, self.uno, self.apoderado, 'qr')

    def test_apoderado_disponible_vuelve_al_recorrido_y_exige_llamar_de_nuevo(self):
        self._no_recibido(self.uno)
        registrar_entrega(self.ruta, self.dos, None, 'facial')
        respuesta = self._post('apoderado-disponible', self.uno)
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(self._orden(), ['Uno', 'Tres'])
        ruta = Ruta.objects.get(pk=self.ruta.pk)
        self.assertFalse(ruta.estudiantes_no_recibidos.exists())
        self.assertFalse(ruta.estudiantes_llamados.exists())
        self.assertTrue(EventoRecorrido.objects.filter(tipo='reincorporado').exists())

    def _reincorporar_con_furgon_cerca_de_tres(self, antiguedad_minutos=0):
        self._no_recibido(self.uno)
        registrar_entrega(self.ruta, self.dos, None, 'facial')
        Ruta.objects.filter(pk=self.ruta.pk).update(
            ultima_latitud='-33.469800', ultima_longitud='-70.660000',
            ubicacion_actualizada_en=timezone.now() - timedelta(minutes=antiguedad_minutos),
        )
        respuesta = self._post('apoderado-disponible', self.uno)
        self.assertEqual(respuesta.status_code, 200, respuesta.data)

    def test_al_reincorporar_el_orden_parte_desde_el_furgon(self):
        self._reincorporar_con_furgon_cerca_de_tres()
        self.assertEqual(self._orden(), ['Tres', 'Uno'])

    def test_el_orden_no_cambia_mientras_el_furgon_avanza(self):
        self._reincorporar_con_furgon_cerca_de_tres()
        Ruta.objects.filter(pk=self.ruta.pk).update(ultima_latitud='-33.451000')
        self.assertEqual(self._orden(), ['Tres', 'Uno'])

    def test_tras_la_siguiente_entrega_vuelve_a_partir_de_la_ultima_casa(self):
        self._reincorporar_con_furgon_cerca_de_tres()
        registrar_entrega(self.ruta, self.tres, None, 'facial')
        self.assertIsNone(Ruta.objects.get(pk=self.ruta.pk).origen_recalculo_latitud)

    def test_gps_antiguo_usa_la_ultima_casa(self):
        self._reincorporar_con_furgon_cerca_de_tres(antiguedad_minutos=10)
        self.assertEqual(self._orden(), ['Uno', 'Tres'])

    def test_no_finaliza_sin_recepcion_del_inspector(self):
        self._no_recibido(self.uno)
        registrar_entrega(self.ruta, self.dos, None, 'facial')
        registrar_entrega(self.ruta, self.tres, None, 'facial')

        respuesta = self.client.post('/api/rutas/finalizar/', {'ruta_id': self.ruta.id}, format='json')
        self.assertEqual(respuesta.status_code, 409, respuesta.data)
        self.assertTrue(respuesta.data['requiere_recepcion_institucional'])

        entrega = registrar_entrega(self.ruta, self.uno, self.inspector, 'qr')
        self.assertEqual(entrega['destino'], self.colegio.direccion_completa or self.colegio.nombre)
        respuesta = self.client.post('/api/rutas/finalizar/', {'ruta_id': self.ruta.id}, format='json')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)

    def test_inspector_no_recibe_a_quien_va_a_su_casa(self):
        with self.assertRaisesMessage(ValueError, 'quienes vuelven al colegio'):
            registrar_entrega(self.ruta, self.uno, self.inspector, 'qr')

    def test_avisa_una_vez_a_inspector_y_persona_autorizada(self):
        felipe = PerfilDelegado.objects.create(
            usuario=_usuario('felipe-nr@test.cl', 'delegado', self.colegio, 'Felipe'),
            colegio=self.colegio, rut='66666666-6',
        )
        PersonaAutorizada.objects.create(
            estudiante=self.uno, apoderado=self.apoderado, colegio=self.colegio,
            perfil_delegado=felipe, nombre='Felipe', rut=felipe.rut,
        )
        self._no_recibido(self.uno)
        self._post('apoderado-disponible', self.uno)
        for titulo in ('Vuelve al colegio', 'Ya no vuelve al colegio'):
            destinatarios = Notificacion.objects.filter(titulo=titulo).values_list('destinatario__email', flat=True)
            self.assertCountEqual(destinatarios, ['insp-nr@test.cl', 'felipe-nr@test.cl'])
        self.assertEqual(Notificacion.objects.filter(titulo='Entrega reprogramada').count(), 1)

    def test_no_recibido_queda_en_la_auditoria(self):
        self._no_recibido(self.uno)
        self.assertEqual(
            list(EventoRecorrido.objects.filter(estudiante=self.uno).values_list('tipo', flat=True)),
            ['llamada', 'no_recibido'],
        )
