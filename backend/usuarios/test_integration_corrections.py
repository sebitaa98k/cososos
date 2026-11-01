from datetime import date

from django.test import TestCase
from rest_framework.test import APIClient

from usuarios.asignaciones import estudiantes_del_conductor, sincronizar_conductor_de_estudiantes
from usuarios.models import (
    Colegio,
    Contrato,
    Estudiante,
    PerfilApoderado,
    PerfilConductor,
    Ruta,
    Usuario,
)


class IntegrationCorrectionsTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.colegio_a = Colegio.objects.create(nombre='Integracion A')
        self.colegio_b = Colegio.objects.create(nombre='Integracion B')
        self.usuario = Usuario.objects.create_user(
            username='integracion-apoderado@example.com',
            email='integracion-apoderado@example.com',
            password='Password123!',
            first_name='Nombre',
            last_name='Original',
            rol='apoderado',
            colegio=self.colegio_a,
        )
        self.apoderado = PerfilApoderado.objects.create(
            usuario=self.usuario,
            colegio=self.colegio_a,
            rut='11.222.333-4',
            telefono='+56911111111',
        )
        self.estudiante_a = self.crear_estudiante(self.colegio_a, '21.111.111-1', 'Ana')
        self.estudiante_b = self.crear_estudiante(self.colegio_b, '22.222.222-2', 'Beto')

    def crear_estudiante(self, colegio, rut, nombre):
        return Estudiante.objects.create(
            apoderado=self.apoderado,
            colegio=colegio,
            nombre=nombre,
            apellido='Integracion',
            rut=rut,
            fecha_nacimiento=date(2015, 1, 1),
            curso='5A',
            direccion_principal='Calle Integracion 123',
            ubicacion_confirmada=True,
            latitud=-33.45,
            longitud=-70.66,
        )

    def test_apoderado_edita_solo_su_perfil_y_delete_password_no_esta_expuesto(self):
        self.client.force_authenticate(self.usuario)
        response = self.client.patch('/api/apoderados/perfil/', {
            'first_name': 'Nombre Nuevo',
            'last_name': 'Apellido Nuevo',
            'telefono': '+56922222222',
        }, format='json')

        self.assertEqual(response.status_code, 200, response.data)
        self.usuario.refresh_from_db()
        self.apoderado.refresh_from_db()
        self.assertEqual(self.usuario.first_name, 'Nombre Nuevo')
        self.assertEqual(self.apoderado.telefono, '+56922222222')

        otro = Usuario.objects.create_user(
            username='otro-apoderado@example.com', email='otro-apoderado@example.com',
            password='Password123!', rol='apoderado',
        )
        PerfilApoderado.objects.create(usuario=otro, rut='33.333.333-3')
        response = self.client.delete(f'/api/apoderados/{otro.id}/cambiar-password/')
        self.assertEqual(response.status_code, 405)
        self.assertTrue(Usuario.objects.filter(pk=otro.id).exists())

    def test_otro_rol_no_puede_editar_perfil_de_apoderado(self):
        conductor = Usuario.objects.create_user(
            username='perfil-conductor@example.com', email='perfil-conductor@example.com',
            password='Password123!', rol='conductor', colegio=self.colegio_a,
        )
        self.client.force_authenticate(conductor)
        response = self.client.patch('/api/apoderados/perfil/', {'first_name': 'Intruso'}, format='json')
        self.assertEqual(response.status_code, 403)

    def test_personas_autorizadas_funcionan_para_hijo_de_otro_colegio(self):
        self.client.force_authenticate(self.usuario)
        response = self.client.post(
            f'/api/estudiantes/{self.estudiante_b.id}/personas-autorizadas/',
            {'nombre': 'Persona Autorizada', 'rut': '44.444.444-4'},
            format='json',
        )
        self.assertEqual(response.status_code, 201, response.data)
        listado = self.client.get(f'/api/estudiantes/{self.estudiante_b.id}/personas-autorizadas/')
        self.assertEqual(listado.status_code, 200)
        self.assertEqual(len(listado.data), 1)

    def test_seguimiento_permite_hijo_de_otro_colegio(self):
        ruta = Ruta.objects.create(
            nombre='Ruta colegio B', colegio=self.colegio_b, estado='activa',
        )
        ruta.estudiantes.add(self.estudiante_b)
        self.client.force_authenticate(self.usuario)

        response = self.client.get('/api/seguimiento/', {'estudiante_id': self.estudiante_b.id})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['ruta']['id'], ruta.id)

    def test_lista_y_filtra_contratos_vigentes_por_colegio(self):
        contrato_a = Contrato.objects.create(
            numero_contrato='CTR-I-0001', apoderado=self.apoderado,
            colegio=self.colegio_a, fecha_firma=date.today(), estado='vigente',
        )
        contrato_a.estudiantes.add(self.estudiante_a)
        contrato_b = Contrato.objects.create(
            numero_contrato='CTR-I-0002', apoderado=self.apoderado,
            colegio=self.colegio_b, fecha_firma=date.today(), estado='vigente',
        )
        contrato_b.estudiantes.add(self.estudiante_b)
        self.client.force_authenticate(self.usuario)

        listado = self.client.get('/api/apoderados/contrato-vigente/', {'todos': 'true'})
        self.assertEqual(listado.status_code, 200)
        self.assertEqual([item['id'] for item in listado.data], [contrato_a.id, contrato_b.id])

        filtrado = self.client.get(
            '/api/apoderados/contrato-vigente/', {'colegio_id': self.colegio_b.id},
        )
        self.assertEqual(filtrado.status_code, 200)
        self.assertEqual(filtrado.data['id'], contrato_b.id)

    def test_registro_delegado_rechaza_colegio_inexistente(self):
        self.estudiante_a.rut_persona_autorizada = '55.555.555-5'
        self.estudiante_a.save(update_fields=['rut_persona_autorizada'])
        response = self.client.post('/api/auth/registro-delegado/', {
            'nombre': 'Delegado', 'apellido': 'Invalido', 'rut': '55.555.555-5',
            'email': 'delegado-invalido@example.com', 'telefono': '',
            'password': 'Password123!', 'colegio_id': 999999,
        }, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('colegio_id', response.data['errors'])
        self.assertFalse(Usuario.objects.filter(email='delegado-invalido@example.com').exists())

    def test_ruta_finalizada_no_mantiene_asignacion_operacional(self):
        conductor_user = Usuario.objects.create_user(
            username='asignacion-conductor@example.com', email='asignacion-conductor@example.com',
            password='Password123!', rol='conductor', colegio=self.colegio_a,
        )
        conductor = PerfilConductor.objects.create(
            usuario=conductor_user, colegio=self.colegio_a, rut='66.666.666-6',
        )
        ruta = Ruta.objects.create(
            nombre='Ruta finalizada', colegio=self.colegio_a,
            conductor_perfil=conductor, estado='finalizada',
        )
        ruta.estudiantes.add(self.estudiante_a)
        self.estudiante_a.conductor = conductor
        self.estudiante_a.save(update_fields=['conductor'])

        sincronizar_conductor_de_estudiantes([self.estudiante_a.id])
        self.estudiante_a.refresh_from_db()
        self.assertIsNone(self.estudiante_a.conductor_id)
        self.assertFalse(estudiantes_del_conductor(conductor).filter(pk=self.estudiante_a.id).exists())
