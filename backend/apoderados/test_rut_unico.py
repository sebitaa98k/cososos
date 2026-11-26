"""Un RUT es una sola persona con un solo rol en todo el sistema, aunque sean colegios distintos."""
from rest_framework import serializers

from conductor.serializers import RegistroConductorSerializer
from delegados.serializers import RegistroDelegadoSerializer
from estudiantes.serializers import EstudianteSerializer
from usuarios.models import EstudianteHabilitado, PerfilConductor, RutHabilitado
from usuarios.rut_unico import APODERADO, rut_ocupado

from .test_varios_colegios import RUT_APODERADO, RUT_HIJO_A, RUT_HIJO_B, Base, _usuario

RUT_CONDUCTOR = '44444444-4'


class RutUnicoTests(Base):
    def _conductor(self):
        usuario = _usuario('chofer@example.com', 'conductor', self.colegio_a)
        return PerfilConductor.objects.create(usuario=usuario, colegio=self.colegio_a, rut=RUT_CONDUCTOR)

    def test_no_se_habilita_como_estudiante_el_rut_de_un_apoderado_de_otro_colegio(self):
        # El caso reportado: el RUT ya es apoderado en el colegio A; el colegio B no puede usarlo de estudiante.
        respuesta = self._habilitar(self.admin_b, f'{RUT_HIJO_B}, {RUT_APODERADO}')

        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertEqual(respuesta.data['agregados'], 0)
        self.assertEqual(respuesta.data['en_otro_rol'], [RUT_APODERADO])
        self.assertFalse(EstudianteHabilitado.objects.filter(rut=RUT_APODERADO).exists())

    def test_no_se_habilita_un_apoderado_con_el_rut_de_un_conductor(self):
        self._conductor()

        respuesta = self._habilitar(self.admin_b, f'{RUT_CONDUCTOR}, {RUT_HIJO_B}')

        self.assertEqual(respuesta.data['en_otro_rol'], [RUT_HIJO_B])
        self.assertFalse(RutHabilitado.objects.filter(rut=RUT_CONDUCTOR).exists())

    def test_el_mismo_rut_no_puede_ser_apoderado_y_estudiante_a_la_vez(self):
        respuesta = self._habilitar(self.admin_b, f'{RUT_HIJO_B}, {RUT_HIJO_B}')

        self.assertEqual(len(respuesta.data['formato_invalido']), 1)
        self.assertEqual(respuesta.data['agregados'], 0)

    def test_el_apoderado_en_varios_colegios_sigue_permitido(self):
        respuesta = self._habilitar(self.admin_b, f'{RUT_APODERADO}, {RUT_HIJO_B}')

        self.assertEqual(respuesta.data['agregados'], 1)
        self.assertEqual(respuesta.data['en_otro_rol'], [])

    def test_no_se_registra_un_conductor_con_el_rut_de_un_apoderado(self):
        datos = {
            'nombre': 'Chofer', 'rut': RUT_APODERADO, 'email': 'nuevo.chofer@example.com', 'password': 'Clave123',
        }
        serializer = RegistroConductorSerializer(data=datos)

        self.assertFalse(serializer.is_valid())
        self.assertIn('apoderado', str(serializer.errors['rut'][0]))

    def test_no_se_registra_un_inspector_con_el_rut_de_un_estudiante(self):
        datos = {
            'nombre': 'Inspector', 'rut': RUT_HIJO_A, 'email': 'nuevo.inspector@example.com', 'password': 'Clave123',
        }
        serializer = RegistroDelegadoSerializer(data=datos)

        self.assertFalse(serializer.is_valid())
        self.assertIn('rut', serializer.errors)

    def test_no_se_crea_un_estudiante_con_el_rut_de_un_conductor(self):
        self._conductor()

        with self.assertRaisesMessage(serializers.ValidationError, 'conductor'):
            EstudianteSerializer().validate_rut(RUT_CONDUCTOR)

    def test_al_editar_su_propio_registro_no_choca_consigo_mismo(self):
        self.assertIsNone(rut_ocupado(RUT_APODERADO, permitir={APODERADO}))
        self.assertIsNone(rut_ocupado(RUT_HIJO_A, excluir=self.hijo_a))
