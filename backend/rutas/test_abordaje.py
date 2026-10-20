from datetime import date

from django.test import override_settings
from rest_framework.test import APITestCase

from usuarios.models import (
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

    def abordar(self, estudiante):
        self.client.force_authenticate(estudiante.apoderado.usuario)
        generado = self.client.post(
            '/api/rutas/generar-qr-entrega/',
            {'estudiante_id': estudiante.id, 'proposito': 'abordaje'},
            format='json',
        )
        self.assertEqual(generado.status_code, 201, generado.data)
        self.client.force_authenticate(self.conductor_user)
        respuesta = self.client.post(
            '/api/rutas/escanear-qr/',
            {'qr_payload': generado.data['qr_payload']},
            format='json',
        )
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

    def test_abordaje_fuera_de_orden_se_acepta_y_avisa_fuera_de_domicilio(self):
        self.abordar(self.juan)
        abordaje = self.abordar(self.felipe)

        self.assertTrue(abordaje['fuera_de_domicilio'])
        # Felipe ya subió: su casa sale del recorrido y el siguiente sigue siendo Pepito.
        self.assertEqual(abordaje['siguiente_parada']['estudiante_id'], self.pepito.id)
        aviso = Notificacion.objects.get(estudiante=self.felipe, tipo='estudiante_abordo')
        self.assertIn('fuera de su domicilio', aviso.mensaje)

        paradas = {p['estudiante_id']: p for p in self.client.get('/api/rutas/mi-ruta/').data['paradas']}
        self.assertEqual(paradas[self.felipe.id]['estado'], 'completada')
        self.assertEqual(paradas[self.pepito.id]['estado'], 'pendiente')

    def test_ultimo_abordaje_indica_que_va_al_colegio(self):
        self.abordar(self.juan)
        self.abordar(self.pepito)
        abordaje = self.abordar(self.felipe)

        self.assertTrue(abordaje['todas_completadas'])
        self.assertIsNone(abordaje['siguiente_parada'])
        self.assertIn('Dirigiéndose al colegio', abordaje['mensaje'])

    def test_escaneo_repetido_no_duplica_aviso(self):
        self.abordar(self.juan)
        abordaje = self.abordar(self.juan)

        self.assertTrue(abordaje['ya_registrado'])
        self.assertEqual(Notificacion.objects.filter(estudiante=self.juan, tipo='estudiante_abordo').count(), 1)

    def test_marcar_ausente_salta_la_parada_y_avisa_al_apoderado(self):
        self.abordar(self.juan)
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

    def test_no_se_puede_marcar_ausente_en_la_vuelta(self):
        self.ruta.sentido = 'desde_colegio'
        self.ruta.save(update_fields=['sentido'])
        respuesta = self.client.post(
            '/api/rutas/marcar-ausente/',
            {'ruta_id': self.ruta.id, 'estudiante_id': self.juan.id},
            format='json',
        )
        self.assertEqual(respuesta.status_code, 400)
