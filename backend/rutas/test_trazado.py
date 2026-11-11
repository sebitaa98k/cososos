from datetime import date
from decimal import Decimal

from django.test import TestCase

from usuarios.models import Colegio, Estudiante, PerfilApoderado, Ruta, Usuario
from usuarios.serializers import RutaSerializer


class PuntosTrazadoTests(TestCase):
    """La línea del mapa: solo lo que falta recorrer y el colegio donde corresponde."""

    def setUp(self):
        self.colegio = Colegio.objects.create(
            nombre='Colegio Trazado', latitud=Decimal('-33.400000'), longitud=Decimal('-70.600000'),
        )
        usuario = Usuario.objects.create_user(
            username='t@example.com', email='t@example.com', password='Clave12345', rol='apoderado',
        )
        perfil = PerfilApoderado.objects.create(usuario=usuario, rut='11111111-1', colegio=self.colegio)
        self.ninos = [
            Estudiante.objects.create(
                apoderado=perfil, colegio=self.colegio, nombre=f'Niño{i}', apellido='T', rut=f'2222222{i}-{i}',
                fecha_nacimiento=date(2015, 1, 1), curso='5A', direccion_principal=f'Calle {i}',
                latitud=Decimal('-33.41') - Decimal(i) / 100, longitud=Decimal('-70.61'),
                ubicacion_confirmada=True,
            )
            for i in range(3)
        ]

    def ruta(self, sentido):
        ruta = Ruta.objects.create(nombre=sentido, colegio=self.colegio, sentido=sentido, estado='en_ruta')
        ruta.estudiantes.set(self.ninos)
        return ruta

    def trazado(self, ruta):
        return [(punto['tipo'], punto['id']) for punto in RutaSerializer(ruta).data['puntos_trazado']]

    def test_ida_omite_a_quien_ya_subio_y_termina_en_el_colegio(self):
        ruta = self.ruta('hacia_colegio')
        ruta.paradas_completadas.add(self.ninos[0])

        trazado = self.trazado(ruta)

        self.assertNotIn(('estudiante', self.ninos[0].id), trazado)
        self.assertEqual(len(trazado), 3)
        self.assertEqual(trazado[-1], ('colegio', self.colegio.id))

    def test_vuelta_no_pasa_por_el_colegio_si_todos_son_recibidos(self):
        ruta = self.ruta('desde_colegio')
        ruta.estudiantes_abordados.set(self.ninos)

        trazado = self.trazado(ruta)

        self.assertEqual([tipo for tipo, _ in trazado], ['estudiante'] * 3)

    def test_vuelta_lleva_al_no_recibido_al_colegio_al_final(self):
        ruta = self.ruta('desde_colegio')
        ruta.estudiantes_abordados.set(self.ninos)
        ruta.estudiantes_entregados.add(self.ninos[0])
        ruta.paradas_completadas.add(self.ninos[0])
        ruta.estudiantes_no_recibidos.add(self.ninos[1])

        trazado = self.trazado(ruta)

        self.assertEqual(trazado, [('estudiante', self.ninos[2].id), ('colegio', self.colegio.id)])

    def test_ruta_sin_iniciar_no_tiene_trazado(self):
        ruta = self.ruta('hacia_colegio')
        ruta.estado = 'activa'
        ruta.save(update_fields=['estado'])
        self.assertEqual(self.trazado(ruta), [])
