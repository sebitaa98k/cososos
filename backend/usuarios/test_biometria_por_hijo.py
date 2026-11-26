"""Consentimiento biométrico por hijo (Ley 21.719, términos 1.2).

- El apoderado autoriza o revoca el reconocimiento facial de CADA hijo, por separado.
- Revocar borra al tiro la foto y el vector de ese hijo, que pasa a QR.
- Cada cambio deja una constancia inmutable (ConsentimientoBiometrico) que sobrevive al borrado.
"""
import shutil
import tempfile
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image

from rutas.serializers import RutaSerializer
from usuarios.models import ConsentimientoBiometrico, Estudiante, RegistroInmutableError, Ruta
from usuarios.papelera import desactivar_estudiante
from usuarios.terminos import VERSION_VIGENTE

# Se importa el módulo (no la clase) para que sus pruebas no se ejecuten dos veces.
from apoderados import test_varios_colegios as base

VECTOR = [0.1] * 128
MOTOR = 'usuarios.face_recognition_service.FaceRecognitionEngine.procesar_foto_estudiante'


def _foto():
    imagen = BytesIO()
    Image.new('RGB', (10, 10), color='white').save(imagen, format='JPEG')
    return SimpleUploadedFile('rostro.jpg', imagen.getvalue(), content_type='image/jpeg')


class BiometriaPorHijoTests(base.Base):
    def setUp(self):
        self.carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.carpeta, ignore_errors=True)
        ajuste = override_settings(MEDIA_ROOT=self.carpeta)
        ajuste.enable()
        self.addCleanup(ajuste.disable)
        super().setUp()
        # Ana (colegio A) tiene la biometría autorizada, con foto y vector.
        self.hijo_a.foto = _foto()
        self.hijo_a.embedding_facial = VECTOR
        self.hijo_a.embedding_facial_version = 'v1'
        self.hijo_a.autoriza_biometria = True
        self.hijo_a.save()
        self.archivo_a = Path(self.carpeta) / self.hijo_a.foto.name

    def _cambiar(self, estudiante, autoriza, usuario=None):
        self.client.force_authenticate(usuario or self.usuario)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                f'/api/estudiantes/{estudiante.id}/biometria/', {'autoriza': autoriza}, format='json',
                HTTP_USER_AGENT='App de prueba',
            )

    def _sin_rostro(self, estudiante):
        estudiante = Estudiante.todos.get(pk=estudiante.pk)
        return not estudiante.foto and estudiante.embedding_facial is None

    # ---------------------------------------------------------------- revocar y autorizar por hijo

    def test_revocar_un_hijo_borra_solo_sus_datos_y_deja_constancia(self):
        hermano = self._estudiante('Beto', base.RUT_HIJO_B, self.colegio_a)
        Estudiante.objects.filter(pk=hermano.pk).update(embedding_facial=VECTOR, autoriza_biometria=True)

        respuesta = self._cambiar(self.hijo_a, False)

        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertTrue(respuesta.data['datos_eliminados'])
        self.assertFalse(respuesta.data['estudiante']['biometria_autorizada'])
        self.assertTrue(self._sin_rostro(self.hijo_a))
        self.assertFalse(self.archivo_a.exists())
        # El hermano no se toca: el consentimiento es por hijo.
        hermano.refresh_from_db()
        self.assertTrue(hermano.autoriza_biometria)
        self.assertFalse(self._sin_rostro(hermano))

        constancia = ConsentimientoBiometrico.objects.get()
        self.assertEqual(constancia.evento, 'revocado')
        self.assertEqual(constancia.origen, 'detalle_hijo')
        self.assertTrue(constancia.datos_eliminados)
        self.assertEqual(constancia.estudiante, self.hijo_a)
        self.assertEqual(constancia.apoderado, self.usuario)
        self.assertEqual(constancia.estudiante_rut, self.hijo_a.rut)
        self.assertEqual(constancia.version_terminos, VERSION_VIGENTE)
        self.assertEqual(constancia.dispositivo, 'App de prueba')

    def test_tras_revocar_no_se_puede_cargar_su_rostro(self):
        self._cambiar(self.hijo_a, False)
        with patch(MOTOR) as procesar:
            respuesta = self.client.post(
                f'/api/estudiantes/{self.hijo_a.id}/registrar-rostro/', {'foto': _foto()}, format='multipart',
            )
        self.assertEqual(respuesta.status_code, 409)
        procesar.assert_not_called()

    def test_autorizar_deja_constancia_y_permite_registrar_el_rostro(self):
        self._cambiar(self.hijo_a, False)

        respuesta = self._cambiar(self.hijo_a, True)

        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertTrue(respuesta.data['estudiante']['biometria_autorizada'])
        # Autorizar no inventa fotos: hay que registrar la suya.
        self.assertTrue(self._sin_rostro(self.hijo_a))
        self.assertEqual(
            list(ConsentimientoBiometrico.objects.order_by('id').values_list('evento', flat=True)),
            ['revocado', 'otorgado'],
        )
        with patch(MOTOR, return_value=(True, VECTOR)):
            carga = self.client.post(
                f'/api/estudiantes/{self.hijo_a.id}/registrar-rostro/', {'foto': _foto()}, format='multipart',
            )
        self.assertEqual(carga.status_code, 200, carga.data)

    def test_repetir_el_mismo_estado_no_duplica_la_constancia(self):
        self._cambiar(self.hijo_a, True)
        self.assertFalse(ConsentimientoBiometrico.objects.exists())

    def test_solo_su_apoderado_cambia_el_consentimiento(self):
        # El colegio no da ni retira este consentimiento.
        self.assertEqual(self._cambiar(self.hijo_a, False, usuario=self.admin_a).status_code, 403)
        otro = base._usuario('otro@example.com', 'apoderado', self.colegio_a)
        from usuarios.models import PerfilApoderado
        PerfilApoderado.objects.create(usuario=otro, colegio=self.colegio_a, rut='55555555-5')
        self.assertEqual(self._cambiar(self.hijo_a, False, usuario=otro).status_code, 404)
        self.assertFalse(self._sin_rostro(self.hijo_a))

    def test_la_respuesta_debe_ser_si_o_no(self):
        respuesta = self._cambiar(self.hijo_a, 'no')
        self.assertEqual(respuesta.status_code, 400)
        self.hijo_a.refresh_from_db()
        self.assertTrue(self.hijo_a.autoriza_biometria)

    # ---------------------------------------------------------------- inscribir un hijo desde la app

    def _agregar_hijo(self, autoriza, foto=True):
        self._habilitar(self.admin_b, f'{base.RUT_APODERADO}, {base.RUT_HIJO_B}')
        self.client.force_authenticate(self.usuario)
        datos = {
            'nombre': 'Beto', 'apellido': 'Pérez', 'rut': base.RUT_HIJO_B, 'fecha_nacimiento': '2016-01-01',
            'curso': '3', 'direccion_principal': 'Calle 1', 'comuna': 'Santiago',
            'region': 'Región Metropolitana de Santiago', 'latitud': '-33.450000', 'longitud': '-70.660000',
            # Multipart: el interruptor llega como texto.
            'autoriza_biometria': 'true' if autoriza else 'false',
        }
        if foto:
            datos['foto'] = _foto()
        with patch(MOTOR, return_value=(True, VECTOR)) as procesar:
            respuesta = self.client.post('/api/estudiantes/', datos, format='multipart')
        return respuesta, procesar

    def test_sin_el_interruptor_el_hijo_se_inscribe_en_qr_y_sin_foto(self):
        respuesta, procesar = self._agregar_hijo(autoriza=False, foto=True)

        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertFalse(respuesta.data['tiene_biometria'])
        procesar.assert_not_called()
        hijo = Estudiante.objects.get(rut=base.RUT_HIJO_B)
        self.assertFalse(hijo.autoriza_biometria)
        self.assertTrue(self._sin_rostro(hijo))
        self.assertFalse(ConsentimientoBiometrico.objects.exists())

    def test_con_el_interruptor_la_foto_es_obligatoria(self):
        respuesta, _ = self._agregar_hijo(autoriza=True, foto=False)
        self.assertEqual(respuesta.status_code, 400)
        self.assertTrue(respuesta.data['requiere_captura_facial'])
        self.assertFalse(Estudiante.objects.filter(rut=base.RUT_HIJO_B).exists())

    def test_con_el_interruptor_y_foto_queda_autorizado_con_constancia(self):
        respuesta, _ = self._agregar_hijo(autoriza=True, foto=True)

        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        hijo = Estudiante.objects.get(rut=base.RUT_HIJO_B)
        self.assertTrue(hijo.autoriza_biometria)
        constancia = ConsentimientoBiometrico.objects.get()
        self.assertEqual((constancia.evento, constancia.origen), ('otorgado', 'agregar_hijo'))
        self.assertEqual(constancia.colegio, self.colegio_b)

    def test_el_colegio_no_crea_un_estudiante_con_foto(self):
        # Un estudiante creado en la web parte sin consentimiento: su apoderado debe darlo en la app.
        self.client.force_authenticate(self.admin_a)
        respuesta = self.client.post('/api/estudiantes/', {
            'apoderado': self.perfil.id, 'nombre': 'Luz', 'foto': _foto(),
        }, format='multipart')
        self.assertEqual(respuesta.status_code, 409)

    # ---------------------------------------------------------------- dejar el servicio

    def test_desactivar_al_estudiante_borra_su_rostro_y_revoca(self):
        with self.captureOnCommitCallbacks(execute=True):
            mensaje = desactivar_estudiante(self.hijo_a)

        self.assertIn('foto', mensaje)
        self.assertTrue(self._sin_rostro(self.hijo_a))
        self.assertFalse(self.archivo_a.exists())
        self.assertFalse(Estudiante.todos.get(pk=self.hijo_a.pk).autoriza_biometria)
        constancia = ConsentimientoBiometrico.objects.get()
        self.assertEqual((constancia.evento, constancia.origen), ('revocado', 'desactivacion'))

    def test_cerrar_su_sede_por_el_plan_conserva_el_rostro(self):
        desactivar_estudiante(self.hijo_a, borrar_biometria=False)
        self.assertFalse(self._sin_rostro(self.hijo_a))
        self.assertTrue(self.archivo_a.exists())

    # ---------------------------------------------------------------- ruta del conductor

    def test_la_parada_indica_si_el_estudiante_va_solo_con_qr(self):
        ruta = Ruta.objects.create(nombre='Ruta A', colegio=self.colegio_a, sentido='hacia_colegio')
        ruta.estudiantes.add(self.hijo_a)

        def solo_qr():
            return RutaSerializer(Ruta.objects.get(pk=ruta.pk)).data['paradas'][0]['solo_qr']

        self.assertFalse(solo_qr())
        self._cambiar(self.hijo_a, False)
        self.assertTrue(solo_qr())

    # ---------------------------------------------------------------- constancia inmutable

    def test_la_constancia_no_se_edita_ni_se_borra(self):
        self._cambiar(self.hijo_a, False)
        constancia = ConsentimientoBiometrico.objects.get()

        constancia.evento = 'otorgado'
        with self.assertRaises(RegistroInmutableError):
            constancia.save()
        with self.assertRaises(RegistroInmutableError):
            constancia.delete()
        with self.assertRaises(RegistroInmutableError):
            ConsentimientoBiometrico.objects.update(evento='otorgado')
        with self.assertRaises(RegistroInmutableError):
            ConsentimientoBiometrico.objects.all().delete()
        self.assertEqual(ConsentimientoBiometrico.objects.get().evento, 'revocado')

    def test_la_constancia_sobrevive_si_se_borra_el_estudiante(self):
        self._cambiar(self.hijo_a, False)

        Estudiante.todos.filter(pk=self.hijo_a.pk).delete()

        constancia = ConsentimientoBiometrico.objects.get()
        self.assertIsNone(constancia.estudiante_id)
        self.assertEqual(constancia.estudiante_nombre, 'Ana Pérez')
        self.assertEqual(constancia.estudiante_rut, base.RUT_HIJO_A)

    # ---------------------------------------------------------------- auditoría de términos

    def test_la_auditoria_muestra_que_hijos_tienen_biometria_y_las_constancias(self):
        from django.test import RequestFactory
        from usuarios.terminos import registrar_aceptacion
        registrar_aceptacion(self.usuario, 'registro', RequestFactory().post('/'))
        hermano = self._estudiante('Beto', base.RUT_HIJO_B, self.colegio_a)
        self._cambiar(hermano, True)

        self.client.force_authenticate(self.admin_a)
        datos = self.client.get('/api/auditoria/terminos/').data

        [aceptacion] = [item for item in datos['aceptaciones'] if item['email'] == self.usuario.email]
        estado = {hijo['nombre']: hijo['autoriza_biometria'] for hijo in aceptacion['hijos']}
        self.assertEqual(estado, {'Ana Pérez': True, 'Beto Pérez': True})
        [constancia] = datos['consentimientos_biometria']
        self.assertEqual(constancia['estudiante_nombre'], 'Beto Pérez')
        self.assertEqual(constancia['evento'], 'otorgado')

    def test_cada_colegio_ve_solo_las_constancias_de_sus_estudiantes(self):
        self._cambiar(self.hijo_a, False)
        self.client.force_authenticate(self.admin_b)
        datos = self.client.get('/api/auditoria/terminos/').data
        self.assertEqual(datos['consentimientos_biometria'], [])
