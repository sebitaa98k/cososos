from datetime import date
from importlib import import_module
from types import SimpleNamespace

import shutil
import tempfile
from io import BytesIO
from pathlib import Path

from cryptography.fernet import Fernet
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase
from django.core.exceptions import ImproperlyConfigured
from django.db import connection
from django.test import TestCase, override_settings

from usuarios.almacenamiento import FotoIlegibleError
from usuarios.campos import cifrar, descifrar
from usuarios.models import Colegio, Estudiante, PerfilApoderado, Usuario
from usuarios.terminos import VERSION_VIGENTE

VECTOR = [0.125] * 128


class CifradoEmbeddingTests(TestCase):
    def setUp(self):
        colegio = Colegio.objects.create(nombre='Colegio Cifrado')
        usuario = Usuario.objects.create_user(
            username='a@example.com', email='a@example.com', password='Clave12345', rol='apoderado',
        )
        perfil = PerfilApoderado.objects.create(usuario=usuario, rut='11111111-1', colegio=colegio)
        self.estudiante = Estudiante.objects.create(
            apoderado=perfil, colegio=colegio, nombre='Luz', apellido='Paz', rut='22222222-2',
            fecha_nacimiento=date(2015, 1, 1), curso='5A', direccion_principal='Calle 1',
            embedding_facial=VECTOR,
        )

    def valor_en_base(self):
        with connection.cursor() as cursor:
            cursor.execute(
                'SELECT embedding_facial FROM usuarios_estudiante WHERE id = %s', [self.estudiante.id],
            )
            return cursor.fetchone()[0]

    def test_en_la_base_no_se_leen_los_numeros(self):
        guardado = self.valor_en_base()
        self.assertTrue(guardado.startswith('gAAAA'))
        self.assertNotIn('0.125', guardado)

    def test_al_leer_vuelve_la_misma_lista(self):
        self.assertEqual(Estudiante.objects.get(pk=self.estudiante.pk).embedding_facial, VECTOR)

    def test_vacio_sigue_vacio(self):
        Estudiante.objects.filter(pk=self.estudiante.pk).update(embedding_facial=None)
        self.assertIsNone(self.valor_en_base())
        self.assertIsNone(Estudiante.objects.get(pk=self.estudiante.pk).embedding_facial)

    def test_clave_incorrecta_se_trata_como_sin_vector(self):
        with override_settings(BIOMETRIA_CLAVE_CIFRADO=Fernet.generate_key().decode()):
            self.assertIsNone(Estudiante.objects.get(pk=self.estudiante.pk).embedding_facial)

    def test_texto_corrupto_se_trata_como_sin_vector(self):
        self.assertIsNone(descifrar('esto-no-es-un-token'))

    @override_settings(BIOMETRIA_CLAVE_CIFRADO='')
    def test_sin_clave_avisa_claramente(self):
        with self.assertRaisesMessage(ImproperlyConfigured, 'BIOMETRIA_CLAVE_CIFRADO'):
            cifrar(VECTOR)

    def test_perfiles_ya_no_tienen_vector(self):
        for modelo in ('perfilapoderado', 'perfildelegado'):
            with connection.cursor() as cursor:
                columnas = [
                    columna.name
                    for columna in connection.introspection.get_table_description(cursor, f'usuarios_{modelo}')
                ]
            self.assertNotIn('embedding_facial', columnas)
            self.assertNotIn('embedding_facial_version', columnas)


class MigracionCifradoTests(TestCase):
    def test_copia_los_vectores_existentes_al_campo_cifrado(self):
        guardados = []

        class Fila(SimpleNamespace):
            def save(self, update_fields):
                guardados.append((self.embedding_facial_cifrado, update_fields))

        filas = [Fila(embedding_facial=VECTOR, embedding_facial_cifrado=None)]
        manager = SimpleNamespace(filter=lambda **filtro: filas)
        apps = SimpleNamespace(get_model=lambda *args: SimpleNamespace(objects=manager))

        migracion = import_module('usuarios.migrations.0048_cifrar_embedding_estudiante')
        migracion.cifrar_existentes(apps, None)

        self.assertEqual(guardados, [(VECTOR, ['embedding_facial_cifrado'])])


class CifradoFotosTests(APITestCase):
    def setUp(self):
        self.carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.carpeta, ignore_errors=True)
        ajuste = override_settings(MEDIA_ROOT=self.carpeta)
        ajuste.enable()
        self.addCleanup(ajuste.disable)

        colegio = Colegio.objects.create(nombre='Colegio Fotos')
        self.usuario = Usuario.objects.create_user(
            username='f@example.com', email='f@example.com', password='Clave12345', rol='apoderado',
            terminos_version_aceptada=VERSION_VIGENTE,
        )
        perfil = PerfilApoderado.objects.create(usuario=self.usuario, rut='11111111-1', colegio=colegio)
        imagen = BytesIO()
        Image.new('RGB', (8, 8), color='red').save(imagen, format='JPEG')
        self.original = imagen.getvalue()
        self.estudiante = Estudiante.objects.create(
            apoderado=perfil, colegio=colegio, nombre='Luz', apellido='Foto', rut='22222222-2',
            fecha_nacimiento=date(2015, 1, 1), curso='5A', direccion_principal='Calle 1',
            foto=SimpleUploadedFile('rostro.jpg', self.original, content_type='image/jpeg'),
        )

    def en_disco(self):
        return (Path(self.carpeta) / self.estudiante.foto.name).read_bytes()

    def test_en_el_disco_no_es_una_imagen(self):
        datos = self.en_disco()
        self.assertTrue(datos.startswith(b'gAAAA'))
        self.assertNotEqual(datos, self.original)
        with self.assertRaises(Exception):
            Image.open(BytesIO(datos)).verify()

    def test_al_abrirla_vuelve_la_imagen_original(self):
        with Estudiante.objects.get(pk=self.estudiante.pk).foto.open('rb') as archivo:
            self.assertEqual(archivo.read(), self.original)

    def test_el_apoderado_ve_su_foto(self):
        token, _ = Token.objects.get_or_create(user=self.usuario)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        respuesta = self.client.get(f'/api/estudiantes/{self.estudiante.id}/foto/')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(b''.join(respuesta.streaming_content), self.original)

    def test_con_otra_clave_no_se_puede_leer(self):
        with override_settings(BIOMETRIA_CLAVE_CIFRADO=Fernet.generate_key().decode()):
            with self.assertRaises(FotoIlegibleError):
                Estudiante.objects.get(pk=self.estudiante.pk).foto.open('rb')

    def test_la_migracion_cifra_las_fotos_antiguas(self):
        ruta = Path(self.carpeta) / self.estudiante.foto.name
        ruta.write_bytes(self.original)  # como quedaron las fotos antes de este cambio

        from django.apps import apps as django_apps
        migracion = import_module('usuarios.migrations.0050_cifrar_fotos_estudiantes')
        migracion.cifrar_fotos_existentes(django_apps, None)

        self.assertTrue(ruta.read_bytes().startswith(b'gAAAA'))
        with Estudiante.objects.get(pk=self.estudiante.pk).foto.open('rb') as archivo:
            self.assertEqual(archivo.read(), self.original)

    def test_una_foto_aun_sin_cifrar_se_puede_leer(self):
        (Path(self.carpeta) / self.estudiante.foto.name).write_bytes(self.original)
        with Estudiante.objects.get(pk=self.estudiante.pk).foto.open('rb') as archivo:
            self.assertEqual(archivo.read(), self.original)
