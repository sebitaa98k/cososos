from datetime import date
from unittest.mock import patch

from rest_framework.test import APITestCase

from usuarios.models import (
    Colegio, Estudiante, EventoRecorrido, Furgon, Notificacion, PerfilApoderado, PerfilConductor, Ruta, Usuario,
)

from .abordaje import registrar_abordaje, registrar_entrega

SERVICIO_FACIAL = 'usuarios.face_recognition_service.procesar_identificacion_facial'


def _usuario(email, rol, colegio, nombre=''):
    return Usuario.objects.create_user(
        username=email, email=email, password='Password123!', rol=rol, colegio=colegio, first_name=nombre,
    )


class RepartoVueltaTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(
            nombre='Colegio Reparto', direccion='Calle 1', latitud='-33.45', longitud='-70.66',
        )
        self.conductor_user = _usuario('conductor-rep@test.cl', 'conductor', self.colegio, 'Carlos')
        conductor = PerfilConductor.objects.create(
            usuario=self.conductor_user, colegio=self.colegio, rut='11111111-1',
        )
        self.apoderado = PerfilApoderado.objects.create(
            usuario=_usuario('apo-rep@test.cl', 'apoderado', self.colegio, 'Ana'),
            colegio=self.colegio, rut='22222222-2',
        )
        self.seba = self._estudiante('Seba', '33333333-3')
        self.jaime = self._estudiante('Jaime', '44444444-4')
        furgon = Furgon.objects.create(colegio=self.colegio, patente='REPA01', marca_modelo='Van', capacidad=10)
        self.ruta = Ruta.objects.create(
            nombre='Vuelta', colegio=self.colegio, conductor_perfil=conductor, furgon=furgon,
            sentido='desde_colegio', estado='en_ruta',
        )
        self.ruta.estudiantes.add(self.seba, self.jaime)
        self.client.force_authenticate(self.conductor_user)

    def _estudiante(self, nombre, rut):
        return Estudiante.objects.create(
            apoderado=self.apoderado, colegio=self.colegio, nombre=nombre, apellido='Test', rut=rut,
            fecha_nacimiento=date(2015, 1, 1), curso='5 basico', direccion_principal='Calle 2',
            latitud='-33.44', longitud='-70.65', ubicacion_confirmada=True,
        )

    def _post(self, accion, **datos):
        return self.client.post(f'/api/rutas/{accion}/', {'ruta_id': self.ruta.id, **datos}, format='json')

    def _no_subio(self, estudiante):
        return self._post('marcar-ausente', estudiante_id=estudiante.id)

    def _preparar_reparto(self):
        registrar_abordaje(self.ruta, self.seba, metodo='facial')
        self.assertEqual(self._no_subio(self.jaime).status_code, 200)
        respuesta = self._post('iniciar-reparto')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.ruta.refresh_from_db()

    def test_no_se_inicia_con_ninos_sin_resolver(self):
        registrar_abordaje(self.ruta, self.seba, metodo='facial')
        respuesta = self._post('iniciar-reparto')
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('Jaime', respuesta.data['message'])

    def test_no_se_inicia_sin_nadie_a_bordo(self):
        self._no_subio(self.seba)
        self._no_subio(self.jaime)
        self.assertEqual(self._post('iniciar-reparto').status_code, 400)

    def test_no_se_entrega_antes_del_reparto(self):
        registrar_abordaje(self.ruta, self.seba, metodo='facial')
        with self.assertRaisesMessage(ValueError, 'iniciar el reparto'):
            registrar_entrega(self.ruta, self.seba, None, 'facial')

    def test_tras_el_reparto_no_sube_nadie_y_se_puede_entregar(self):
        self._preparar_reparto()
        with self.assertRaisesMessage(ValueError, 'reparto ya comenzó'):
            registrar_abordaje(self.ruta, self.jaime, metodo='facial')
        self.assertEqual(self._post('corregir-abordaje', estudiante_id=self.seba.id).status_code, 400)
        registrar_entrega(self.ruta, self.seba, None, 'facial')
        self.assertTrue(self.ruta.estudiantes_entregados.filter(pk=self.seba.pk).exists())
        self.assertTrue(EventoRecorrido.objects.filter(tipo='inicio_reparto').exists())

    def test_el_atrasado_sube_y_se_corrige_el_aviso(self):
        self._no_subio(self.jaime)
        registrar_abordaje(self.ruta, self.jaime, metodo='facial')
        self.assertTrue(self.ruta.estudiantes_abordados.filter(pk=self.jaime.pk).exists())
        self.assertFalse(self.ruta.estudiantes_ausentes.filter(pk=self.jaime.pk).exists())
        self.assertTrue(Notificacion.objects.filter(mensaje__startswith='Corrección: Jaime').exists())

    def test_corregir_deja_como_no_subio_y_puede_volver_a_subir(self):
        registrar_abordaje(self.ruta, self.seba, metodo='facial')
        respuesta = self._post('corregir-abordaje', estudiante_id=self.seba.id)
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertFalse(self.ruta.estudiantes_abordados.filter(pk=self.seba.pk).exists())
        self.assertTrue(self.ruta.estudiantes_ausentes.filter(pk=self.seba.pk).exists())
        registrar_abordaje(self.ruta, self.seba, metodo='facial')
        self.assertTrue(self.ruta.estudiantes_abordados.filter(pk=self.seba.pk).exists())

    def test_rostro_sin_confirmar_no_registra_nada(self):
        coincidencia = {'coincidencia': True, 'estudiante_id': self.seba.id, 'mensaje': 'ok'}
        with patch(SERVICIO_FACIAL, return_value=dict(coincidencia)):
            sin = self.client.post(
                '/api/rutas/escaneo-facial/', {'imagen': 'x', 'modo': 'abordar', 'confirmar': False}, format='json',
            )
        self.assertEqual(sin.status_code, 200, sin.data)
        self.assertFalse(self.ruta.estudiantes_abordados.exists())
        with patch(SERVICIO_FACIAL, return_value=dict(coincidencia)):
            con = self.client.post(
                '/api/rutas/escaneo-facial/', {'imagen': 'x', 'modo': 'abordar', 'confirmar': True}, format='json',
            )
        self.assertEqual(con.status_code, 200, con.data)
        self.assertTrue(self.ruta.estudiantes_abordados.filter(pk=self.seba.pk).exists())
