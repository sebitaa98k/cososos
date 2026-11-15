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


class PaginaDeErrorSinSecretosTests(TestCase):
    """Con DEBUG=True, una captura de la página de error no debe mostrar nada del .env."""

    def test_oculta_la_clave_de_cifrado_y_el_correo(self):
        from unittest.mock import patch

        from django.test import RequestFactory, override_settings
        from django.views.debug import ExceptionReporter

        from config import reporte_errores

        # Se arma por partes: la página de error también muestra el código fuente de la prueba.
        secreto = '-'.join(['clave', 'super', 'secreta', 'de', 'prueba', '123'])
        correo = '@'.join(['equipo', 'gmail.com'])
        valores = ({'BIOMETRIA_CLAVE_CIFRADO': secreto, 'EMAIL_HOST_USER': correo}, {secreto, correo})
        with override_settings(BIOMETRIA_CLAVE_CIFRADO=secreto, CORREO_USUARIO=correo), \
                patch.object(reporte_errores, '_valores_del_env', return_value=valores):
            request = RequestFactory().get('/', HTTP_X_PRUEBA=secreto)
            try:
                raise ValueError('error de prueba')
            except ValueError as exc:
                html = ExceptionReporter(request, type(exc), exc, exc.__traceback__).get_traceback_html()
        self.assertNotIn(secreto, html)
        self.assertNotIn(correo, html)
        self.assertIn('BIOMETRIA_CLAVE_CIFRADO', html)
