from datetime import date, time

from rest_framework.test import APITestCase

from usuarios.pruebas import asignar_sede
from usuarios.models import (
    Colegio, Estudiante, Furgon, Notificacion, PerfilApoderado, PerfilConductor, PerfilDelegado, Ruta, Usuario,
)

from .abordaje import registrar_abordaje, registrar_entrega
from .donde_esta import donde_esta_hoy
from usuarios.terminos import VERSION_VIGENTE


def _usuario(email, rol, colegio, nombre=''):
    return Usuario.objects.create_user(
        username=email, email=email, password='Password123!', rol=rol, colegio=colegio, first_name=nombre,
        terminos_version_aceptada=VERSION_VIGENTE,
    )


class DondeEstaHoyTests(APITestCase):
    """Sin ruta en curso, la familia ve si el estudiante quedó en casa o en el colegio."""

    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio A', direccion='Calle 1', latitud='-33.45', longitud='-70.66')
        self.conductor_user = _usuario('conductor@example.com', 'conductor', self.colegio, 'Carlos')
        self.conductor = PerfilConductor.objects.create(usuario=self.conductor_user, colegio=self.colegio, rut='11111111-1')
        self.apoderado_user = _usuario('apoderado@example.com', 'apoderado', self.colegio, 'Ana')
        self.apoderado = PerfilApoderado.objects.create(usuario=self.apoderado_user, colegio=self.colegio, rut='22222222-2')
        self.inspector = asignar_sede(PerfilDelegado.objects.create(
            usuario=_usuario('inspector@example.com', 'delegado', self.colegio, 'Natalia'),
            colegio=self.colegio, rut='15603923-3', tipo_delegado='inspector',
        ))
        self.seba = self._estudiante('Seba', '33333333-3')
        self.jaime = self._estudiante('Jaime', '44444444-4')
        furgon = Furgon.objects.create(colegio=self.colegio, patente='DOND01', marca_modelo='Van', capacidad=10)
        self.ruta = Ruta.objects.create(
            nombre='Ruta ida', colegio=self.colegio, conductor_perfil=self.conductor, furgon=furgon,
            sentido='hacia_colegio', estado='activa', hora_programada=time(7, 30),
        )
        self.ruta.estudiantes.add(self.seba, self.jaime)

    def _estudiante(self, nombre, rut):
        return Estudiante.objects.create(
            apoderado=self.apoderado, colegio=self.colegio, nombre=nombre, apellido='Test', rut=rut,
            fecha_nacimiento=date(2015, 1, 1), curso='5 basico', direccion_principal='Calle 2',
            latitud='-33.44', longitud='-70.65', ubicacion_confirmada=True,
        )

    def _post_conductor(self, url, datos):
        self.client.force_authenticate(self.conductor_user)
        return self.client.post(url, datos, format='json')

    def _recorrer_ida(self):
        self.assertEqual(self._post_conductor('/api/rutas/iniciar/', {'ruta_id': self.ruta.id}).status_code, 200)
        self.ruta.refresh_from_db()
        registrar_abordaje(self.ruta, self.seba, metodo='facial')
        self.ruta.refresh_from_db()
        respuesta = self._post_conductor('/api/rutas/marcar-ausente/', {'ruta_id': self.ruta.id, 'estudiante_id': self.jaime.id})
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        registrar_entrega(self.ruta, self.seba, self.inspector, 'qr')
        return self._post_conductor('/api/rutas/finalizar/', {'ruta_id': self.ruta.id})

    def test_sin_recorridos_hoy(self):
        self.assertIsNone(donde_esta_hoy(self.seba)['lugar'])

    def test_tras_la_ida_uno_queda_en_el_colegio_y_el_ausente_en_casa(self):
        self._recorrer_ida()
        self.assertEqual(donde_esta_hoy(self.seba)['lugar'], 'colegio')
        self.assertEqual(donde_esta_hoy(self.jaime)['lugar'], 'casa')

    def test_el_conductor_recibe_un_resumen_claro_al_terminar(self):
        respuesta = self._recorrer_ida()
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        mensaje = respuesta.data['message']
        self.assertIn('Terminaste la ruta de ida "Ruta ida"', mensaje)
        self.assertIn('1 llegó al colegio', mensaje)
        self.assertIn('1 no viajó', mensaje)

    def test_el_apoderado_recibe_donde_quedo_su_hijo(self):
        self._recorrer_ida()
        notificacion = Notificacion.objects.filter(tipo='ruta_finalizada', estudiante=self.seba).first()
        self.assertEqual(notificacion.titulo, 'Ruta de ida terminada')
        self.assertIn('Llegó al colegio', notificacion.mensaje)

    def test_el_seguimiento_informa_la_ruta_terminada_y_donde_esta(self):
        self._recorrer_ida()
        self.client.force_authenticate(self.apoderado_user)
        respuesta = self.client.get('/api/seguimiento/', {'estudiante_id': self.seba.id})
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(respuesta.data['estudiante']['donde_esta']['lugar'], 'colegio')
        self.assertEqual(respuesta.data['ultima_ruta_terminada']['nombre'], 'Ruta ida')
