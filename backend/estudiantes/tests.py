import json
from datetime import date
from io import BytesIO
from unittest.mock import Mock, patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase

from usuarios.biometric_config import BIOMETRIC_PIPELINE_VERSION
from usuarios.face_recognition_service import procesar_identificacion_facial
from usuarios.models import Colegio, Estudiante, Furgon, PerfilApoderado, PerfilConductor, Ruta, Usuario
from usuarios.terminos import VERSION_VIGENTE


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class RegistroBiometricoTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio Biometria')
        self.otro_colegio = Colegio.objects.create(nombre='Otro Colegio')
        self.admin = Usuario.objects.create_user(
            username='admin-bio', email='admin-bio@example.com', password='test1234',
            rol='admin_colegio', colegio=self.colegio,
        )
        self.admin_otro = Usuario.objects.create_user(
            username='admin-otro', email='admin-otro@example.com', password='test1234',
            rol='admin_colegio', colegio=self.otro_colegio,
        )
        apoderado_user = Usuario.objects.create_user(
            username='apoderado-bio', email='apoderado-bio@example.com', password='test1234',
            rol='apoderado', colegio=self.colegio, terminos_version_aceptada=VERSION_VIGENTE,
        )
        self.apoderado = PerfilApoderado.objects.create(
            usuario=apoderado_user, colegio=self.colegio, rut='11.111.111-1',
        )
        self.estudiante = self._crear_estudiante('22.222.222-2', 'Ana')
        self.url = reverse('estudiante-registrar-rostro', args=[self.estudiante.id])

    def _crear_estudiante(self, rut, nombre):
        return Estudiante.objects.create(
            apoderado=self.apoderado, colegio=self.colegio, nombre=nombre,
            apellido='Prueba', rut=rut, fecha_nacimiento=date(2015, 1, 1),
            curso='5A', direccion_principal='Calle 123',
            # Su apoderado autorizó la biometría de este hijo.
            autoriza_biometria=True,
        )

    @patch('usuarios.face_recognition_service.FaceRecognitionEngine.procesar_foto_estudiante')
    def test_admin_del_colegio_enrola_embedding_versionado(self, procesar):
        procesar.return_value = (True, [0.1] * 128)
        self.client.force_authenticate(self.admin)
        imagen = BytesIO()
        Image.new('RGB', (10, 10), color='white').save(imagen, format='JPEG')
        foto = SimpleUploadedFile('rostro.jpg', imagen.getvalue(), content_type='image/jpeg')

        response = self.client.post(self.url, {'foto': foto}, format='multipart')

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.estudiante.refresh_from_db()
        self.assertEqual(len(self.estudiante.embedding_facial), 128)
        self.assertEqual(self.estudiante.embedding_facial_version, BIOMETRIC_PIPELINE_VERSION)
        self.assertEqual(response.data['pipeline_biometrico'], BIOMETRIC_PIPELINE_VERSION)

    def test_rechaza_formato_no_admitido(self):
        self.client.force_authenticate(self.admin)
        archivo = SimpleUploadedFile('rostro.heic', b'contenido', content_type='image/heic')
        response = self.client.post(self.url, {'foto': archivo}, format='multipart')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('JPG', response.data['message'])

    def test_admin_de_otro_colegio_no_puede_enrolar(self):
        self.client.force_authenticate(self.admin_otro)
        foto = SimpleUploadedFile('rostro.jpg', b'imagen-prueba', content_type='image/jpeg')
        response = self.client.post(self.url, {'foto': foto}, format='multipart')
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class IdentificacionBiometricaRutaTests(APITestCase):
    def setUp(self):
        colegio = Colegio.objects.create(nombre='Colegio Ruta Facial')
        conductor_user = Usuario.objects.create_user(
            username='conductor-bio', email='conductor-bio@example.com', password='test1234',
            rol='conductor', colegio=colegio,
        )
        self.conductor = PerfilConductor.objects.create(
            usuario=conductor_user, colegio=colegio, rut='33.333.333-3',
        )
        apoderado_user = Usuario.objects.create_user(
            username='apoderado-ruta', email='apoderado-ruta@example.com', password='test1234',
            rol='apoderado', colegio=colegio, terminos_version_aceptada=VERSION_VIGENTE,
        )
        apoderado = PerfilApoderado.objects.create(
            usuario=apoderado_user, colegio=colegio, rut='44.444.444-4',
        )
        self.estudiantes = []
        for indice in range(2):
            self.estudiantes.append(Estudiante.objects.create(
                apoderado=apoderado, conductor=self.conductor, colegio=colegio,
                nombre=f'Estudiante {indice}', apellido='Similar',
                rut=f'55.555.55{indice}-{indice}', fecha_nacimiento=date(2015, 1, 1),
                curso='5A', direccion_principal='Calle 123',
                embedding_facial=[float(indice)] * 128,
                embedding_facial_version=BIOMETRIC_PIPELINE_VERSION,
                autoriza_biometria=True,
            ))
        self.ruta = Ruta.objects.create(
            nombre='Ruta iniciada', colegio=colegio,
            conductor_perfil=self.conductor, estado='en_ruta',
        )
        self.ruta.estudiantes.set(self.estudiantes)

    @patch('usuarios.face_recognition_service.FaceRecognitionEngine')
    def test_dos_resultados_cercanos_exigen_verificacion_alternativa(self, engine_class):
        engine = Mock()
        engine.extraer_embedding_de_bytes.return_value = [0.5] * 128
        engine.comparar_embeddings.side_effect = [0.80, 0.78]
        engine_class.return_value = engine

        resultado = procesar_identificacion_facial(self.conductor, b'imagen', modo='abordar')

        self.assertFalse(resultado['coincidencia'])
        self.assertEqual(resultado['motivo'], 'coincidencia_ambigua')
        self.assertTrue(resultado['requiere_verificacion_alternativa'])

    @patch('usuarios.face_recognition_service.FaceRecognitionEngine')
    def test_sin_autorizar_la_biometria_no_se_compara_su_rostro(self, engine_class):
        engine = Mock()
        engine.extraer_embedding_de_bytes.return_value = [0.5] * 128
        engine_class.return_value = engine
        # Su apoderado no autorizó la biometría de estos hijos.
        Estudiante.objects.filter(pk__in=[e.pk for e in self.estudiantes]).update(autoriza_biometria=False)

        resultado = procesar_identificacion_facial(self.conductor, b'imagen', modo='abordar')

        self.assertFalse(resultado['coincidencia'])
        self.assertEqual(resultado['motivo'], 'sin_biometria_registrada')
        engine.comparar_embeddings.assert_not_called()

    @patch('usuarios.face_recognition_service.FaceRecognitionEngine')
    def test_coincidencia_es_serializable_como_json(self, engine_class):
        engine = Mock()
        engine.extraer_embedding_de_bytes.return_value = [0.5] * 128
        engine.comparar_embeddings.side_effect = [0.80, 0.20]
        engine_class.return_value = engine

        resultado = procesar_identificacion_facial(self.conductor, b'imagen', modo='abordar')

        self.assertTrue(resultado['coincidencia'])
        self.assertEqual(resultado['colegio'], 'Colegio Ruta Facial')
        self.assertIsInstance(resultado['colegio_id'], int)
        json.dumps(resultado)

    @patch('usuarios.face_recognition_service.FaceRecognitionEngine')
    def test_solo_compara_estudiantes_de_la_ruta_activa_y_su_colegio(self, engine_class):
        colegio = self.conductor.colegio
        otro_colegio = Colegio.objects.create(nombre='Colegio fuera de ruta')
        apoderado = self.estudiantes[0].apoderado
        estudiante_otra_ruta = Estudiante.objects.create(
            apoderado=apoderado, conductor=self.conductor, colegio=colegio,
            nombre='Otra', apellido='Ruta', rut='66.666.666-6',
            fecha_nacimiento=date(2015, 1, 1), curso='5A', direccion_principal='Calle 456',
            embedding_facial=[6.0] * 128,
            embedding_facial_version=BIOMETRIC_PIPELINE_VERSION,
        )
        estudiante_otro_colegio = Estudiante.objects.create(
            apoderado=apoderado, conductor=self.conductor, colegio=otro_colegio,
            nombre='Otro', apellido='Colegio', rut='77.777.777-7',
            fecha_nacimiento=date(2015, 1, 1), curso='5A', direccion_principal='Calle 789',
            embedding_facial=[7.0] * 128,
            embedding_facial_version=BIOMETRIC_PIPELINE_VERSION,
        )
        otra_ruta = Ruta.objects.create(
            nombre='Otra ruta', colegio=colegio,
            conductor_perfil=self.conductor, estado='activa',
        )
        otra_ruta.estudiantes.add(estudiante_otra_ruta)
        # Incluso una asignacion inconsistente a la ruta activa no habilita a
        # un estudiante de otro colegio como candidato biometrico.
        self.ruta.estudiantes.add(estudiante_otro_colegio)

        engine = Mock()
        engine.extraer_embedding_de_bytes.return_value = [0.5] * 128
        engine.comparar_embeddings.side_effect = [0.90, 0.20]
        engine_class.return_value = engine

        resultado = procesar_identificacion_facial(self.conductor, b'imagen', modo='abordar')

        self.assertTrue(resultado['coincidencia'])
        self.assertEqual(resultado['estudiante_id'], self.estudiantes[0].id)
        comparados = [llamada.args[1] for llamada in engine.comparar_embeddings.call_args_list]
        self.assertEqual(comparados, [[0.0] * 128, [1.0] * 128])

    @patch('usuarios.face_recognition_service.FaceRecognitionEngine')
    def test_no_utiliza_ruta_de_otro_conductor(self, engine_class):
        self.ruta.estado = 'activa'
        self.ruta.save(update_fields=['estado'])
        usuario = Usuario.objects.create_user(
            username='otro-conductor', email='otro-conductor@example.com', password='test1234',
            rol='conductor', colegio=self.conductor.colegio,
        )
        otro_conductor = PerfilConductor.objects.create(
            usuario=usuario, colegio=self.conductor.colegio, rut='88.888.888-8',
        )
        ruta_ajena = Ruta.objects.create(
            nombre='Ruta ajena', colegio=self.conductor.colegio,
            conductor_perfil=otro_conductor, estado='en_ruta',
        )
        ruta_ajena.estudiantes.set(self.estudiantes)
        engine_class.return_value.extraer_embedding_de_bytes.return_value = [0.5] * 128

        resultado = procesar_identificacion_facial(self.conductor, b'imagen', modo='abordar')

        self.assertEqual(resultado['motivo'], 'sin_ruta_activa')
        engine_class.return_value.comparar_embeddings.assert_not_called()

    @patch('usuarios.face_recognition_service.FaceRecognitionEngine')
    def test_no_utiliza_ruta_que_no_esta_en_ruta(self, engine_class):
        self.ruta.estado = 'activa'
        self.ruta.save(update_fields=['estado'])
        engine_class.return_value.extraer_embedding_de_bytes.return_value = [0.5] * 128

        resultado = procesar_identificacion_facial(self.conductor, b'imagen', modo='abordar')

        self.assertEqual(resultado['motivo'], 'sin_ruta_activa')
        engine_class.return_value.comparar_embeddings.assert_not_called()

    @patch('usuarios.face_recognition_service.FaceRecognitionEngine')
    def test_rechaza_furgon_de_otro_colegio(self, engine_class):
        otro_colegio = Colegio.objects.create(nombre='Colegio del furgon ajeno')
        self.ruta.furgon = Furgon.objects.create(
            colegio=otro_colegio, patente='PB2324', marca_modelo='Prueba',
        )
        self.ruta.save(update_fields=['furgon'])
        engine_class.return_value.extraer_embedding_de_bytes.return_value = [0.5] * 128

        resultado = procesar_identificacion_facial(self.conductor, b'imagen', modo='abordar')

        self.assertEqual(resultado['motivo'], 'furgon_fuera_de_ruta')
        engine_class.return_value.comparar_embeddings.assert_not_called()

    @patch('usuarios.face_recognition_service.FaceRecognitionEngine')
    def test_resultados_inconclusos_solicitan_verificacion_alternativa(self, engine_class):
        engine = Mock()
        engine.extraer_embedding_de_bytes.return_value = [0.5] * 128
        engine.comparar_embeddings.side_effect = [0.20, 0.10]
        engine_class.return_value = engine

        resultado = procesar_identificacion_facial(self.conductor, b'imagen', modo='abordar')

        self.assertEqual(resultado['motivo'], 'bajo_umbral')
        self.assertTrue(resultado['requiere_verificacion_alternativa'])

        engine.extraer_embedding_de_bytes.return_value = None
        sin_rostro = procesar_identificacion_facial(self.conductor, b'imagen', modo='abordar')
        self.assertEqual(sin_rostro['motivo'], 'no_rostro_detectado')
        self.assertTrue(sin_rostro['requiere_verificacion_alternativa'])

    @patch('usuarios.face_recognition_service.FaceRecognitionEngine')
    def test_rechaza_ruta_de_otro_colegio(self, engine_class):
        self.ruta.colegio = Colegio.objects.create(nombre='Colegio de ruta ajena')
        self.ruta.save(update_fields=['colegio'])
        engine_class.return_value.extraer_embedding_de_bytes.return_value = [0.5] * 128

        resultado = procesar_identificacion_facial(self.conductor, b'imagen', modo='abordar')

        self.assertEqual(resultado['motivo'], 'ruta_fuera_de_colegio')
        engine_class.return_value.comparar_embeddings.assert_not_called()
