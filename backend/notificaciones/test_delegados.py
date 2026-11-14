from datetime import date

from django.test import override_settings
from rest_framework.test import APITestCase

from usuarios.pruebas import asignar_sede
from usuarios.models import (
    Colegio,
    Estudiante,
    Notificacion,
    PerfilApoderado,
    PerfilDelegado,
    PersonaAutorizada,
    Ruta,
    Usuario,
)
from usuarios.push_service import crear_y_despachar_notificacion, notificar_delegados


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class NotificacionesDelegadoTests(APITestCase):
    """Cada delegado recibe sus propias notificaciones, según el tramo en que recibe al estudiante."""

    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio Avisos', direccion='Colegio 1')
        self.apoderado_user = Usuario.objects.create_user(
            username='apoderado-avisos', email='apoderado-avisos@example.com', password='test1234',
            rol='apoderado', colegio=self.colegio,
        )
        self.apoderado = PerfilApoderado.objects.create(
            usuario=self.apoderado_user, colegio=self.colegio, rut='11.111.111-1'
        )
        self.estudiante = Estudiante.objects.create(
            apoderado=self.apoderado, colegio=self.colegio, nombre='Pepito', apellido='Test',
            rut='20.000.001-1', fecha_nacimiento=date(2015, 1, 1), curso='5A',
            direccion_principal='Calle 123',
        )
        self.autorizado_user, self.autorizado = self.crear_delegado('autorizado', '13.333.333-3')
        PersonaAutorizada.objects.create(
            estudiante=self.estudiante, apoderado=self.apoderado, colegio=self.colegio,
            perfil_delegado=self.autorizado, nombre='Tía Ana', rut='13.333.333-3',
        )
        self.inspector_user, self.inspector = self.crear_delegado('inspector', '14.444.444-4')
        self.ida = Ruta.objects.create(nombre='Ida', sentido='hacia_colegio', colegio=self.colegio)
        self.vuelta = Ruta.objects.create(nombre='Vuelta', sentido='desde_colegio', colegio=self.colegio)

    def crear_delegado(self, tipo, rut):
        usuario = Usuario.objects.create_user(
            username=f'delegado-{tipo}', email=f'{tipo}@example.com', password='test1234',
            rol='delegado', colegio=self.colegio,
        )
        perfil = PerfilDelegado.objects.create(
            usuario=usuario, colegio=self.colegio, rut=rut, tipo_delegado=tipo
        )
        if tipo == 'inspector':
            asignar_sede(perfil)
        return usuario, perfil

    def avisar(self, tipo, ruta, mensaje='Pepito subió al furgón.'):
        return crear_y_despachar_notificacion(
            apoderado=self.apoderado, titulo='Aviso', mensaje=mensaje,
            tipo=tipo, estudiante=self.estudiante, ruta=ruta,
        )

    def recibidas(self, usuario):
        return list(Notificacion.objects.filter(destinatario=usuario).values_list('tipo', flat=True))

    def test_persona_autorizada_recibe_la_vuelta_y_el_inspector_la_ida(self):
        self.avisar('estudiante_abordo', self.vuelta)
        self.avisar('estudiante_llego', self.ida)

        self.assertEqual(self.recibidas(self.autorizado_user), ['estudiante_abordo'])
        self.assertEqual(self.recibidas(self.inspector_user), ['estudiante_llego'])

    def test_emergencias_llegan_a_ambos_en_cualquier_tramo(self):
        self.avisar('emergencia', self.ida)

        self.assertEqual(self.recibidas(self.autorizado_user), ['emergencia'])
        self.assertEqual(self.recibidas(self.inspector_user), ['emergencia'])

    def test_avisos_propios_del_apoderado_no_llegan_a_delegados(self):
        self.avisar('estudiante_ausente', self.vuelta)
        self.avisar('aviso_sistema', self.vuelta)

        self.assertEqual(self.recibidas(self.autorizado_user), [])
        self.assertEqual(self.recibidas(self.inspector_user), [])

    def test_mensaje_delegado_reemplaza_el_texto_del_apoderado(self):
        crear_y_despachar_notificacion(
            apoderado=self.apoderado, titulo='Subió', mensaje='Se anuló tu aviso de inasistencia.',
            tipo='estudiante_abordo', estudiante=self.estudiante, ruta=self.vuelta,
            mensaje_delegado='Pepito subió al furgón.',
        )
        aviso = Notificacion.objects.get(destinatario=self.autorizado_user)
        self.assertEqual(aviso.mensaje, 'Pepito subió al furgón.')

    def test_aviso_grupal_no_se_duplica_por_delegado(self):
        hermano = Estudiante.objects.create(
            apoderado=self.apoderado, colegio=self.colegio, nombre='Juanito', apellido='Test',
            rut='20.000.002-2', fecha_nacimiento=date(2016, 1, 1), curso='3A',
            direccion_principal='Calle 123',
        )
        notificados = notificar_delegados(
            [self.estudiante, hermano], 'Emergencia', 'Emergencia en ruta', 'emergencia', self.vuelta
        )
        self.assertEqual(notificados, 2)
        self.assertEqual(self.recibidas(self.inspector_user), ['emergencia'])

    def test_el_delegado_lee_sus_avisos_sin_afectar_al_apoderado(self):
        self.avisar('estudiante_abordo', self.vuelta)

        self.client.force_authenticate(self.autorizado_user)
        lista = self.client.get('/api/notificaciones/').data
        self.assertEqual(lista['no_leidas_count'], 1)
        self.assertEqual(lista['notificaciones'][0]['tipo'], 'estudiante_abordo')
        self.client.post('/api/notificaciones/marcar-todas-leidas/')
        self.client.delete('/api/notificaciones/eliminar-todas/')

        self.client.force_authenticate(self.apoderado_user)
        lista = self.client.get('/api/notificaciones/').data
        self.assertEqual(lista['no_leidas_count'], 1)
        self.assertEqual(len(lista['notificaciones']), 1)

    def test_quien_recibe_al_estudiante_no_se_notifica_a_si_mismo(self):
        crear_y_despachar_notificacion(
            apoderado=self.apoderado, titulo='Entregado', mensaje='Pepito fue entregado.',
            tipo='estudiante_llego', estudiante=self.estudiante, ruta=self.vuelta,
            excluir_delegado=self.autorizado,
        )
        self.assertEqual(self.recibidas(self.autorizado_user), [])
