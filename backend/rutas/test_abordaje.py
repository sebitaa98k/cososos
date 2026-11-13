from datetime import date

from django.test import override_settings
from rest_framework.test import APITestCase

from usuarios.models import (
    CodigoQREntrega,
    Colegio,
    Estudiante,
    Furgon,
    Notificacion,
    PerfilApoderado,
    PerfilConductor,
    Ruta,
    Usuario,
)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])


def _furgon_en_la_casa(ruta, estudiante):
    """Con la regla de los 100 m, el conductor marca la subida o la ausencia estando en la casa del niño."""
    from django.utils import timezone
    Ruta.objects.filter(pk=ruta.pk).update(
        ultima_latitud=estudiante.latitud, ultima_longitud=estudiante.longitud,
        precision_gps_metros=5, ubicacion_actualizada_en=timezone.now(),
    )


class AbordajeRecorridoIdaTests(APITestCase):
    """Ida con 3 estudiantes en orden: Juan, Pepito y Felipe."""

    def setUp(self):
        self.colegio = Colegio.objects.create(
            nombre='Colegio Ida', direccion='Colegio 100', comuna='Santiago',
            latitud='-33.448000', longitud='-70.668000',
        )
        self.conductor_user = Usuario.objects.create_user(
            username='conductor-ida', email='conductor-ida@example.com', password='test1234',
            rol='conductor', colegio=self.colegio,
        )
        self.conductor = PerfilConductor.objects.create(
            usuario=self.conductor_user, colegio=self.colegio, rut='22.222.222-2'
        )
        furgon = Furgon.objects.create(
            colegio=self.colegio, patente='IDA-01', marca_modelo='Van', capacidad=10,
        )
        # En línea desde el furgón hacia el colegio: el orden óptimo es Juan, Pepito, Felipe.
        self.juan = self.crear_estudiante('Juan', '10.000.001-1', '-33.410000', '-70.610000')
        self.pepito = self.crear_estudiante('Pepito', '10.000.002-2', '-33.420000', '-70.630000')
        self.felipe = self.crear_estudiante('Felipe', '10.000.003-3', '-33.435000', '-70.650000')
        self.ruta = Ruta.objects.create(
            nombre='Ida mañana', sentido='hacia_colegio', colegio=self.colegio,
            conductor_perfil=self.conductor, furgon=furgon, estado='activa',
        )
        self.ruta.estudiantes.set([self.juan, self.pepito, self.felipe])
        self.client.force_authenticate(self.conductor_user)
        respuesta = self.client.post(
            '/api/rutas/iniciar/',
            {'ruta_id': self.ruta.id, 'latitud': -33.400000, 'longitud': -70.600000},
            format='json',
        )
        self.assertEqual(respuesta.status_code, 200, respuesta.data)

    def crear_estudiante(self, nombre, rut, latitud, longitud):
        usuario = Usuario.objects.create_user(
            username=f'apoderado-{nombre}', email=f'{nombre}@example.com', password='test1234',
            rol='apoderado', colegio=self.colegio,
        )
        apoderado = PerfilApoderado.objects.create(usuario=usuario, colegio=self.colegio, rut=rut)
        return Estudiante.objects.create(
            apoderado=apoderado, colegio=self.colegio, nombre=nombre, apellido='Test',
            rut=rut, fecha_nacimiento=date(2015, 1, 1), curso='5A',
            direccion_principal=f'Calle {nombre} 123', comuna='Quilicura',
            latitud=latitud, longitud=longitud, ubicacion_confirmada=True,
        )

    def escanear_qr(self, estudiante, mover_furgon=True):
        if mover_furgon:
            _furgon_en_la_casa(self.ruta, estudiante)
        self.client.force_authenticate(estudiante.apoderado.usuario)
        generado = self.client.post(
            '/api/rutas/generar-qr-entrega/',
            {'estudiante_id': estudiante.id, 'proposito': 'abordaje'},
            format='json',
        )
        self.assertEqual(generado.status_code, 201, generado.data)
        self.client.force_authenticate(self.conductor_user)
        return self.client.post(
            '/api/rutas/escanear-qr/',
            {'qr_payload': generado.data['qr_payload']},
            format='json',
        )

    def abordar(self, estudiante):
        respuesta = self.escanear_qr(estudiante)
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        return respuesta.data['abordaje']

    def test_abordaje_en_orden_completa_la_parada_y_avanza_al_siguiente(self):
        abordaje = self.abordar(self.juan)

        self.assertFalse(abordaje['fuera_de_domicilio'])
        self.assertEqual(abordaje['siguiente_parada']['estudiante_id'], self.pepito.id)
        self.assertIn('Juan Test subió', abordaje['mensaje'])
        self.assertIn('Siguiente: Pepito Test', abordaje['mensaje'])
        self.assertTrue(self.ruta.paradas_completadas.filter(pk=self.juan.pk).exists())
        self.assertTrue(self.ruta.estudiantes_abordados.filter(pk=self.juan.pk).exists())
        aviso = Notificacion.objects.get(estudiante=self.juan, tipo='estudiante_abordo')
        self.assertIn('en su domicilio', aviso.mensaje)

    def test_no_se_sube_a_un_nino_lejos_de_su_casa(self):
        # Regla de los 100 m: con el furgón en la casa de Juan no se puede subir a Felipe.
        self.abordar(self.juan)
        respuesta = self.escanear_qr(self.felipe, mover_furgon=False)

        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('casa de Felipe Test', respuesta.data['message'])
        self.assertFalse(self.ruta.estudiantes_abordados.filter(pk=self.felipe.pk).exists())
        self.assertFalse(Notificacion.objects.filter(estudiante=self.felipe, tipo='estudiante_abordo').exists())
        # El QR no se gasta: el apoderado puede usarlo cuando el furgón llegue a su casa.
        self.assertFalse(CodigoQREntrega.objects.filter(estudiante=self.felipe, usado_en__isnull=False).exists())

    def test_ultimo_abordaje_indica_que_va_al_colegio(self):
        self.abordar(self.juan)
        self.abordar(self.pepito)
        abordaje = self.abordar(self.felipe)

        self.assertTrue(abordaje['todas_completadas'])
        self.assertIsNone(abordaje['siguiente_parada'])
        self.assertIn('Dirigiéndose al colegio', abordaje['mensaje'])

    def test_escaneo_repetido_no_duplica_aviso(self):
        self.abordar(self.juan)
        respuesta = self.escanear_qr(self.juan)

        self.assertEqual(respuesta.status_code, 409, respuesta.data)
        self.assertTrue(respuesta.data['ya_registrado'])
        self.assertEqual(Notificacion.objects.filter(estudiante=self.juan, tipo='estudiante_abordo').count(), 1)

    def test_marcar_ausente_salta_la_parada_y_avisa_al_apoderado(self):
        self.abordar(self.juan)
        _furgon_en_la_casa(self.ruta, self.pepito)
        respuesta = self.client.post(
            '/api/rutas/marcar-ausente/',
            {'ruta_id': self.ruta.id, 'estudiante_id': self.pepito.id},
            format='json',
        )

        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(respuesta.data['siguiente_parada']['estudiante_id'], self.felipe.id)
        self.assertTrue(Notificacion.objects.filter(estudiante=self.pepito, tipo='estudiante_ausente').exists())
        paradas = {p['estudiante_id']: p for p in self.client.get('/api/rutas/mi-ruta/').data['paradas']}
        self.assertEqual(paradas[self.pepito.id]['estado'], 'ausente')

    def test_ausente_que_luego_sube_queda_como_abordo_fuera_de_domicilio(self):
        _furgon_en_la_casa(self.ruta, self.juan)
        self.client.post(
            '/api/rutas/marcar-ausente/',
            {'ruta_id': self.ruta.id, 'estudiante_id': self.juan.id},
            format='json',
        )
        abordaje = self.abordar(self.juan)

        self.assertTrue(abordaje['fuera_de_domicilio'])
        self.assertFalse(self.ruta.estudiantes_ausentes.filter(pk=self.juan.pk).exists())

    def test_siguiente_parada_se_recalcula_segun_posicion_del_conductor(self):
        # El furgón se desvió hacia el sector de Pepito: ahora conviene pasar primero por él.
        self.client.post(
            '/api/rutas/ubicacion/',
            {'ruta_id': self.ruta.id, 'latitud': -33.430000, 'longitud': -70.660000},
            format='json',
        )
        pendientes = [
            p['estudiante_id'] for p in self.client.get('/api/rutas/mi-ruta/').data['paradas']
            if p['estado'] == 'pendiente'
        ]
        self.assertEqual(pendientes[0], self.pepito.id)

        abordaje = self.abordar(self.pepito)
        self.assertFalse(abordaje['fuera_de_domicilio'])

