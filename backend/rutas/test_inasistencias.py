from datetime import date, datetime, timedelta, timezone as dt_timezone
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings
from rest_framework.test import APITestCase

from usuarios.inasistencias import hoy_chile
from usuarios.models import (
    Colegio,
    Estudiante,
    Furgon,
    InasistenciaEstudiante,
    Notificacion,
    PerfilApoderado,
    PerfilConductor,
    Ruta,
    Usuario,
)


def _furgon_en_la_casa(ruta, estudiante):
    """Con la regla de los 100 m, el conductor marca la subida o la ausencia estando en la casa del niño."""
    from django.utils import timezone
    Ruta.objects.filter(pk=ruta.pk).update(
        ultima_latitud=estudiante.latitud, ultima_longitud=estudiante.longitud,
        precision_gps_metros=5, ubicacion_actualizada_en=timezone.now(),
    )


class HoyChileTests(SimpleTestCase):
    def test_usa_la_fecha_de_chile_y_no_la_del_servidor_en_utc(self):
        # 02:00 UTC del 22 = 23:00 del 21 en Chile (UTC-3).
        with patch('usuarios.inasistencias.timezone.now', return_value=datetime(2026, 10, 22, 2, 0, tzinfo=dt_timezone.utc)):
            self.assertEqual(hoy_chile(), date(2026, 10, 21))


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class InasistenciaApoderadoTests(APITestCase):
    """Ida con Juan, Pepito y Felipe (en ese orden óptimo) y una vuelta con los mismos niños."""

    def setUp(self):
        self.colegio = Colegio.objects.create(
            nombre='Colegio Aviso', direccion='Colegio 100', comuna='Quilicura',
            latitud='-33.448000', longitud='-70.668000',
        )
        self.conductor_user = Usuario.objects.create_user(
            username='conductor-aviso', email='conductor-aviso@example.com', password='test1234',
            rol='conductor', colegio=self.colegio,
        )
        conductor = PerfilConductor.objects.create(usuario=self.conductor_user, colegio=self.colegio, rut='22.222.222-2')
        furgon = Furgon.objects.create(colegio=self.colegio, patente='AVI-01', marca_modelo='Van', capacidad=10)

        self.juan, self.apoderado_juan = self.crear_estudiante('Juan', '10.000.001-1', '-33.410000', '-70.610000')
        self.pepito, self.apoderado_pepito = self.crear_estudiante('Pepito', '10.000.002-2', '-33.420000', '-70.630000')
        self.felipe, _ = self.crear_estudiante('Felipe', '10.000.003-3', '-33.435000', '-70.650000')

        self.ida = Ruta.objects.create(
            nombre='Ida', sentido='hacia_colegio', colegio=self.colegio,
            conductor_perfil=conductor, furgon=furgon, estado='activa',
        )
        self.ida.estudiantes.set([self.juan, self.pepito, self.felipe])
        self.vuelta = Ruta.objects.create(
            nombre='Vuelta', sentido='desde_colegio', colegio=self.colegio,
            conductor_perfil=conductor, furgon=furgon, estado='inactiva',
        )
        self.vuelta.estudiantes.set([self.juan, self.pepito, self.felipe])

    def crear_estudiante(self, nombre, rut, latitud, longitud):
        usuario = Usuario.objects.create_user(
            username=f'apoderado-{nombre}', email=f'{nombre}@example.com', password='test1234',
            rol='apoderado', colegio=self.colegio,
        )
        apoderado = PerfilApoderado.objects.create(usuario=usuario, colegio=self.colegio, rut=rut)
        estudiante = Estudiante.objects.create(
            apoderado=apoderado, colegio=self.colegio, nombre=nombre, apellido='Test',
            rut=rut, fecha_nacimiento=date(2015, 1, 1), curso='5A',
            direccion_principal=f'Calle {nombre} 123', comuna='Quilicura',
            latitud=latitud, longitud=longitud, ubicacion_confirmada=True,
        )
        return estudiante, usuario

    # --- utilidades ---
    def avisar(self, estudiante, apoderado, fecha='hoy', tramo='ambos', motivo=''):
        self.client.force_authenticate(apoderado)
        return self.client.post(
            f'/api/estudiantes/{estudiante.id}/inasistencias/',
            {'fecha': fecha, 'tramo': tramo, 'motivo': motivo}, format='json',
        )

    def cancelar(self, estudiante, apoderado, fecha='hoy', tramo='ambos'):
        self.client.force_authenticate(apoderado)
        return self.client.delete(f'/api/estudiantes/{estudiante.id}/inasistencias/?fecha={fecha}&tramo={tramo}')

    def como_conductor(self):
        self.client.force_authenticate(self.conductor_user)

    def iniciar_ida(self):
        self.como_conductor()
        respuesta = self.client.post(
            '/api/rutas/iniciar/', {'ruta_id': self.ida.id, 'latitud': -33.400000, 'longitud': -70.600000}, format='json'
        )
        self.assertEqual(respuesta.status_code, 200, respuesta.data)

    def paradas(self):
        self.como_conductor()
        datos = self.client.get('/api/rutas/mi-ruta/').data
        return {p['estudiante_id']: p for p in datos['paradas']}, datos

    def test_aviso_inasistencia_notifica_solo_al_conductor_de_la_ruta_del_tramo(self):
        respuesta = self.avisar(self.juan, self.apoderado_juan, tramo='ida')

        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        avisos = Notificacion.objects.filter(titulo='Estudiante no utilizará el furgón')
        self.assertEqual(avisos.count(), 1)
        self.assertEqual(avisos.get().destinatario, self.conductor_user)
        self.assertIn('Juan Test', avisos.get().mensaje)
        self.assertIn('ida', avisos.get().mensaje)

    def abordar(self, estudiante):
        _furgon_en_la_casa(self.ida, estudiante)
        # El escaneo de abordaje exige un QR firmado generado por el apoderado.
        self.client.force_authenticate(estudiante.apoderado.usuario)
        generado = self.client.post(
            '/api/rutas/generar-qr-entrega/',
            {'estudiante_id': estudiante.id, 'proposito': 'abordaje'},
            format='json',
        )
        self.assertEqual(generado.status_code, 201, generado.data)
        self.como_conductor()
        respuesta = self.client.post(
            '/api/rutas/escanear-qr/', {'qr_payload': generado.data['qr_payload']}, format='json'
        )
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        return respuesta.data['abordaje']

    # --- casos ---
    def test_aviso_antes_de_iniciar_saca_al_nino_del_recorrido(self):
        respuesta = self.avisar(self.juan, self.apoderado_juan, motivo='Enfermo')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertIn('no usará el furgón hoy', respuesta.data['message'])

        self.iniciar_ida()
        paradas, datos = self.paradas()
        self.assertEqual(paradas[self.juan.id]['estado'], 'no_asiste')
        self.assertTrue(paradas[self.juan.id]['no_asiste'])
        self.assertNotIn(self.juan.id, [p['id'] for p in datos['puntos_recorrido'] if p['tipo'] == 'estudiante'])
        pendientes = [p['estudiante_id'] for p in datos['paradas'] if p['estado'] == 'pendiente']
        self.assertEqual(pendientes, [self.pepito.id, self.felipe.id])

    def test_aviso_en_pleno_recorrido_salta_al_siguiente_sin_marcar_fuera_de_domicilio(self):
        self.iniciar_ida()
        respuesta = self.avisar(self.juan, self.apoderado_juan, tramo='ida')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)

        abordaje = self.abordar(self.pepito)
        self.assertFalse(abordaje['fuera_de_domicilio'])
        self.assertEqual(abordaje['siguiente_parada']['estudiante_id'], self.felipe.id)

    def test_el_ultimo_pendiente_con_aviso_deja_la_ruta_dirigiendose_al_colegio(self):
        self.iniciar_ida()
        self.abordar(self.juan)
        self.abordar(self.pepito)
        self.avisar(self.felipe, Usuario.objects.get(username='apoderado-Felipe'), tramo='ida')

        paradas, _ = self.paradas()
        self.assertFalse([p for p in paradas.values() if p['estado'] == 'pendiente'])

    def test_no_se_puede_avisar_si_ya_subio(self):
        self.iniciar_ida()
        self.abordar(self.juan)
        respuesta = self.avisar(self.juan, self.apoderado_juan, tramo='ida')
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('ya está en el furgón', respuesta.data['message'])

    def test_no_se_puede_avisar_si_el_conductor_ya_lo_marco_ausente(self):
        self.iniciar_ida()
        _furgon_en_la_casa(self.ida, self.juan)
        self.client.post('/api/rutas/marcar-ausente/', {'ruta_id': self.ida.id, 'estudiante_id': self.juan.id}, format='json')
        respuesta = self.avisar(self.juan, self.apoderado_juan, tramo='ida')
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('no se presentó', respuesta.data['message'])

    def test_no_se_puede_avisar_la_ida_si_el_recorrido_de_hoy_ya_termino(self):
        self.iniciar_ida()
        self.ida.paradas_completadas.set(self.ida.estudiantes.all())
        self.client.post('/api/rutas/finalizar/', {'ruta_id': self.ida.id}, format='json')
        respuesta = self.avisar(self.juan, self.apoderado_juan, tramo='ida')
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('ya terminó', respuesta.data['message'])
        # La vuelta sigue disponible.
        self.assertEqual(self.avisar(self.juan, self.apoderado_juan, tramo='vuelta').status_code, 200)

    def test_cancelar_aviso_lo_devuelve_al_recorrido(self):
        self.avisar(self.juan, self.apoderado_juan)
        self.iniciar_ida()
        respuesta = self.cancelar(self.juan, self.apoderado_juan, tramo='ida')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertIn('sí usará el furgón', respuesta.data['message'])

        paradas, _ = self.paradas()
        self.assertEqual(paradas[self.juan.id]['estado'], 'pendiente')
        aviso = InasistenciaEstudiante.objects.get(estudiante=self.juan)
        self.assertFalse(aviso.ida)
        self.assertTrue(aviso.vuelta)

    def test_cancelar_sin_aviso_responde_error(self):
        respuesta = self.cancelar(self.juan, self.apoderado_juan)
        self.assertEqual(respuesta.status_code, 400)

    def test_si_sube_igual_se_acepta_se_anula_el_aviso_y_se_avisa_al_apoderado(self):
        self.iniciar_ida()
        self.avisar(self.juan, self.apoderado_juan, tramo='ida')
        abordaje = self.abordar(self.juan)

        self.assertTrue(abordaje['tenia_aviso_inasistencia'])
        self.assertFalse(InasistenciaEstudiante.objects.get(estudiante=self.juan).ida)
        aviso = Notificacion.objects.filter(estudiante=self.juan, tipo='estudiante_abordo').latest('id')
        self.assertIn('aunque habías avisado', aviso.mensaje)

    def test_aviso_de_vuelta_no_afecta_la_ida(self):
        self.avisar(self.juan, self.apoderado_juan, tramo='vuelta')
        self.iniciar_ida()
        paradas, _ = self.paradas()
        self.assertEqual(paradas[self.juan.id]['estado'], 'pendiente')

    def test_aviso_para_manana_no_afecta_hoy(self):
        self.avisar(self.juan, self.apoderado_juan, fecha='manana')
        self.iniciar_ida()
        paradas, _ = self.paradas()
        self.assertEqual(paradas[self.juan.id]['estado'], 'pendiente')
        self.assertEqual(InasistenciaEstudiante.objects.get(estudiante=self.juan).fecha, hoy_chile() + timedelta(days=1))

    def test_solo_hoy_o_manana(self):
        pasado_manana = (hoy_chile() + timedelta(days=2)).isoformat()
        respuesta = self.avisar(self.juan, self.apoderado_juan, fecha=pasado_manana)
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('hoy o mañana', respuesta.data['message'])

    def test_un_apoderado_no_puede_avisar_por_un_hijo_ajeno(self):
        respuesta = self.avisar(self.pepito, self.apoderado_juan)
        self.assertEqual(respuesta.status_code, 404)

    def test_el_conductor_no_puede_usar_el_endpoint(self):
        self.como_conductor()
        respuesta = self.client.post(f'/api/estudiantes/{self.juan.id}/inasistencias/', {'tramo': 'ida'}, format='json')
        self.assertEqual(respuesta.status_code, 403)

    def test_estado_para_la_app_del_apoderado(self):
        self.avisar(self.juan, self.apoderado_juan, tramo='ida', motivo='Médico')
        self.client.force_authenticate(self.apoderado_juan)
        datos = self.client.get(f'/api/estudiantes/{self.juan.id}/inasistencias/').data

        hoy, manana = datos['dias']
        self.assertEqual(hoy['etiqueta'], 'Hoy')
        self.assertTrue(hoy['ida']['no_asiste'])
        self.assertFalse(hoy['vuelta']['no_asiste'])
        self.assertTrue(hoy['ida']['tiene_ruta'])
        self.assertEqual(hoy['motivo'], 'Médico')
        self.assertFalse(manana['ida']['no_asiste'])

        estudiantes = self.client.get('/api/estudiantes/').data
        self.assertTrue(estudiantes[0]['asistencia_hoy']['no_asiste_ida'])

    def test_seguimiento_del_apoderado_indica_que_hoy_no_asiste(self):
        self.avisar(self.juan, self.apoderado_juan, tramo='ida')
        self.iniciar_ida()
        self.client.force_authenticate(self.apoderado_juan)
        datos = self.client.get('/api/seguimiento/').data
        self.assertTrue(datos['estudiante']['no_asiste_hoy'])
