"""QR fijo del delegado para la presentación (solo con MODO_DEMOSTRACION=True)."""
import time
from unittest.mock import patch

from django.test import TestCase, override_settings

from usuarios.models import CodigoQREntrega, RegistroEntrega

# Se importa el módulo (no la clase) para que sus pruebas no se ejecuten dos veces.
from . import test_qr_security as base


@override_settings(MODO_DEMOSTRACION=False)
class QRFijoDemostracionTests(TestCase):
    # Se reutilizan los datos y ayudas de las pruebas de seguridad del QR de entrega.
    setUp = base.QREntregaSecurityTests.setUp
    crear_inspector = base.QREntregaSecurityTests.crear_inspector
    generar_qr = base.QREntregaSecurityTests.generar_qr

    def recibir_con(self, qr):
        self.client.force_authenticate(self.conductor_user)
        return self.client.post(
            '/api/rutas/confirmar-entrega-multiple/',
            {'qr_payload': qr, 'estudiante_ids': [self.estudiante.id]}, format='json',
        )

    @override_settings(MODO_DEMOSTRACION=True)
    def test_en_demo_el_delegado_recibe_siempre_el_mismo_codigo(self):
        inspector, _ = self.crear_inspector()
        self.client.force_authenticate(inspector.usuario)
        segunda = self.client.post('/api/rutas/generar-qr-entrega/', {}, format='json')

        self.assertEqual(segunda.status_code, 201, segunda.data)
        self.assertTrue(segunda.data['estatico'])
        self.assertEqual(CodigoQREntrega.objects.filter(usuario=inspector.usuario).count(), 1)
        self.assertTrue(CodigoQREntrega.objects.get(usuario=inspector.usuario).estatico)

    @override_settings(MODO_DEMOSTRACION=True)
    def test_en_demo_el_qr_fijo_no_se_gasta(self):
        _, qr = self.crear_inspector()

        primera = self.recibir_con(qr)
        self.assertEqual(primera.status_code, 200, primera.data)
        # Otro recorrido de la misma ruta: el estudiante vuelve a ir a bordo.
        self.ruta.estudiantes_entregados.clear()
        segunda = self.recibir_con(qr)

        self.assertEqual(segunda.status_code, 200, segunda.data)
        self.assertEqual(RegistroEntrega.objects.filter(ruta=self.ruta).count(), 2)
        self.assertIsNone(CodigoQREntrega.objects.get().usado_en)

    @override_settings(MODO_DEMOSTRACION=True)
    def test_en_demo_el_qr_fijo_sirve_despues_de_los_5_minutos(self):
        _, qr = self.crear_inspector()
        diez_minutos_despues = time.time() + 600

        with patch('django.core.signing.time.time', return_value=diez_minutos_despues):
            respuesta = self.recibir_con(qr)

        self.assertEqual(respuesta.status_code, 200, respuesta.data)

    @override_settings(MODO_DEMOSTRACION=True)
    def test_en_demo_el_qr_fijo_sigue_las_reglas_de_la_ruta(self):
        # El QR fijo no salta las reglas: un estudiante ya entregado no se entrega otra vez.
        _, qr = self.crear_inspector()
        self.assertEqual(self.recibir_con(qr).status_code, 200)

        repetida = self.recibir_con(qr)

        self.assertEqual(repetida.status_code, 400, repetida.data)
        self.assertEqual(RegistroEntrega.objects.filter(ruta=self.ruta).count(), 1)

    def test_fuera_de_demo_el_qr_fijo_no_sirve(self):
        with override_settings(MODO_DEMOSTRACION=True):
            _, qr = self.crear_inspector()

        respuesta = self.recibir_con(qr)

        self.assertEqual(respuesta.status_code, 400, respuesta.data)
        self.assertIn('demostraciones', respuesta.data['message'])
        self.assertFalse(RegistroEntrega.objects.exists())

    def test_fuera_de_demo_el_qr_del_delegado_es_de_un_solo_uso(self):
        _, qr = self.crear_inspector()

        self.assertFalse(CodigoQREntrega.objects.get().estatico)

    @override_settings(MODO_DEMOSTRACION=True)
    def test_en_demo_el_qr_del_apoderado_sigue_siendo_dinamico(self):
        self.generar_qr()

        self.assertFalse(CodigoQREntrega.objects.get(usuario=self.apoderado_user).estatico)
