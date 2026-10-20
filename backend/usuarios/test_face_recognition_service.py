from unittest.mock import Mock

import numpy as np
from django.test import SimpleTestCase

from .biometric_config import BIOMETRIC_PIPELINE_VERSION, YUNET_SCORE_THRESHOLD
from .face_recognition_service import FaceRecognitionEngine


class FaceRecognitionEngineTests(SimpleTestCase):
    def setUp(self):
        self.engine = object.__new__(FaceRecognitionEngine)
        self.engine.detector = Mock()
        self.engine.recognizer = Mock()
        self.frame = np.zeros((320, 320, 3), dtype=np.uint8)

    def test_sin_rostro_devuelve_error_controlado(self):
        self.engine.detector.detect.return_value = (1, None)
        resultado = self.engine.analizar_frame(self.frame)
        self.assertFalse(resultado['ok'])
        self.assertEqual(resultado['code'], 'NO_FACE_DETECTED')
        self.assertEqual(resultado['face_count'], 0)

    def test_multiples_rostros_no_selecciona_el_primero(self):
        self.engine.detector.detect.return_value = (1, np.zeros((2, 15), dtype=np.float32))
        resultado = self.engine.analizar_frame(self.frame)
        self.assertFalse(resultado['ok'])
        self.assertEqual(resultado['code'], 'MULTIPLE_FACES_DETECTED')
        self.assertEqual(resultado['face_count'], 2)
        self.engine.recognizer.alignCrop.assert_not_called()

    def test_un_rostro_genera_embedding_de_128(self):
        rostro = np.zeros((1, 15), dtype=np.float32)
        self.engine.detector.detect.return_value = (1, rostro)
        self.engine.recognizer.alignCrop.return_value = self.frame
        self.engine.recognizer.feature.return_value = np.ones((1, 128), dtype=np.float32)
        resultado = self.engine.analizar_frame(self.frame)
        self.assertTrue(resultado['ok'])
        self.assertEqual(resultado['face_count'], 1)
        self.assertEqual(resultado['embedding_dimension'], 128)

    def test_configuracion_biometrica_queda_versionada(self):
        self.assertEqual(YUNET_SCORE_THRESHOLD, 0.75)
        self.assertEqual(BIOMETRIC_PIPELINE_VERSION, 'yunet_2026may+sface_2021dec:v1')
