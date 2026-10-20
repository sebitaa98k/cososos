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
from usuarios.models import Colegio, Estudiante, PerfilApoderado, PerfilConductor, Ruta, Usuario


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
            rol='apoderado', colegio=self.colegio,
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
            rol='apoderado', colegio=colegio,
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
            ))
        ruta = Ruta.objects.create(
            nombre='Ruta iniciada', colegio=colegio,
            conductor_perfil=self.conductor, estado='en_ruta',
        )
        ruta.estudiantes.set(self.estudiantes)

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
