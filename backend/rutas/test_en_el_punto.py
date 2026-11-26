from datetime import date, timedelta
from decimal import Decimal

from django.utils import timezone
from rest_framework.test import APITestCase

from usuarios.models import (
    Colegio, Estudiante, EventoRecorrido, PerfilApoderado, PerfilConductor, Ruta, Usuario,
)

from .abordaje import marcar_no_recibido, registrar_abordaje, registrar_ausencia, registrar_entrega
from .ubicacion import SIN_UBICACION

# Colegio en (-33.45, -70.66); la casa del niño en (-33.44, -70.65), a ~1,4 km.
COLEGIO = (Decimal('-33.450000'), Decimal('-70.660000'))
CASA = (Decimal('-33.440000'), Decimal('-70.650000'))
A_50_METROS_DE_LA_CASA = (Decimal('-33.440450'), Decimal('-70.650000'))


def _usuario(email, rol, colegio):
    return Usuario.objects.create_user(username=email, email=email, password='Clave12345', rol=rol, colegio=colegio)


class EnElPuntoTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio Punto', latitud=COLEGIO[0], longitud=COLEGIO[1])
        conductor = PerfilConductor.objects.create(
            usuario=_usuario('conductor-punto@test.cl', 'conductor', self.colegio), colegio=self.colegio,
            rut='11111111-1',
        )
        apoderado = PerfilApoderado.objects.create(
            usuario=_usuario('apo-punto@test.cl', 'apoderado', self.colegio), colegio=self.colegio,
            rut='22222222-2',
        )
        self.nino = Estudiante.objects.create(
            apoderado=apoderado, colegio=self.colegio, nombre='Luz', apellido='Punto', rut='33333333-3',
            fecha_nacimiento=date(2015, 1, 1), curso='5A', direccion_principal='Calle 1',
            latitud=CASA[0], longitud=CASA[1], ubicacion_confirmada=True,
        )
        self.conductor = conductor

    def ruta(self, sentido, **campos):
        ruta = Ruta.objects.create(
            nombre=sentido, colegio=self.colegio, conductor_perfil=self.conductor, sentido=sentido,
            estado='en_ruta', **campos,
        )
        ruta.estudiantes.add(self.nino)
        return ruta

    def furgon_en(self, ruta, punto, hace=timedelta(seconds=5), precision=10):
        Ruta.objects.filter(pk=ruta.pk).update(
            ultima_latitud=punto[0], ultima_longitud=punto[1], precision_gps_metros=precision,
            ubicacion_actualizada_en=timezone.now() - hace,
        )
        ruta.refresh_from_db()

    def detalle(self, tipo):
        return EventoRecorrido.objects.filter(tipo=tipo).latest('id').detalle

    # --- Ida: en la casa del niño ---

    def test_ida_sube_en_su_casa(self):
        ruta = self.ruta('hacia_colegio')
        self.furgon_en(ruta, A_50_METROS_DE_LA_CASA)
        registrar_abordaje(ruta, self.nino)
        self.assertTrue(ruta.estudiantes_abordados.filter(pk=self.nino.pk).exists())
        self.assertNotIn('Sin ubicación', self.detalle('abordaje'))

    def test_ida_no_sube_lejos_de_su_casa(self):
        ruta = self.ruta('hacia_colegio')
        self.furgon_en(ruta, COLEGIO)
        with self.assertRaisesMessage(ValueError, 'menos de 100 m de la casa de Luz Punto'):
            registrar_abordaje(ruta, self.nino)
        self.assertFalse(ruta.estudiantes_abordados.filter(pk=self.nino.pk).exists())

    def test_ida_no_subio_exige_pasar_por_la_casa(self):
        ruta = self.ruta('hacia_colegio')
        self.furgon_en(ruta, COLEGIO)
        with self.assertRaises(ValueError):
            registrar_ausencia(ruta, self.nino)
        self.furgon_en(ruta, CASA)
        registrar_ausencia(ruta, self.nino)
        self.assertTrue(ruta.estudiantes_ausentes.filter(pk=self.nino.pk).exists())

    def test_ida_entrega_al_inspector_en_el_colegio(self):
        ruta = self.ruta('hacia_colegio')
        self.furgon_en(ruta, CASA)
        registrar_abordaje(ruta, self.nino)
        with self.assertRaisesMessage(ValueError, 'Colegio Punto'):
            registrar_entrega(ruta, self.nino, None, 'facial')
        self.furgon_en(ruta, COLEGIO)
        registrar_entrega(ruta, self.nino, None, 'facial')
        self.assertTrue(ruta.estudiantes_entregados.filter(pk=self.nino.pk).exists())

    # --- Vuelta: sube en el colegio y se entrega en la casa ---

    def test_vuelta_sube_en_el_colegio(self):
        ruta = self.ruta('desde_colegio')
        self.furgon_en(ruta, CASA)
        with self.assertRaisesMessage(ValueError, 'Colegio Punto'):
            registrar_abordaje(ruta, self.nino)
        self.furgon_en(ruta, COLEGIO)
        registrar_abordaje(ruta, self.nino)

    def test_vuelta_entrega_y_no_recibido_en_la_casa(self):
        ruta = self.ruta('desde_colegio', reparto_iniciado_en=timezone.now())
        ruta.estudiantes_abordados.add(self.nino)
        ruta.estudiantes_llamados.add(self.nino)
        self.furgon_en(ruta, COLEGIO)
        with self.assertRaises(ValueError):
            registrar_entrega(ruta, self.nino, None, 'facial')
        with self.assertRaises(ValueError):
            marcar_no_recibido(ruta, self.nino)
        self.furgon_en(ruta, CASA)
        marcar_no_recibido(ruta, self.nino)
        self.assertTrue(ruta.estudiantes_no_recibidos.filter(pk=self.nino.pk).exists())

    # --- Sin ubicación verificable (opción A: se permite y se registra) ---

    def test_sin_gps_se_permite_y_queda_en_la_auditoria(self):
        ruta = self.ruta('hacia_colegio')
        registrar_abordaje(ruta, self.nino)
        self.assertIn(SIN_UBICACION, self.detalle('abordaje'))

    def test_gps_antiguo_o_impreciso_cuenta_como_sin_ubicacion(self):
        for campos in ({'hace': timedelta(minutes=5)}, {'precision': 500}):
            with self.subTest(**{k: str(v) for k, v in campos.items()}):
                ruta = self.ruta('hacia_colegio')
                self.furgon_en(ruta, COLEGIO, **campos)
                registrar_abordaje(ruta, self.nino)
                self.assertIn(SIN_UBICACION, self.detalle('abordaje'))

    def test_el_mensaje_indica_la_distancia(self):
        ruta = self.ruta('hacia_colegio')
        self.furgon_en(ruta, COLEGIO)
        with self.assertRaisesMessage(ValueError, 'Estás a unos'):
            registrar_abordaje(ruta, self.nino)

    def test_ida_aviso_de_llegada_solo_al_apoderado_de_ese_nino(self):
        from usuarios.models import Notificacion
        otro_apoderado = PerfilApoderado.objects.create(
            usuario=_usuario('apo-otro@test.cl', 'apoderado', self.colegio), colegio=self.colegio, rut='44444444-4',
        )
        otro = Estudiante.objects.create(
            apoderado=otro_apoderado, colegio=self.colegio, nombre='Sol', apellido='Otro', rut='55555555-5',
            fecha_nacimiento=date(2015, 1, 1), curso='5A', direccion_principal='Calle 2',
            latitud=CASA[0], longitud=CASA[1], ubicacion_confirmada=True,
        )
        ruta = self.ruta('hacia_colegio', iniciada_en=timezone.now())
        ruta.estudiantes.add(otro)
        self.client.force_authenticate(self.conductor.usuario)
        url = '/api/rutas/avisar-llegada/'

        self.furgon_en(ruta, COLEGIO)
        lejos = self.client.post(url, {'ruta_id': ruta.id, 'estudiante_id': self.nino.id}, format='json')
        self.assertEqual(lejos.status_code, 400)

        self.furgon_en(ruta, A_50_METROS_DE_LA_CASA)
        cerca = self.client.post(url, {'ruta_id': ruta.id, 'estudiante_id': self.nino.id}, format='json')
        self.assertEqual(cerca.status_code, 200, cerca.data)
        avisos = Notificacion.objects.filter(tipo='estudiante_llego')
        self.assertEqual(list(avisos.values_list('apoderado_id', flat=True)), [self.nino.apoderado_id])
        self.assertIn('llegó a buscar a Luz Punto', avisos.get().mensaje)
        # No completa la parada: falta que suba.
        self.assertFalse(ruta.paradas_completadas.filter(pk=self.nino.pk).exists())

        ruta.estudiantes_abordados.add(self.nino)
        ya_arriba = self.client.post(url, {'ruta_id': ruta.id, 'estudiante_id': self.nino.id}, format='json')
        self.assertEqual(ya_arriba.status_code, 400)

    def test_aviso_de_llegada_solo_en_la_casa(self):
        ruta = self.ruta('desde_colegio', reparto_iniciado_en=timezone.now(), iniciada_en=timezone.now())
        ruta.estudiantes_abordados.add(self.nino)
        self.client.force_authenticate(self.conductor.usuario)
        url = '/api/rutas/avisar-llegada/'

        self.furgon_en(ruta, COLEGIO)
        lejos = self.client.post(url, {'ruta_id': ruta.id, 'estudiante_id': self.nino.id}, format='json')
        self.assertEqual(lejos.status_code, 400)
        self.assertIn('casa de Luz Punto', lejos.data['message'])

        self.furgon_en(ruta, A_50_METROS_DE_LA_CASA)
        cerca = self.client.post(url, {'ruta_id': ruta.id, 'estudiante_id': self.nino.id}, format='json')
        self.assertEqual(cerca.status_code, 200, cerca.data)
