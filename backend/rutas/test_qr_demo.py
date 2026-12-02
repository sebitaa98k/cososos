"""El QR del delegado es siempre dinámico, también con MODO_DEMOSTRACION=True."""
from datetime import timedelta

from django.test import TestCase, override_settings
from django.utils import timezone

from usuarios.models import CodigoQREntrega, RegistroEntrega

# Se importa el módulo (no la clase) para que sus pruebas no se ejecuten dos veces.
from . import test_qr_security as base


@override_settings(MODO_DEMOSTRACION=True)
class QRDinamicoEnDemostracionTests(TestCase):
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

    def test_en_demo_el_delegado_recibe_un_codigo_nuevo_cada_vez(self):
        inspector, _ = self.crear_inspector()
        self.client.force_authenticate(inspector.usuario)
        segunda = self.client.post('/api/rutas/generar-qr-entrega/', {}, format='json')

        self.assertEqual(segunda.status_code, 201, segunda.data)
        self.assertFalse(segunda.data['estatico'])
        self.assertEqual(CodigoQREntrega.objects.filter(usuario=inspector.usuario).count(), 2)
        self.assertFalse(CodigoQREntrega.objects.filter(estatico=True).exists())

    def test_en_demo_el_qr_del_delegado_es_de_un_solo_uso(self):
        _, qr = self.crear_inspector()

        self.assertEqual(self.recibir_con(qr).status_code, 200)
        self.ruta.estudiantes_entregados.clear()
        segunda = self.recibir_con(qr)

        self.assertEqual(segunda.status_code, 400, segunda.data)
        self.assertEqual(RegistroEntrega.objects.filter(ruta=self.ruta).count(), 1)

    def test_un_qr_fijo_antiguo_ya_no_sirve(self):
        _, qr = self.crear_inspector()
        CodigoQREntrega.objects.update(estatico=True, expira_en=timezone.now() + timedelta(days=365))

        respuesta = self.recibir_con(qr)

        self.assertEqual(respuesta.status_code, 400, respuesta.data)
        self.assertFalse(RegistroEntrega.objects.exists())

    def test_en_demo_el_qr_del_apoderado_sigue_siendo_dinamico(self):
        self.generar_qr()

        self.assertFalse(CodigoQREntrega.objects.get(usuario=self.apoderado_user).estatico)
