from datetime import date

from django.test import override_settings
from rest_framework.test import APITestCase

from usuarios.models import (
    Colegio,
    Estudiante,
    Furgon,
    PerfilApoderado,
    Notificacion,
    PerfilConductor,
    Ruta,
    Usuario,
)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class OrdenRecorridoVueltaTests(APITestCase):
    """Vuelta: colegio -> casa más cercana al colegio -> ... -> última casa."""

    def setUp(self):
        self.colegio = Colegio.objects.create(
            nombre='Colegio Vuelta', direccion='Colegio 100', comuna='Quilicura',
            latitud='-33.448000', longitud='-70.668000',
        )
        conductor_user = Usuario.objects.create_user(
            username='conductor-vuelta', email='conductor-vuelta@example.com', password='test1234',
            rol='conductor', colegio=self.colegio,
        )
        conductor = PerfilConductor.objects.create(
            usuario=conductor_user, colegio=self.colegio, rut='22.222.222-2'
        )
        furgon = Furgon.objects.create(
            colegio=self.colegio, patente='VUE-01', marca_modelo='Van', capacidad=10,
        )
        # Creados del más lejano al más cercano al colegio, para no depender del id.
        self.lejano = self.crear_estudiante('Lejano', '20.000.001-1', '-33.400000', '-70.600000')
        self.medio = self.crear_estudiante('Medio', '20.000.002-2', '-33.420000', '-70.630000')
        self.cerca = self.crear_estudiante('Cerca', '20.000.003-3', '-33.440000', '-70.660000')
        self.ruta = Ruta.objects.create(
            nombre='Vuelta tarde', sentido='desde_colegio', colegio=self.colegio,
            conductor_perfil=conductor, furgon=furgon, estado='activa',
        )
        self.ruta.estudiantes.set([self.lejano, self.medio, self.cerca])
        self.client.force_authenticate(conductor_user)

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

    def iniciar(self, **posicion):
        respuesta = self.client.post('/api/rutas/iniciar/', {'ruta_id': self.ruta.id, **posicion}, format='json')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)

    def orden_paradas(self):
        return [p['estudiante_id'] for p in self.client.get('/api/rutas/mi-ruta/').data['paradas']]

    def confirmar(self, estudiante):
        self.ruta.paradas_completadas.add(estudiante)

    def avisar_llegada(self, estudiante):
        return self.client.post(
            '/api/rutas/avisar-llegada/',
            {'ruta_id': self.ruta.id, 'estudiante_id': estudiante.id},
            format='json',
        )

    def test_el_mas_cercano_al_colegio_va_primero_y_el_mas_lejano_al_final(self):
        self.iniciar()
        self.assertEqual(self.orden_paradas(), [self.cerca.id, self.medio.id, self.lejano.id])

        datos = self.client.get('/api/rutas/mi-ruta/').data
        self.assertEqual(datos['puntos_recorrido'][0]['tipo'], 'colegio')
        self.assertEqual(datos['puntos_recorrido'][-1]['id'], self.lejano.id)

    def test_el_gps_no_cambia_el_punto_de_partida_de_la_vuelta(self):
        # Aunque el GPS (impreciso) diga que el furgón está junto a la casa más lejana,
        # la vuelta parte en el colegio.
        self.iniciar(latitud=-33.400500, longitud=-70.600500)
        self.assertEqual(self.orden_paradas()[0], self.cerca.id)

    def test_tras_cada_entrega_continua_desde_esa_casa(self):
        self.iniciar()
        self.confirmar(self.cerca)
        self.assertEqual(self.orden_paradas(), [self.cerca.id, self.medio.id, self.lejano.id])

        # Si el conductor entrega fuera de orden, el resto se recalcula desde esa casa.
        self.confirmar(self.lejano)
        orden = self.orden_paradas()
        self.assertEqual(orden[:2], [self.cerca.id, self.lejano.id])
        self.assertEqual(orden[2], self.medio.id)

    def test_avisar_llegada_notifica_una_vez_y_no_completa_la_parada(self):
        self.iniciar()
        self.ruta.estudiantes_abordados.add(self.cerca)

        primera = self.avisar_llegada(self.cerca)
        segunda = self.avisar_llegada(self.cerca)

        self.assertEqual(primera.status_code, 200, primera.data)
        self.assertFalse(primera.data['ya_avisado'])
        self.assertTrue(segunda.data['ya_avisado'])
        avisos = Notificacion.objects.filter(estudiante=self.cerca, tipo='estudiante_llego')
        self.assertEqual(avisos.count(), 1)
        self.assertEqual(avisos.get().apoderado, self.cerca.apoderado)
        self.assertFalse(self.ruta.paradas_completadas.filter(pk=self.cerca.pk).exists())
        self.assertFalse(self.ruta.estudiantes_entregados.filter(pk=self.cerca.pk).exists())

    def test_no_se_avisa_llegada_de_quien_no_esta_a_bordo(self):
        self.iniciar()

        respuesta = self.avisar_llegada(self.cerca)

        self.assertEqual(respuesta.status_code, 400, respuesta.data)
        self.assertFalse(Notificacion.objects.filter(estudiante=self.cerca, tipo='estudiante_llego').exists())
