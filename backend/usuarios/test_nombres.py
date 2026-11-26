from datetime import date

from django.test import SimpleTestCase, TestCase

from usuarios.models import Colegio, Estudiante, PerfilApoderado, Usuario
from usuarios.nombres import normalizar_nombre


class NormalizarNombreTests(SimpleTestCase):
    def test_mayuscula_inicial_en_cada_palabra(self):
        self.assertEqual(normalizar_nombre('juan'), 'Juan')
        self.assertEqual(normalizar_nombre('JUAN CARLOS'), 'Juan Carlos')

    def test_particulas_en_minuscula_salvo_al_inicio(self):
        self.assertEqual(normalizar_nombre('maría DE LA luz'), 'María de la Luz')
        self.assertEqual(normalizar_nombre('del río'), 'Del Río')

    def test_compuestos_y_espacios_de_mas(self):
        self.assertEqual(normalizar_nombre('  maría-josé   o\'higgins '), "María-José O'Higgins")

    def test_vacio_queda_igual(self):
        self.assertEqual(normalizar_nombre(''), '')
        self.assertIsNone(normalizar_nombre(None))


class NombresAlGuardarTests(TestCase):
    def test_usuario_y_estudiante_se_guardan_normalizados(self):
        colegio = Colegio.objects.create(nombre='Colegio Nombres')
        usuario = Usuario.objects.create_user(
            username='n@example.com', email='n@example.com', password='Clave12345', rol='apoderado',
            first_name='juan', last_name='carlos pérez',
        )
        usuario.refresh_from_db()
        self.assertEqual((usuario.first_name, usuario.last_name), ('Juan', 'Carlos Pérez'))

        perfil = PerfilApoderado.objects.create(usuario=usuario, colegio=colegio, rut='11111111-1')
        estudiante = Estudiante.objects.create(
            apoderado=perfil, colegio=colegio, nombre='ana', apellido='SOTO', rut='22222222-2',
            fecha_nacimiento=date(2015, 1, 1), curso='5A', direccion_principal='Calle 1',
        )
        estudiante.refresh_from_db()
        self.assertEqual((estudiante.nombre, estudiante.apellido), ('Ana', 'Soto'))
