from datetime import date, timedelta

from django.utils import timezone
from rest_framework.test import APITestCase

from usuarios.models import (
    Colegio,
    Estudiante,
    Notificacion,
    PerfilApoderado,
    PerfilConductor,
    Ruta,
    Usuario,
)


class RutasDelConductorTestCase(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio Rotacion')
        self.conductor_user = Usuario.objects.create_user(
            username='conductor-rotacion', email='conductor-rotacion@example.com', password='test1234',
            rol='conductor', colegio=self.colegio,
        )
        self.conductor = PerfilConductor.objects.create(
            usuario=self.conductor_user, colegio=self.colegio, rut='22.222.222-2'
        )
        apoderado_user = Usuario.objects.create_user(
            username='apoderado-rotacion', email='apoderado-rotacion@example.com', password='test1234',
            rol='apoderado', colegio=self.colegio,
        )
        self.apoderado = PerfilApoderado.objects.create(
            usuario=apoderado_user, colegio=self.colegio, rut='11.111.111-1'
        )
        self.estudiante = Estudiante.objects.create(
            apoderado=self.apoderado, colegio=self.colegio, nombre='Ana', apellido='Rotacion',
            rut='20.000.001-1', fecha_nacimiento=date(2015, 1, 1), curso='5A',
            direccion_principal='Calle 123',
        )
        self.ida = self.crear_ruta('Ida', 'hacia_colegio')
        self.vuelta = self.crear_ruta('Vuelta', 'desde_colegio')
        self.client.force_authenticate(self.conductor_user)

    def crear_ruta(self, nombre, sentido):
        ruta = Ruta.objects.create(
            nombre=nombre, sentido=sentido, colegio=self.colegio,
            conductor_perfil=self.conductor, estado='activa',
        )
        ruta.estudiantes.add(self.estudiante)
        return ruta


class RotacionIdaVueltaTests(RutasDelConductorTestCase):
    """El conductor rota entre su ida y su vuelta, y al día siguiente parte con la ida."""

    def finalizada(self, ruta, hace_dias=0):
        ruta.estado = 'finalizada'
        ruta.finalizada_en = timezone.now() - timedelta(days=hace_dias)
        ruta.save(update_fields=['estado', 'finalizada_en', 'updated_at'])

    def mi_ruta(self):
        respuesta = self.client.get('/api/rutas/mi-ruta/')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        return respuesta.data

    def test_con_ambas_activas_parte_con_la_ida(self):
        self.assertEqual(self.mi_ruta()['id'], self.ida.id)

    def test_al_finalizar_la_ida_sigue_la_vuelta(self):
        self.finalizada(self.ida)
        self.assertEqual(self.mi_ruta()['id'], self.vuelta.id)

    def test_la_vuelta_de_ayer_se_reabre_limpia_tras_la_ida(self):
        self.finalizada(self.vuelta, hace_dias=1)
        self.vuelta.paradas_completadas.add(self.estudiante)
        self.vuelta.estudiantes_entregados.add(self.estudiante)
        self.finalizada(self.ida)

        datos = self.mi_ruta()

        self.assertEqual(datos['id'], self.vuelta.id)
        self.assertEqual(datos['estado'], 'activa')
        self.assertEqual(datos['paradas'][0]['estado'], 'pendiente')

    def test_al_dia_siguiente_vuelve_a_partir_la_ida(self):
        self.finalizada(self.ida, hace_dias=1)
        self.finalizada(self.vuelta, hace_dias=1)

        datos = self.mi_ruta()

        self.assertEqual(datos['id'], self.ida.id)
        self.assertEqual(datos['estado'], 'activa')

    def test_ruta_unica_finalizada_hoy_se_muestra_finalizada(self):
        self.vuelta.delete()
        self.finalizada(self.ida)
        self.assertEqual(self.mi_ruta()['estado'], 'finalizada')

    def test_ruta_en_curso_tiene_prioridad(self):
        self.vuelta.estado = 'en_ruta'
        self.vuelta.save(update_fields=['estado', 'updated_at'])
        self.assertEqual(self.mi_ruta()['id'], self.vuelta.id)

    def test_dos_idas_activas_siguen_pidiendo_corregir_la_asignacion(self):
        self.crear_ruta('Otra ida', 'hacia_colegio')
        self.assertEqual(self.client.get('/api/rutas/mi-ruta/').status_code, 409)


class NoSubioEnLaVueltaTests(RutasDelConductorTestCase):
    def setUp(self):
        super().setUp()
        self.vuelta.estado = 'en_ruta'
        self.vuelta.save(update_fields=['estado', 'updated_at'])

    def marcar(self):
        return self.client.post(
            '/api/rutas/marcar-ausente/',
            {'ruta_id': self.vuelta.id, 'estudiante_id': self.estudiante.id},
            format='json',
        )

    def test_marca_que_no_subio_y_avisa_al_apoderado(self):
        respuesta = self.marcar()

        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertTrue(self.vuelta.estudiantes_ausentes.filter(pk=self.estudiante.pk).exists())
        aviso = Notificacion.objects.get(estudiante=self.estudiante, tipo='estudiante_ausente')
        self.assertEqual(aviso.titulo, 'No subió al furgón')
        self.assertIn('colegio', aviso.mensaje)

    def test_no_se_puede_marcar_a_quien_ya_esta_a_bordo(self):
        self.vuelta.estudiantes_abordados.add(self.estudiante)
        self.assertEqual(self.marcar().status_code, 400)
        self.assertFalse(self.vuelta.estudiantes_ausentes.exists())

    def test_si_llega_atrasado_y_sube_vuelve_a_tener_entrega_pendiente(self):
        from rutas.abordaje import registrar_abordaje
        self.marcar()

        registrar_abordaje(self.vuelta, self.estudiante, metodo='qr')

        self.assertTrue(self.vuelta.estudiantes_abordados.filter(pk=self.estudiante.pk).exists())
        self.assertFalse(self.vuelta.estudiantes_ausentes.exists())
        self.assertFalse(self.vuelta.paradas_completadas.exists())

    def test_finalizar_no_exige_entregar_a_quien_no_subio(self):
        self.marcar()
        respuesta = self.client.post('/api/rutas/finalizar/', {'ruta_id': self.vuelta.id}, format='json')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
