from datetime import date
from importlib import import_module
from io import BytesIO
from unittest.mock import patch

from django.apps import apps as django_apps
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from usuarios.models import (
    AceptacionTerminos,
    Colegio,
    Estudiante,
    PerfilApoderado,
    RutHabilitado,
    Usuario,
)
from usuarios.rut import formatear_rut
from usuarios.terminos import VERSION_VIGENTE


class BaseRegistro(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(
            nombre='Colegio A', telefono='221234567', email_contacto='contacto@colegioa.cl',
        )
        self.otro_colegio = Colegio.objects.create(nombre='Colegio B')
        self.admin = Usuario.objects.create_user(
            username='admin-a', email='admin-a@example.com', password='Clave12345',
            rol='admin_colegio', colegio=self.colegio,
        )
        self.admin_otro = Usuario.objects.create_user(
            username='admin-b', email='admin-b@example.com', password='Clave12345',
            rol='admin_colegio', colegio=self.otro_colegio,
        )

    def datos(self, **cambios):
        datos = {
            'nombre': 'Ana', 'apellido': 'Pérez', 'rut': '12.345.678-5', 'telefono': '+56911111111',
            'email': 'ana@example.com', 'password': 'Clave12345', 'colegio_id': self.colegio.id,
            'acepta_terminos': True, 'version_terminos': VERSION_VIGENTE,
        }
        datos.update(cambios)
        return datos

    def habilitar(self, rut='12345678-5', colegio=None):
        return RutHabilitado.objects.create(colegio=colegio or self.colegio, rut=rut)

    def registrar(self, **cambios):
        return self.client.post('/api/auth/registro/', self.datos(**cambios), format='json')

    def autenticar(self, usuario):
        token, _ = Token.objects.get_or_create(user=usuario)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def crear_apoderado(self, email='apo@example.com', rut='11111111-1', **campos):
        usuario = Usuario.objects.create_user(
            username=email, email=email, password='Clave12345', rol='apoderado', colegio=self.colegio, **campos,
        )
        perfil = PerfilApoderado.objects.create(usuario=usuario, rut=rut, colegio=self.colegio)
        return usuario, perfil

    def crear_estudiante(self, perfil, rut='22222222-2', colegio=None):
        return Estudiante.objects.create(
            apoderado=perfil, colegio=colegio or self.colegio, nombre='Luz', apellido='Pérez',
            rut=rut, fecha_nacimiento=date(2015, 1, 1), curso='5A', direccion_principal='Calle 123',
        )


class FormatoRutTests(APITestCase):
    def test_deja_sin_puntos_y_con_guion(self):
        self.assertEqual(formatear_rut('12.345.678-5'), '12345678-5')
        self.assertEqual(formatear_rut('123456785'), '12345678-5')
        self.assertEqual(formatear_rut(' 1.234.567-4 '), '1234567-4')


class RegistroConRutHabilitadoTests(BaseRegistro):
    def test_rut_habilitado_crea_cuenta_vinculada_al_colegio(self):
        entrada = self.habilitar()
        respuesta = self.registrar()

        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        perfil = PerfilApoderado.objects.get(rut='12345678-5')
        self.assertEqual(perfil.colegio, self.colegio)
        self.assertEqual(perfil.usuario.colegio, self.colegio)
        entrada.refresh_from_db()
        self.assertEqual(entrada.apoderado, perfil)
        self.assertIsNotNone(entrada.usado_en)

    def test_rut_no_habilitado_se_rechaza_y_entrega_contacto(self):
        respuesta = self.registrar()

        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('rut', respuesta.data['errors'])
        self.assertEqual(respuesta.data['contacto_colegio']['telefono'], '221234567')
        self.assertFalse(Usuario.objects.filter(email='ana@example.com').exists())

    def test_rut_de_otro_colegio_no_sirve(self):
        self.habilitar(colegio=self.otro_colegio)
        self.assertEqual(self.registrar().status_code, 400)

    def test_colegio_es_obligatorio(self):
        self.habilitar()
        respuesta = self.registrar(colegio_id=None)
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('colegio_id', respuesta.data['errors'])

    def test_un_rut_solo_se_puede_usar_una_vez(self):
        self.habilitar()
        self.assertEqual(self.registrar().status_code, 201)
        respuesta = self.registrar(email='otra@example.com', rut='12345678-5')
        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(Usuario.objects.filter(rol='apoderado').count(), 1)

    def test_formatos_distintos_cuentan_como_el_mismo_rut(self):
        self.habilitar()
        self.assertEqual(self.registrar(rut='123456785').status_code, 201)
        self.assertEqual(PerfilApoderado.objects.get().rut, '12345678-5')

    def test_rechaza_digito_verificador_inventado(self):
        self.habilitar(rut='99999999-9')
        self.assertEqual(self.registrar(rut='99999999-1').status_code, 400)

    def test_colegios_de_registro_son_publicos_y_solo_activos(self):
        Colegio.objects.create(nombre='Colegio C', activo=False)
        respuesta = self.client.get('/api/auth/colegios-registro/')
        self.assertEqual(respuesta.status_code, 200)
        nombres = {item['nombre'] for item in respuesta.data}
        self.assertLessEqual({'Colegio A', 'Colegio B'}, nombres)
        self.assertNotIn('Colegio C', nombres)
        self.assertEqual(set(respuesta.data[0]), {'id', 'nombre', 'comuna'})

    def test_admin_crea_cuenta_sin_carga_previa_y_queda_usado(self):
        self.autenticar(self.admin)
        respuesta = self.client.post('/api/apoderados/', {
            'nombre': 'Ana', 'apellido': 'Pérez', 'rut': '12.345.678-5', 'email': 'ana@example.com', 'telefono': '+56911111111',
        }, format='json')

        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        entrada = RutHabilitado.objects.get(colegio=self.colegio, rut='12345678-5')
        self.assertIsNotNone(entrada.apoderado_id)
        self.assertEqual(entrada.creado_por, self.admin)
        self.assertEqual(AceptacionTerminos.objects.count(), 0)


class AdministracionRutsTests(BaseRegistro):
    url = '/api/apoderados/ruts-habilitados/'

    def test_carga_varios_y_reporta_repetidos_e_invalidos(self):
        self.habilitar(rut='11111111-1')
        self.autenticar(self.admin)
        respuesta = self.client.post(self.url, {
            'ruts': '12.345.678-5\n11111111-1, 22222222-2; abc 12345678-5',
        }, format='json')

        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertEqual(respuesta.data['agregados'], 2)
        self.assertEqual(respuesta.data['repetidos'], ['11111111-1'])
        self.assertEqual(respuesta.data['formato_invalido'], ['abc'])

    def test_otro_colegio_vincula_una_cuenta_existente_por_rut(self):
        usuario, perfil = self.crear_apoderado(
            rut='12345678-5', terminos_version_aceptada=VERSION_VIGENTE,
        )
        self.autenticar(self.admin_otro)

        respuesta = self.client.post(self.url, {'ruts': '12345678-5'}, format='json')

        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertEqual(respuesta.data['cuentas_vinculadas'], 1)
        entrada = RutHabilitado.objects.get(colegio=self.otro_colegio, rut='12345678-5')
        self.assertEqual(entrada.apoderado, perfil)
        self.assertIsNotNone(entrada.usado_en)
        self.assertEqual(Usuario.objects.filter(rol='apoderado').count(), 1)
        usuario.refresh_from_db()
        self.assertEqual(usuario.colegio, self.colegio)

    def test_apoderado_ve_colegio_principal_y_colegio_adicional(self):
        usuario, perfil = self.crear_apoderado(
            rut='12345678-5', terminos_version_aceptada=VERSION_VIGENTE,
        )
        RutHabilitado.objects.create(
            colegio=self.otro_colegio, rut=perfil.rut, apoderado=perfil,
        )
        self.autenticar(usuario)

        respuesta = self.client.get('/api/colegios/')

        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(
            {item['id'] for item in respuesta.data},
            {self.colegio.id, self.otro_colegio.id},
        )

    def test_apoderado_no_puede_usar_un_colegio_no_autorizado(self):
        usuario, _ = self.crear_apoderado(rut='12345678-5')
        tercer_colegio = Colegio.objects.create(nombre='Colegio C')
        self.autenticar(usuario)

        respuesta = self.client.post('/api/estudiantes/', {
            'nombre': 'Luz', 'apellido': 'Pérez', 'rut': '22222222-2',
            'colegio_id': tercer_colegio.id,
        }, format='json')

        self.assertEqual(respuesta.status_code, 403, respuesta.data)
        self.assertFalse(Estudiante.objects.filter(apoderado__usuario=usuario).exists())

    def test_admin_solo_ve_y_borra_los_de_su_colegio(self):
        ajeno = self.habilitar(rut='11111111-1', colegio=self.otro_colegio)
        propio = self.habilitar(rut='22222222-2')
        self.autenticar(self.admin)

        respuesta = self.client.get(self.url)
        self.assertEqual([item['id'] for item in respuesta.data['ruts']], [propio.id])
        self.assertEqual(self.client.delete(f'{self.url}{ajeno.id}/').status_code, 404)
        self.assertEqual(self.client.delete(f'{self.url}{propio.id}/').status_code, 200)

    def test_no_se_borra_un_rut_usado(self):
        _, perfil = self.crear_apoderado()
        entrada = RutHabilitado.objects.create(colegio=self.colegio, rut=perfil.rut, apoderado=perfil)
        self.autenticar(self.admin)
        self.assertEqual(self.client.delete(f'{self.url}{entrada.id}/').status_code, 409)

    def test_apoderado_no_puede_administrar(self):
        usuario, _ = self.crear_apoderado(terminos_version_aceptada=VERSION_VIGENTE)
        self.autenticar(usuario)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_liberar_desactiva_cuenta_y_permite_registrarse_de_nuevo(self):
        self.habilitar()
        self.assertEqual(self.registrar().status_code, 201)
        entrada = RutHabilitado.objects.get(rut='12345678-5')
        usuario = entrada.apoderado.usuario
        token_antiguo = Token.objects.get(user=usuario).key

        self.autenticar(self.admin)
        respuesta = self.client.post(f'{self.url}{entrada.id}/liberar/')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        usuario.refresh_from_db()
        entrada.refresh_from_db()
        self.assertFalse(usuario.is_active)
        self.assertIsNone(entrada.apoderado_id)
        self.assertIn('ana@example.com', entrada.cuenta_liberada)

        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token_antiguo}')
        self.assertEqual(self.client.get('/api/apoderados/perfil/').status_code, 401)

        self.client.credentials()
        self.assertEqual(self.registrar().status_code, 201)

    def test_no_libera_cuenta_con_estudiantes(self):
        usuario, perfil = self.crear_apoderado()
        self.crear_estudiante(perfil)
        entrada = RutHabilitado.objects.create(colegio=self.colegio, rut=perfil.rut, apoderado=perfil)
        self.autenticar(self.admin)

        self.assertEqual(self.client.post(f'{self.url}{entrada.id}/liberar/').status_code, 409)
        usuario.refresh_from_db()
        self.assertTrue(usuario.is_active)


class ColegioFijoTests(BaseRegistro):
    def setUp(self):
        super().setUp()
        self.usuario, self.perfil = self.crear_apoderado(terminos_version_aceptada=VERSION_VIGENTE)

    def test_solo_ve_su_colegio(self):
        self.autenticar(self.usuario)
        respuesta = self.client.get('/api/colegios/')
        self.assertEqual([item['id'] for item in respuesta.json()], [self.colegio.id])

    def test_no_puede_cambiar_el_colegio_de_su_hijo(self):
        estudiante = self.crear_estudiante(self.perfil)
        self.autenticar(self.usuario)
        respuesta = self.client.patch(
            f'/api/estudiantes/{estudiante.id}/', {'colegio': self.otro_colegio.id, 'curso': '6A'}, format='json',
        )
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        estudiante.refresh_from_db()
        self.assertEqual(estudiante.colegio, self.colegio)
        self.assertEqual(estudiante.curso, '6A')

    def test_cuenta_sin_colegio_no_agrega_hijos(self):
        self.perfil.colegio = None
        self.perfil.save(update_fields=['colegio'])
        self.autenticar(self.usuario)
        respuesta = self.client.post('/api/estudiantes/', {'nombre': 'Luz'}, format='json')
        # Sin un estudiante habilitado por su colegio, el apoderado no puede inscribir hijos.
        self.assertEqual(respuesta.status_code, 403)
        self.assertIn('rut', respuesta.data['errors'])


class MigracionApoderadosActualesTests(BaseRegistro):
    def test_normaliza_rut_vincula_colegio_y_marca_usado(self):
        _, con_hijos = self.crear_apoderado(rut='12.345.678-5')
        con_hijos.colegio = None
        con_hijos.save(update_fields=['colegio'])
        Usuario.objects.filter(pk=con_hijos.usuario_id).update(colegio=None)
        self.crear_estudiante(con_hijos, colegio=self.otro_colegio)

        migracion = import_module('usuarios.migrations.0047_apoderados_actuales_rut_habilitado')
        migracion.vincular_apoderados_actuales(django_apps, None)

        con_hijos.refresh_from_db()
        con_hijos.usuario.refresh_from_db()
        self.assertEqual(con_hijos.rut, '12345678-5')
        self.assertEqual(con_hijos.colegio, self.otro_colegio)
        self.assertEqual(con_hijos.usuario.colegio, self.otro_colegio)
        self.assertEqual(
            RutHabilitado.objects.get(colegio=self.otro_colegio, rut='12345678-5').apoderado, con_hijos,
        )


class TerminosTests(BaseRegistro):
    def aceptar(self, **cambios):
        datos = {'version': VERSION_VIGENTE, 'acepta_terminos': True}
        datos.update(cambios)
        return self.client.post('/api/auth/terminos/aceptar/', datos, format='json')

    def test_texto_es_publico(self):
        respuesta = self.client.get('/api/auth/terminos/')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.data['version'], VERSION_VIGENTE)
        self.assertIn('Datos biométricos', respuesta.data['contenido'])

    def test_registro_exige_los_terminos(self):
        self.habilitar()
        respuesta = self.registrar(acepta_terminos=False)
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('terminos', respuesta.data['errors'])
        self.assertFalse(Usuario.objects.filter(email='ana@example.com').exists())

    def test_el_registro_no_autoriza_biometria_aunque_se_envie(self):
        # Términos 1.2: la biometría se autoriza por cada hijo, nunca en el registro.
        self.habilitar()
        respuesta = self.registrar(acepta_biometria=True)
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertNotIn('autoriza_biometria', respuesta.data['usuario'])
        self.assertFalse(AceptacionTerminos.objects.get().acepta_biometria)

    def test_registro_rechaza_version_antigua(self):
        self.habilitar()
        self.assertEqual(self.registrar(version_terminos='0.1').status_code, 400)

    def test_registro_deja_constancia_y_entra_sin_pendientes(self):
        self.habilitar()
        respuesta = self.client.post(
            '/api/auth/registro/', self.datos(), format='json', HTTP_USER_AGENT='App de prueba',
        )
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertFalse(respuesta.data['usuario']['debe_aceptar_terminos'])

        constancia = AceptacionTerminos.objects.get()
        self.assertEqual(constancia.origen, 'registro')
        self.assertEqual(constancia.rut, '12345678-5')
        self.assertEqual(constancia.colegio, self.colegio)
        self.assertEqual(constancia.version, VERSION_VIGENTE)
        self.assertEqual(len(constancia.huella_texto), 64)
        self.assertFalse(constancia.acepta_biometria)
        self.assertEqual(constancia.dispositivo, 'App de prueba')

    def test_apoderado_pendiente_queda_bloqueado(self):
        usuario, _ = self.crear_apoderado()
        self.autenticar(usuario)
        respuesta = self.client.get('/api/apoderados/perfil/')
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(respuesta.data['code'], 'debe_aceptar_terminos')

    def test_cuenta_de_soporte_primero_cambia_contrasena(self):
        usuario, _ = self.crear_apoderado(debe_cambiar_password=True)
        self.autenticar(usuario)

        respuesta = self.aceptar()
        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(respuesta.data['code'], 'debe_cambiar_password')

        cambio = self.client.post('/api/auth/cambiar-password/', {
            'password_actual': 'Clave12345', 'nueva_password': 'NuevaClave123',
        }, format='json')
        self.assertEqual(cambio.status_code, 200, cambio.data)
        self.assertTrue(cambio.data['usuario']['debe_aceptar_terminos'])

        self.assertEqual(self.client.get('/api/apoderados/perfil/').data['code'], 'debe_aceptar_terminos')
        self.assertEqual(self.aceptar().status_code, 200)
        self.assertEqual(self.client.get('/api/apoderados/perfil/').status_code, 200)
        self.assertEqual(AceptacionTerminos.objects.get().origen, 'ingreso')

    def test_aceptar_exige_los_terminos_y_version_vigente(self):
        usuario, _ = self.crear_apoderado()
        self.autenticar(usuario)
        self.assertEqual(self.aceptar(acepta_terminos=False).status_code, 400)
        self.assertEqual(self.aceptar(acepta_terminos='true').status_code, 400)
        self.assertEqual(self.aceptar(version='0.1').status_code, 409)
        usuario.refresh_from_db()
        self.assertEqual(usuario.terminos_version_aceptada, '')

    def test_aceptar_los_terminos_no_toca_la_biometria_de_los_hijos(self):
        usuario, perfil = self.crear_apoderado()
        hijo = self.crear_estudiante(perfil)
        Estudiante.objects.filter(pk=hijo.pk).update(autoriza_biometria=True)
        self.autenticar(usuario)
        respuesta = self.aceptar(acepta_biometria=False)
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(self.client.get('/api/apoderados/perfil/').status_code, 200)
        self.assertFalse(AceptacionTerminos.objects.get().acepta_biometria)
        hijo.refresh_from_db()
        self.assertTrue(hijo.autoriza_biometria)

    def test_aceptar_dos_veces_no_duplica_la_constancia(self):
        usuario, _ = self.crear_apoderado()
        self.autenticar(usuario)
        self.aceptar()
        self.aceptar()
        self.assertEqual(AceptacionTerminos.objects.filter(usuario=usuario).count(), 1)

    def test_otra_version_vuelve_a_exigir_aceptacion(self):
        usuario, _ = self.crear_apoderado(terminos_version_aceptada='0.9')
        self.autenticar(usuario)
        self.assertEqual(self.client.get('/api/apoderados/perfil/').status_code, 403)

    def test_otros_roles_no_ven_terminos(self):
        self.autenticar(self.admin)
        self.assertNotEqual(self.client.get('/api/dashboard/stats/').status_code, 403)

    def test_auditoria_muestra_aceptados_y_pendientes_de_su_colegio(self):
        aceptado, _ = self.crear_apoderado(email='si@example.com', rut='11111111-1')
        self.crear_apoderado(email='no@example.com', rut='22222222-2')
        self.autenticar(aceptado)
        self.aceptar()

        ajeno = Usuario.objects.create_user(
            username='x@example.com', email='x@example.com', password='Clave12345',
            rol='apoderado', colegio=self.otro_colegio,
        )
        PerfilApoderado.objects.create(usuario=ajeno, rut='33333333-3', colegio=self.otro_colegio)

        self.autenticar(self.admin)
        respuesta = self.client.get('/api/auditoria/terminos/')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual([item['email'] for item in respuesta.data['aceptaciones']], ['si@example.com'])
        self.assertEqual([item['email'] for item in respuesta.data['pendientes']], ['no@example.com'])

    def test_auditoria_es_solo_para_administradores(self):
        usuario, _ = self.crear_apoderado(terminos_version_aceptada=VERSION_VIGENTE)
        self.autenticar(usuario)
        self.assertEqual(self.client.get('/api/auditoria/terminos/').status_code, 403)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class BiometriaSinAceptarTests(BaseRegistro):
    def foto(self):
        imagen = BytesIO()
        Image.new('RGB', (10, 10), color='white').save(imagen, format='JPEG')
        return SimpleUploadedFile('rostro.jpg', imagen.getvalue(), content_type='image/jpeg')

    def test_admin_no_carga_rostro_si_no_acepto(self):
        _, perfil = self.crear_apoderado()
        estudiante = self.crear_estudiante(perfil)
        self.autenticar(self.admin)
        with patch('usuarios.face_recognition_service.FaceRecognitionEngine.procesar_foto_estudiante') as procesar:
            respuesta = self.client.post(
                f'/api/estudiantes/{estudiante.id}/registrar-rostro/', {'foto': self.foto()}, format='multipart',
            )
        self.assertEqual(respuesta.status_code, 409)
        procesar.assert_not_called()
        estudiante.refresh_from_db()
        self.assertFalse(estudiante.foto)

    def test_admin_no_crea_estudiante_con_foto_si_no_acepto(self):
        _, perfil = self.crear_apoderado()
        self.autenticar(self.admin)
        respuesta = self.client.post('/api/estudiantes/', {
            'apoderado': perfil.id, 'nombre': 'Luz', 'foto': self.foto(),
        }, format='multipart')
        self.assertEqual(respuesta.status_code, 409)

    def test_admin_no_agrega_foto_al_editar_si_no_acepto(self):
        _, perfil = self.crear_apoderado()
        estudiante = self.crear_estudiante(perfil)
        self.autenticar(self.admin)
        respuesta = self.client.patch(
            f'/api/estudiantes/{estudiante.id}/', {'foto': self.foto()}, format='multipart',
        )
        self.assertEqual(respuesta.status_code, 409)

    def test_con_aceptacion_si_se_puede_cargar(self):
        _, perfil = self.crear_apoderado(terminos_version_aceptada=VERSION_VIGENTE)
        estudiante = self.crear_estudiante(perfil)
        Estudiante.objects.filter(pk=estudiante.pk).update(autoriza_biometria=True)
        self.autenticar(self.admin)
        with patch(
            'usuarios.face_recognition_service.FaceRecognitionEngine.procesar_foto_estudiante',
            return_value=(True, [0.1] * 128),
        ):
            respuesta = self.client.post(
                f'/api/estudiantes/{estudiante.id}/registrar-rostro/', {'foto': self.foto()}, format='multipart',
            )
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
