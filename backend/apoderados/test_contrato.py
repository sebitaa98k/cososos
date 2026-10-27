from datetime import date

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from usuarios.models import Contrato, Colegio, Estudiante, PerfilApoderado, Usuario


class ContratoVigenteTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.url = reverse('apoderado-contrato-vigente')
        self.colegio_a = Colegio.objects.create(
            nombre='Colegio Contrato A', rbd='100-A', direccion='Calle Colegio 100',
            comuna='Santiago', region='Metropolitana',
        )
        self.colegio_b = Colegio.objects.create(nombre='Colegio Contrato B', rbd='200-B')
        self.usuario_a, self.apoderado_a = self._crear_apoderado(
            'contrato-a@example.com', '11.111.111-1', self.colegio_a,
        )
        self.usuario_b, self.apoderado_b = self._crear_apoderado(
            'contrato-b@example.com', '22.222.222-2', self.colegio_b,
        )
        self.estudiante_a = self._crear_estudiante(
            self.apoderado_a, self.colegio_a, '33.333.333-3', 'Ana',
        )
        self.estudiante_b = self._crear_estudiante(
            self.apoderado_b, self.colegio_b, '44.444.444-4', 'Bruno',
        )
        self.contrato_a = Contrato.objects.create(
            numero_contrato='CTR-2026-0001',
            apoderado=self.apoderado_a,
            colegio=self.colegio_a,
            fecha_firma=date(2026, 8, 23),
            estado='vigente',
        )
        self.contrato_a.estudiantes.add(self.estudiante_a)

    def _crear_apoderado(self, email, rut, colegio):
        usuario = Usuario.objects.create_user(
            username=email,
            email=email,
            password='Password123!',
            first_name='Nombre',
            last_name='Apoderado',
            rol='apoderado',
            colegio=colegio,
        )
        perfil = PerfilApoderado.objects.create(
            usuario=usuario, colegio=colegio, rut=rut, telefono='+56911111111',
        )
        return usuario, perfil

    def _crear_estudiante(self, apoderado, colegio, rut, nombre):
        return Estudiante.objects.create(
            apoderado=apoderado,
            colegio=colegio,
            nombre=nombre,
            apellido='Estudiante',
            rut=rut,
            fecha_nacimiento=date(2015, 1, 1),
            curso='5 basico',
            direccion_principal='Calle Estudiante 123',
        )

    def test_apoderado_obtiene_datos_persistidos_y_estudiantes_asociados(self):
        self.client.force_authenticate(self.usuario_a)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['id'], self.contrato_a.id)
        self.assertEqual(response.data['numero_contrato'], 'CTR-2026-0001')
        self.assertEqual(response.data['fecha_firma'], '2026-08-23')
        self.assertEqual(response.data['estado'], 'vigente')
        self.assertEqual(response.data['apoderado']['id'], self.usuario_a.id)
        self.assertEqual(response.data['apoderado']['rut'], self.apoderado_a.rut)
        self.assertEqual(response.data['colegio']['id'], self.colegio_a.id)
        self.assertEqual(
            [estudiante['id'] for estudiante in response.data['estudiantes']],
            [self.estudiante_a.id],
        )

    def test_otro_apoderado_no_puede_consultar_el_contrato_ajeno(self):
        self.client.force_authenticate(self.usuario_b)

        response = self.client.get(self.url, {'apoderado_id': self.apoderado_a.id})

        self.assertEqual(response.status_code, 404)
        self.assertNotIn(self.contrato_a.numero_contrato, str(response.data))

    def test_estudiantes_del_contrato_se_aislan_por_apoderado_y_colegio(self):
        estudiante_otro_colegio = self._crear_estudiante(
            self.apoderado_a, self.colegio_b, '55.555.555-5', 'Carla',
        )
        self.contrato_a.estudiantes.add(estudiante_otro_colegio, self.estudiante_b)
        self.client.force_authenticate(self.usuario_a)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [estudiante['id'] for estudiante in response.data['estudiantes']],
            [self.estudiante_a.id],
        )

    def test_apoderado_sin_contrato_recibe_respuesta_controlada(self):
        self.client.force_authenticate(self.usuario_b)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.data['message'],
            'No existe un contrato vigente para el apoderado autenticado.',
        )

    def test_usuario_de_otro_rol_no_puede_usar_endpoint(self):
        conductor = Usuario.objects.create_user(
            username='contrato-conductor@example.com',
            email='contrato-conductor@example.com',
            password='Password123!',
            rol='conductor',
            colegio=self.colegio_a,
        )
        self.client.force_authenticate(conductor)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)


class ActivarContratoTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.colegio_a = Colegio.objects.create(nombre='Colegio Activacion A')
        self.colegio_b = Colegio.objects.create(nombre='Colegio Activacion B')
        self.admin_a = Usuario.objects.create_user(
            username='contrato-admin-a@example.com',
            email='contrato-admin-a@example.com',
            password='Password123!',
            rol='admin_colegio',
            colegio=self.colegio_a,
        )
        self.admin_b = Usuario.objects.create_user(
            username='contrato-admin-b@example.com',
            email='contrato-admin-b@example.com',
            password='Password123!',
            rol='admin_colegio',
            colegio=self.colegio_b,
        )
        self.usuario, self.apoderado = self._crear_apoderado(
            'activar-contrato@example.com', '61.111.111-1', self.colegio_a,
        )
        self.estudiante_a_1 = self._crear_estudiante(
            self.apoderado, self.colegio_a, '62.222.222-2', 'Ana',
        )
        self.estudiante_a_2 = self._crear_estudiante(
            self.apoderado, self.colegio_a, '63.333.333-3', 'Beto',
        )
        self.estudiante_b = self._crear_estudiante(
            self.apoderado, self.colegio_b, '64.444.444-4', 'Carla',
        )
        self.url = reverse('apoderado-activar-contrato', args=[self.usuario.id])

    def _crear_apoderado(self, email, rut, colegio):
        usuario = Usuario.objects.create_user(
            username=email, email=email, password='Password123!',
            rol='apoderado', colegio=colegio,
        )
        perfil = PerfilApoderado.objects.create(
            usuario=usuario, colegio=colegio, rut=rut,
        )
        return usuario, perfil

    def _crear_estudiante(self, apoderado, colegio, rut, nombre):
        return Estudiante.objects.create(
            apoderado=apoderado, colegio=colegio,
            nombre=nombre, apellido='Beneficiario', rut=rut,
            fecha_nacimiento=date(2015, 1, 1), curso='5A',
            direccion_principal='Calle Contrato 123',
        )

    def test_solo_administradores_pueden_activar_contrato(self):
        self.client.force_authenticate(self.usuario)
        response = self.client.post(self.url, {}, format='json')
        self.assertEqual(response.status_code, 403)

        self.client.force_authenticate(user=None)
        response = self.client.post(self.url, {}, format='json')
        self.assertIn(response.status_code, (401, 403))
        self.assertEqual(Contrato.objects.count(), 0)

    def test_activa_contrato_vigente_con_fecha_actual_y_beneficiarios_del_colegio(self):
        self.client.force_authenticate(self.admin_a)

        response = self.client.post(self.url, {}, format='json')

        self.assertEqual(response.status_code, 201, response.data)
        contrato = Contrato.objects.get()
        self.assertEqual(contrato.apoderado, self.apoderado)
        self.assertEqual(contrato.colegio, self.colegio_a)
        self.assertEqual(contrato.estado, 'vigente')
        self.assertEqual(contrato.fecha_firma, timezone.localdate())
        self.assertEqual(
            list(contrato.estudiantes.values_list('id', flat=True).order_by('id')),
            [self.estudiante_a_1.id, self.estudiante_a_2.id],
        )
        self.assertNotIn(
            self.estudiante_b.id,
            [item['id'] for item in response.data['estudiantes']],
        )

    def test_respeta_aislamiento_multicolegio(self):
        usuario_b, apoderado_b = self._crear_apoderado(
            'solo-colegio-b@example.com', '65.555.555-5', self.colegio_b,
        )
        self._crear_estudiante(
            apoderado_b, self.colegio_b, '66.666.666-6', 'Diego',
        )
        self.client.force_authenticate(self.admin_a)

        response = self.client.post(
            reverse('apoderado-activar-contrato', args=[usuario_b.id]),
            {}, format='json',
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(Contrato.objects.filter(apoderado=apoderado_b).exists())

    def test_exige_estudiantes_del_apoderado_en_el_colegio(self):
        usuario_sin_estudiantes, _ = self._crear_apoderado(
            'sin-estudiantes@example.com', '67.777.777-7', self.colegio_a,
        )
        self.client.force_authenticate(self.admin_a)

        response = self.client.post(
            reverse('apoderado-activar-contrato', args=[usuario_sin_estudiantes.id]),
            {}, format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(Contrato.objects.count(), 0)

    def test_genera_numeros_anuales_unicos_y_secuenciales(self):
        segundo_usuario, segundo_apoderado = self._crear_apoderado(
            'segundo-contrato@example.com', '68.888.888-8', self.colegio_a,
        )
        self._crear_estudiante(
            segundo_apoderado, self.colegio_a, '69.999.999-9', 'Elena',
        )
        self.client.force_authenticate(self.admin_a)

        primera = self.client.post(self.url, {}, format='json')
        segunda = self.client.post(
            reverse('apoderado-activar-contrato', args=[segundo_usuario.id]),
            {}, format='json',
        )

        anio = timezone.localdate().year
        self.assertEqual(primera.data['numero_contrato'], f'CTR-{anio}-0001')
        self.assertEqual(segunda.data['numero_contrato'], f'CTR-{anio}-0002')
        self.assertEqual(
            Contrato.objects.values('numero_contrato').distinct().count(), 2,
        )

    def test_retorna_409_si_ya_existe_contrato_vigente(self):
        self.client.force_authenticate(self.admin_a)
        primera = self.client.post(self.url, {}, format='json')

        segunda = self.client.post(self.url, {}, format='json')

        self.assertEqual(primera.status_code, 201)
        self.assertEqual(segunda.status_code, 409)
        self.assertEqual(Contrato.objects.count(), 1)

    def test_apoderado_puede_consultar_el_contrato_despues_de_activarlo(self):
        self.client.force_authenticate(self.admin_a)
        activacion = self.client.post(self.url, {}, format='json')
        self.client.force_authenticate(self.usuario)

        consulta = self.client.get(reverse('apoderado-contrato-vigente'))

        self.assertEqual(activacion.status_code, 201)
        self.assertEqual(consulta.status_code, 200)
        self.assertEqual(
            consulta.data['numero_contrato'], activacion.data['numero_contrato'],
        )
        self.assertEqual(
            [item['id'] for item in consulta.data['estudiantes']],
            [self.estudiante_a_1.id, self.estudiante_a_2.id],
        )
