"""Apoderados con hijos en varios colegios y estudiantes habilitados por par de RUT."""
from datetime import date
from io import BytesIO
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework.test import APITestCase

from usuarios.models import (
    Colegio, Estudiante, EstudianteHabilitado, Notificacion, PerfilApoderado, RutHabilitado, Usuario,
)
from usuarios.planes import asegurar_sede_principal
from usuarios.terminos import VERSION_VIGENTE

UBICACION = {
    'direccion': 'Calle 1', 'comuna': 'Santiago', 'region': 'Región Metropolitana de Santiago',
    'latitud': '-33.450000', 'longitud': '-70.660000', 'telefono': '+56222222222',
}
RUT_APODERADO = '11111111-1'
RUT_HIJO_A = '22222222-2'
RUT_HIJO_B = '33333333-3'


def _usuario(email, rol, colegio=None, **extra):
    return Usuario.objects.create_user(
        username=email, email=email, password='Password123!', rol=rol, colegio=colegio,
        first_name=email.split('@')[0], **extra,
    )


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class Base(APITestCase):
    def setUp(self):
        self.colegio_a = Colegio.objects.create(nombre='Colegio A', **UBICACION)
        self.colegio_b = Colegio.objects.create(nombre='Colegio B', **UBICACION)
        for colegio in (self.colegio_a, self.colegio_b):
            asegurar_sede_principal(colegio)
        self.plataforma = _usuario('plataforma@example.com', 'admin_plataforma')
        self.admin_a = _usuario('admin.a@example.com', 'admin_colegio', self.colegio_a)
        self.admin_b = _usuario('admin.b@example.com', 'admin_colegio', self.colegio_b)

        # Apoderado registrado primero por el colegio A (su colegio dueño), con un hijo ahí.
        self.usuario = _usuario(
            'papa@example.com', 'apoderado', self.colegio_a,
            terminos_version_aceptada=VERSION_VIGENTE,
        )
        self.usuario.last_name = 'Pérez'
        self.usuario.save()
        self.perfil = PerfilApoderado.objects.create(usuario=self.usuario, colegio=self.colegio_a, rut=RUT_APODERADO)
        RutHabilitado.objects.create(colegio=self.colegio_a, rut=RUT_APODERADO, apoderado=self.perfil)
        self.hijo_a = self._estudiante('Ana', RUT_HIJO_A, self.colegio_a)

    def _estudiante(self, nombre, rut, colegio):
        return Estudiante.objects.create(
            apoderado=self.perfil, colegio=colegio, sede=colegio.sede_principal(), nombre=nombre, apellido='Pérez',
            rut=rut, fecha_nacimiento=date(2015, 1, 1), curso='5', direccion_principal='Calle 1',
        )

    def _habilitar(self, admin, pares, colegio=None):
        self.client.force_authenticate(admin)
        headers = {'HTTP_X_COLEGIO_ID': str(colegio.id)} if colegio else {}
        return self.client.post('/api/apoderados/estudiantes-habilitados/', {'pares': pares}, format='json', **headers)

    def _apoderados_de(self, admin):
        self.client.force_authenticate(admin)
        return [item['id'] for item in self.client.get('/api/apoderados/').data]


class EstudiantesHabilitadosTests(Base):
    def test_el_admin_de_plataforma_debe_elegir_el_colegio(self):
        respuesta = self._habilitar(self.plataforma, f'{RUT_APODERADO}, {RUT_HIJO_B}')
        self.assertEqual(respuesta.status_code, 400, respuesta.data)
        respuesta = self._habilitar(self.plataforma, f'{RUT_APODERADO}, {RUT_HIJO_B}', colegio=self.colegio_b)
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertTrue(EstudianteHabilitado.objects.filter(colegio=self.colegio_b, rut=RUT_HIJO_B).exists())

    def test_habilitar_al_hijo_habilita_y_vincula_al_apoderado_con_aviso(self):
        respuesta = self._habilitar(self.admin_b, f'{RUT_APODERADO}; {RUT_HIJO_B}')
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertEqual(respuesta.data['agregados'], 1)
        self.assertEqual(respuesta.data['cuentas_vinculadas'], 1)
        self.assertTrue(RutHabilitado.objects.filter(colegio=self.colegio_b, apoderado=self.perfil, activo=True).exists())
        self.assertTrue(Notificacion.objects.filter(destinatario=self.usuario, mensaje__contains='Colegio B').exists())
        # Ahora aparece en el colegio B, pero el dueño sigue siendo A.
        self.assertIn(self.usuario.id, self._apoderados_de(self.admin_b))
        self.perfil.refresh_from_db()
        self.assertEqual(self.perfil.colegio, self.colegio_a)

    def test_un_estudiante_no_se_habilita_en_dos_colegios(self):
        self._habilitar(self.admin_b, f'{RUT_APODERADO}, {RUT_HIJO_B}')
        respuesta = self._habilitar(self.admin_a, f'{RUT_APODERADO}, {RUT_HIJO_B}')
        self.assertEqual(respuesta.data['en_otro_colegio'], [RUT_HIJO_B])
        self.assertEqual(EstudianteHabilitado.objects.filter(rut=RUT_HIJO_B).count(), 1)

    def test_rechaza_lineas_mal_escritas_y_estudiantes_ya_inscritos(self):
        respuesta = self._habilitar(self.admin_b, f'{RUT_APODERADO}\n12345678-0, {RUT_HIJO_B}\n{RUT_APODERADO}, {RUT_HIJO_A}')
        self.assertEqual(len(respuesta.data['formato_invalido']), 2)
        self.assertEqual(respuesta.data['ya_registrados'], [RUT_HIJO_A])
        self.assertEqual(respuesta.data['agregados'], 0)

    def test_cada_colegio_ve_solo_sus_habilitados(self):
        self._habilitar(self.admin_b, f'{RUT_APODERADO}, {RUT_HIJO_B}')
        self.client.force_authenticate(self.admin_a)
        self.assertEqual(self.client.get('/api/apoderados/estudiantes-habilitados/').data['estudiantes'], [])

    def test_quitar_una_habilitacion_la_deja_en_la_papelera(self):
        self._habilitar(self.admin_b, f'{RUT_APODERADO}, {RUT_HIJO_B}')
        entrada = EstudianteHabilitado.objects.get(rut=RUT_HIJO_B)
        self.assertEqual(self.client.delete(f'/api/apoderados/estudiantes-habilitados/{entrada.id}/').status_code, 200)
        self.assertEqual(self.client.post(f'/api/papelera/estudiante_habilitado/{entrada.id}/reactivar/').status_code, 200)


class AgregarHijoDesdeLaAppTests(Base):
    def foto(self):
        imagen = BytesIO()
        Image.new('RGB', (10, 10), color='white').save(imagen, format='JPEG')
        return SimpleUploadedFile('rostro.jpg', imagen.getvalue(), content_type='image/jpeg')

    def _agregar_hijo(self, rut, colegio_enviado):
        self.client.force_authenticate(self.usuario)
        with patch(
            'usuarios.face_recognition_service.FaceRecognitionEngine.procesar_foto_estudiante',
            return_value=(True, [0.1] * 128),
        ):
            return self.client.post('/api/estudiantes/', {
                'nombre': 'Beto', 'apellido': 'Pérez', 'rut': rut, 'fecha_nacimiento': '2016-01-01', 'curso': '3',
                'direccion_principal': 'Calle 1', 'comuna': 'Santiago', 'region': 'Región Metropolitana de Santiago',
                'latitud': '-33.450000', 'longitud': '-70.660000', 'colegio_id': colegio_enviado.id,
                'foto': self.foto(),
            }, format='multipart')

    def test_la_app_sabe_a_que_colegio_va_el_hijo(self):
        self._habilitar(self.admin_b, f'{RUT_APODERADO}, {RUT_HIJO_B}')
        self.client.force_authenticate(self.usuario)
        respuesta = self.client.get('/api/apoderado/habilitacion-estudiante/', {'rut': '33.333.333-3'})
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(respuesta.data['colegio_id'], self.colegio_b.id)

    def test_el_hijo_queda_en_el_colegio_que_lo_habilito_aunque_se_envie_otro(self):
        self._habilitar(self.admin_b, f'{RUT_APODERADO}, {RUT_HIJO_B}')
        respuesta = self._agregar_hijo(RUT_HIJO_B, colegio_enviado=self.colegio_a)
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        hijo = Estudiante.objects.get(rut=RUT_HIJO_B)
        self.assertEqual(hijo.colegio, self.colegio_b)
        self.assertEqual(EstudianteHabilitado.objects.get(rut=RUT_HIJO_B).estudiante, hijo)

    def test_no_se_agrega_un_hijo_sin_habilitar(self):
        respuesta = self._agregar_hijo(RUT_HIJO_B, colegio_enviado=self.colegio_a)
        self.assertEqual(respuesta.status_code, 403, respuesta.data)
        self.assertFalse(Estudiante.objects.filter(rut=RUT_HIJO_B).exists())

    def test_no_se_usa_la_habilitacion_de_otro_apoderado(self):
        self._habilitar(self.admin_b, f'44444444-4, {RUT_HIJO_B}')
        respuesta = self._agregar_hijo(RUT_HIJO_B, colegio_enviado=self.colegio_b)
        self.assertEqual(respuesta.status_code, 403, respuesta.data)


class EditarYDesactivarTests(Base):
    def setUp(self):
        super().setUp()
        RutHabilitado.objects.create(colegio=self.colegio_b, rut=RUT_APODERADO, apoderado=self.perfil)
        self.hijo_b = self._estudiante('Beto', RUT_HIJO_B, self.colegio_b)

    def test_solo_el_colegio_dueno_edita_sus_datos(self):
        self.client.force_authenticate(self.admin_b)
        respuesta = self.client.patch(f'/api/apoderados/{self.usuario.id}/', {'first_name': 'Otro'}, format='json')
        self.assertEqual(respuesta.status_code, 403, respuesta.data)
        self.assertIn('Colegio A', respuesta.data['message'])

        self.client.force_authenticate(self.admin_a)
        respuesta = self.client.patch(f'/api/apoderados/{self.usuario.id}/', {
            'first_name': 'Juan', 'telefono': '+56911112222',
        }, format='json')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.usuario.refresh_from_db()
        self.assertEqual(self.usuario.first_name, 'Juan')

    def test_ningun_colegio_cambia_la_contrasena(self):
        self.client.force_authenticate(self.admin_a)
        self.client.patch(f'/api/apoderados/{self.usuario.id}/', {'password': 'OtraClave123!'}, format='json')
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password('Password123!'))

    def test_cada_colegio_ve_solo_sus_hijos_y_todos_sus_colegios(self):
        self.client.force_authenticate(self.admin_b)
        datos = self.client.get(f'/api/apoderados/{self.usuario.id}/').data
        self.assertEqual([hijo['rut'] for hijo in datos['estudiantes']], [RUT_HIJO_B])
        self.assertEqual({c['nombre'] for c in datos['colegios_vinculados']}, {'Colegio A', 'Colegio B'})

    def test_desactivar_en_un_colegio_solo_lo_desvincula(self):
        self.client.force_authenticate(self.admin_b)
        respuesta = self.client.delete(f'/api/apoderados/{self.usuario.id}/')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.is_active)
        self.assertFalse(Estudiante.todos.get(pk=self.hijo_b.pk).activo)
        self.assertTrue(Estudiante.objects.filter(pk=self.hijo_a.pk).exists())
        self.assertNotIn(self.usuario.id, self._apoderados_de(self.admin_b))
        self.assertIn(self.usuario.id, self._apoderados_de(self.admin_a))

    def test_si_el_dueno_lo_desvincula_el_otro_colegio_pasa_a_ser_dueno(self):
        self.client.force_authenticate(self.admin_a)
        respuesta = self.client.delete(f'/api/apoderados/{self.usuario.id}/')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.perfil.refresh_from_db()
        self.assertEqual(self.perfil.colegio, self.colegio_b)
        self.client.force_authenticate(self.admin_b)
        respuesta = self.client.patch(f'/api/apoderados/{self.usuario.id}/', {'first_name': 'Juan'}, format='json')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)

    def test_reactivar_al_hijo_vuelve_a_vincular_al_apoderado(self):
        self.client.force_authenticate(self.admin_b)
        self.client.delete(f'/api/apoderados/{self.usuario.id}/')
        respuesta = self.client.post(f'/api/papelera/estudiante/{self.hijo_b.id}/reactivar/')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertIn(self.usuario.id, self._apoderados_de(self.admin_b))

    def test_no_se_libera_el_rut_de_una_cuenta_que_esta_en_otro_colegio(self):
        entrada = RutHabilitado.objects.get(colegio=self.colegio_b, rut=RUT_APODERADO)
        self.client.force_authenticate(self.admin_b)
        respuesta = self.client.post(f'/api/apoderados/ruts-habilitados/{entrada.id}/liberar/')
        self.assertEqual(respuesta.status_code, 409, respuesta.data)
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.is_active)


class RegistrarApoderadoExistenteTests(Base):
    def _crear(self, **extra):
        self.client.force_authenticate(self.admin_b)
        return self.client.post('/api/apoderados/', {
            'nombre': 'Juan', 'apellido': 'Pérez', 'rut': '11.111.111-1', 'email': 'otro@example.com',
            'telefono': '+56900000000', 'estudiantes': [], **extra,
        }, format='json')

    def test_avisa_que_ya_existe_y_lo_vincula_al_confirmar(self):
        respuesta = self._crear()
        self.assertEqual(respuesta.status_code, 409, respuesta.data)
        self.assertEqual(respuesta.data['apoderado_existente']['colegio_dueno'], 'Colegio A')
        self.assertNotIn(self.usuario.id, self._apoderados_de(self.admin_b))

        respuesta = self._crear(vincular=True)
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertEqual(Usuario.objects.filter(rol='apoderado').count(), 1)
        self.assertIn(self.usuario.id, self._apoderados_de(self.admin_b))
        # No se le cambió el correo ni la contraseña.
        self.usuario.refresh_from_db()
        self.assertEqual(self.usuario.email, 'papa@example.com')
        self.assertTrue(self.usuario.check_password('Password123!'))

    def test_no_se_vincula_dos_veces_al_mismo_colegio(self):
        self._crear(vincular=True)
        respuesta = self._crear(vincular=True)
        self.assertEqual(respuesta.status_code, 400, respuesta.data)


class AuditoriaTerminosVariosColegiosTests(Base):
    """La aceptación se muestra por hijo, con su colegio, y la ve cada colegio donde tiene hijos."""

    def setUp(self):
        super().setUp()
        RutHabilitado.objects.create(colegio=self.colegio_b, rut=RUT_APODERADO, apoderado=self.perfil)
        self.hijo_b = self._estudiante('Beto', RUT_HIJO_B, self.colegio_b)
        from django.test import RequestFactory
        from usuarios.terminos import registrar_aceptacion
        registrar_aceptacion(self.usuario, 'registro', RequestFactory().post('/'))

    def _aceptacion(self, admin, colegio=None):
        self.client.force_authenticate(admin)
        headers = {'HTTP_X_COLEGIO_ID': str(colegio.id)} if colegio else {}
        respuesta = self.client.get('/api/auditoria/terminos/', **headers)
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        return [item for item in respuesta.data['aceptaciones'] if item['email'] == self.usuario.email]

    def test_el_colegio_b_ve_la_aceptacion_solo_con_su_hijo(self):
        [item] = self._aceptacion(self.admin_b)
        self.assertEqual([hijo['nombre'] for hijo in item['hijos']], ['Beto Pérez'])
        self.assertEqual(item['hijos'][0]['colegio_nombre'], 'Colegio B')
        self.assertEqual(item['hijos_otros_colegios'], 1)

    def test_el_admin_de_plataforma_ve_todos_los_hijos_con_su_colegio(self):
        [item] = self._aceptacion(self.plataforma)
        colegios = {hijo['nombre']: hijo['colegio_nombre'] for hijo in item['hijos']}
        self.assertEqual(colegios, {'Ana Pérez': 'Colegio A', 'Beto Pérez': 'Colegio B'})
        self.assertEqual(item['hijos_otros_colegios'], 0)
