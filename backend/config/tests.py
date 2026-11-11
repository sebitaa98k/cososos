from django.test import TestCase


class CorsTests(TestCase):
    def test_permite_el_encabezado_del_colegio_elegido(self):
        """Sin esto, el navegador bloquea el panel cuando el administrador de plataforma filtra por colegio."""
        respuesta = self.client.options(
            '/api/dashboard/stats/',
            HTTP_ORIGIN='http://localhost:4200',
            HTTP_ACCESS_CONTROL_REQUEST_METHOD='GET',
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS='authorization,x-colegio-id',
        )
        permitidos = respuesta.headers.get('Access-Control-Allow-Headers', '').lower()
        self.assertIn('x-colegio-id', permitidos)
        self.assertIn('authorization', permitidos)
