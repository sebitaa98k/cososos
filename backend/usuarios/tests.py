from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import Colegio, Sede, Usuario


class AdminMulticolegioModelTests(TestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio A')

    def test_admin_plataforma_no_admite_colegio(self):
        usuario = Usuario(email='plataforma@example.com', rol='admin_plataforma', colegio=self.colegio)
        with self.assertRaises(ValidationError):
            usuario.full_clean()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Usuario.objects.create_user(
                username='plataforma@example.com', email='plataforma@example.com',
                password='Password123!', rol='admin_plataforma', colegio=self.colegio,
            )

    def test_admin_colegio_requiere_colegio(self):
        usuario = Usuario(email='admin@example.com', rol='admin_colegio')
        with self.assertRaises(ValidationError):
            usuario.full_clean()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Usuario.objects.create_user(
                username='admin@example.com', email='admin@example.com',
                password='Password123!', rol='admin_colegio',
            )


class AdminMulticolegioApiTests(TestCase):
    def setUp(self):
        self.colegio_a = Colegio.objects.create(nombre='Colegio A')
        self.colegio_b = Colegio.objects.create(nombre='Colegio B')
        self.sede_a = Sede.objects.create(colegio=self.colegio_a, nombre='Sede A')
        self.sede_b = Sede.objects.create(colegio=self.colegio_b, nombre='Sede B')
        self.plataforma = Usuario.objects.create_user(
            username='plataforma@example.com', email='plataforma@example.com',
            password='Password123!', rol='admin_plataforma',
        )
        self.admin_a = Usuario.objects.create_user(
            username='admina@example.com', email='admina@example.com',
            password='Password123!', rol='admin_colegio', colegio=self.colegio_a,
        )
        self.apoderado = Usuario.objects.create_user(
            username='apoderado@example.com', email='apoderado@example.com',
            password='Password123!', rol='apoderado',
        )
        self.client = APIClient()

    def autenticar(self, usuario):
        token, _ = Token.objects.get_or_create(user=usuario)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def test_admin_colegio_solo_lista_su_colegio(self):
        self.autenticar(self.admin_a)
        respuesta = self.client.get('/api/colegios/')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual([item['id'] for item in respuesta.json()], [self.colegio_a.id])

    def test_admin_colegio_no_puede_crear_colegios(self):
        self.autenticar(self.admin_a)
        respuesta = self.client.post('/api/colegios/', {'nombre': 'Colegio C'}, format='json')
        self.assertEqual(respuesta.status_code, 403)

    def test_admin_colegio_no_puede_operar_sede_ajena(self):
        self.autenticar(self.admin_a)
        listar = self.client.get(f'/api/colegios/{self.colegio_b.id}/sedes/')
        modificar = self.client.patch(f'/api/sedes/{self.sede_b.id}/', {'nombre': 'Intrusión'}, format='json')
        self.assertEqual(listar.status_code, 403)
        self.assertEqual(modificar.status_code, 403)
        self.sede_b.refresh_from_db()
        self.assertEqual(self.sede_b.nombre, 'Sede B')

    def test_admin_plataforma_puede_crear_colegio_y_sede(self):
        self.autenticar(self.plataforma)
        ubicacion = {
            'direccion': 'Calle 1', 'comuna': 'Santiago', 'region': 'Región Metropolitana de Santiago',
            'latitud': '-33.450000', 'longitud': '-70.660000', 'telefono': '+56222222222',
        }
        colegio_res = self.client.post('/api/colegios/', {
            'nombre': 'Colegio C', 'rbd': '99999', 'email_contacto': 'c@example.com', 'plan': 'avanzado',
            **ubicacion,
        }, format='json')
        self.assertEqual(colegio_res.status_code, 201, colegio_res.data)
        colegio_id = colegio_res.json()['id']
        sede_res = self.client.post(
            f'/api/colegios/{colegio_id}/sedes/',
            {**ubicacion, 'nombre': 'Sede C', 'telefono': '+56233334444'},
            format='json',
        )
        self.assertEqual(sede_res.status_code, 201, sede_res.data)
        self.assertEqual(sede_res.json()['colegio'], colegio_id)

    def test_el_colegio_exige_todos_sus_datos_y_un_rbd_unico(self):
        self.autenticar(self.plataforma)
        incompleto = self.client.post('/api/colegios/', {'nombre': 'Colegio D'}, format='json')
        self.assertEqual(incompleto.status_code, 400)
        for campo in ('rbd', 'direccion', 'comuna', 'telefono', 'email_contacto', 'latitud'):
            self.assertIn(campo, incompleto.data)

    def test_admin_de_colegio_solo_cambia_telefono_y_correo(self):
        Colegio.objects.filter(pk=self.colegio_a.pk).update(
            rbd='11111', direccion='Calle 1', comuna='Santiago', region='Región Metropolitana de Santiago',
            latitud='-33.45', longitud='-70.66', telefono='+56211111111', email_contacto='a@example.com',
        )
        self.autenticar(self.admin_a)
        respuesta = self.client.patch(f'/api/colegios/{self.colegio_a.id}/', {
            'nombre': 'Nombre cambiado', 'telefono': '+56299999999', 'email_contacto': 'nuevo@example.com',
        }, format='json')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.colegio_a.refresh_from_db()
        self.assertEqual(self.colegio_a.telefono, '+56299999999')
        self.assertEqual(self.colegio_a.email_contacto, 'nuevo@example.com')
        self.assertNotEqual(self.colegio_a.nombre, 'Nombre cambiado')

    def test_usuario_no_admin_no_puede_mutar_colegios(self):
        self.autenticar(self.apoderado)
        crear = self.client.post('/api/colegios/', {'nombre': 'Prohibido'}, format='json')
        editar = self.client.patch(
            f'/api/colegios/{self.colegio_a.id}/', {'nombre': 'Prohibido'}, format='json'
        )
        self.assertEqual(crear.status_code, 403)
        self.assertEqual(editar.status_code, 403)


class DireccionCompletaTests(TestCase):
    def test_une_calle_comuna_y_region_omitiendo_vacios(self):
        from usuarios.models import unir_direccion
        self.assertEqual(
            unir_direccion('Victor Jara 0549', 'Quilicura', 'Región Metropolitana de Santiago'),
            'Victor Jara 0549, Quilicura, Región Metropolitana de Santiago',
        )
        self.assertEqual(unir_direccion('Victor Jara 0549', '', None), 'Victor Jara 0549')
