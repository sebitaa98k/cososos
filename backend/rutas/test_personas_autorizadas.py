from django.utils import timezone
from datetime import date

from django.test import override_settings
from rest_framework.test import APITestCase

from usuarios.models import (
    Colegio, DelegadoSede, Estudiante, Notificacion, PerfilApoderado,
    PerfilConductor, PerfilDelegado, PersonaAutorizada, RegistroEntrega,
    Ruta, Sede, Usuario,
)
from rutas.abordaje import registrar_entrega


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class PersonasAutorizadasEntregaTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio PB21', direccion='Escuela El Carmen 270')
        self.sede = Sede.objects.create(colegio=self.colegio, nombre='Sede Central', direccion='Escuela El Carmen 270')
        apoderado_user = Usuario.objects.create_user(
            username='apoderado-pb21', email='apoderado-pb21@example.com', password='test',
            rol='apoderado', colegio=self.colegio, first_name='Andrea', last_name='Tutor',
        )
        self.apoderado = PerfilApoderado.objects.create(usuario=apoderado_user, colegio=self.colegio, rut='11.111.111-1')
        conductor_user = Usuario.objects.create_user(
            username='conductor-pb21', email='conductor-pb21@example.com', password='test',
            rol='conductor', colegio=self.colegio,
        )
        self.conductor = PerfilConductor.objects.create(usuario=conductor_user, colegio=self.colegio, rut='22.222.222-2')
        self.estudiante = Estudiante.objects.create(
            apoderado=self.apoderado, colegio=self.colegio, sede=self.sede,
            nombre='Benjamin', apellido='Prueba', rut='33.333.333-3',
            fecha_nacimiento=date(2015, 1, 1), curso='5A', direccion_principal='Casa 123',
        )
        self.ruta = Ruta.objects.create(
            nombre='Vuelta PB21', sentido='desde_colegio', reparto_iniciado_en=timezone.now(), colegio=self.colegio, sede=self.sede,
            conductor_perfil=self.conductor, estado='en_ruta',
        )
        self.ruta.estudiantes.add(self.estudiante)
        self.ruta.estudiantes_abordados.add(self.estudiante)

    def delegado(self, sufijo, colegio=None, tipo='autorizado'):
        colegio = colegio or self.colegio
        user = Usuario.objects.create_user(
            username=f'delegado-{sufijo}', email=f'delegado-{sufijo}@example.com', password='test',
            rol='delegado', colegio=colegio, first_name='Daniela', last_name=sufijo,
        )
        return PerfilDelegado.objects.create(
            usuario=user, colegio=colegio, rut=f'44.444.44{sufijo[-1]}-{sufijo[-1]}', tipo_delegado=tipo,
        )

    def test_permite_varios_autorizados_y_registra_el_correcto(self):
        primero = self.delegado('1')
        segundo = self.delegado('2')
        PersonaAutorizada.objects.create(
            estudiante=self.estudiante, apoderado=self.apoderado, colegio=self.colegio,
            perfil_delegado=primero, nombre='Daniela Primera', rut=primero.rut,
        )
        autorizacion = PersonaAutorizada.objects.create(
            estudiante=self.estudiante, apoderado=self.apoderado, colegio=self.colegio,
            perfil_delegado=segundo, nombre='Daniela Perez', rut=segundo.rut,
        )

        resultado = registrar_entrega(self.ruta, self.estudiante, segundo, 'facial')
        registro = RegistroEntrega.objects.get(pk=resultado['registro_entrega_id'])

        self.assertEqual(self.estudiante.personas_autorizadas.count(), 2)
        self.assertEqual(registro.persona_autorizada, autorizacion)
        self.assertEqual(registro.receptor_nombre, 'Daniela Perez')
        self.assertEqual(registro.metodo_validacion, 'facial')
        self.assertEqual(registro.destino, 'Casa 123')
        self.assertIn('Daniela Perez', resultado['notificacion'].mensaje)
        self.assertIn('Casa 123', resultado['notificacion'].mensaje)

    def test_rechaza_persona_no_autorizada(self):
        no_autorizado = self.delegado('3')
        with self.assertRaisesMessage(ValueError, 'no está autorizada'):
            registrar_entrega(self.ruta, self.estudiante, no_autorizado, 'qr')
        self.assertFalse(RegistroEntrega.objects.exists())

    def test_rechaza_autorizado_de_otro_estudiante_y_colegio(self):
        otro_colegio = Colegio.objects.create(nombre='Otro colegio PB21')
        otro_apoderado_user = Usuario.objects.create_user(
            username='otro-apoderado-pb21', email='otro-apoderado-pb21@example.com', password='test',
            rol='apoderado', colegio=otro_colegio,
        )
        otro_apoderado = PerfilApoderado.objects.create(usuario=otro_apoderado_user, colegio=otro_colegio)
        otro_estudiante = Estudiante.objects.create(
            apoderado=otro_apoderado, colegio=otro_colegio, nombre='Otro', apellido='Alumno',
            rut='55.555.555-5', fecha_nacimiento=date(2015, 1, 1), curso='5A', direccion_principal='Otra casa',
        )
        perfil = self.delegado('4', colegio=otro_colegio)
        PersonaAutorizada.objects.create(
            estudiante=otro_estudiante, apoderado=otro_apoderado, colegio=otro_colegio,
            perfil_delegado=perfil, nombre='Autorizado ajeno', rut=perfil.rut,
        )
        with self.assertRaisesMessage(ValueError, 'no está autorizada'):
            registrar_entrega(self.ruta, self.estudiante, perfil, 'qr')

    def test_delegado_institucional_de_sede_es_valido(self):
        inspector = self.delegado('5', tipo='inspector')
        DelegadoSede.objects.create(sede=self.sede, delegado=inspector)
        self.ruta.sentido = 'hacia_colegio'
        self.ruta.save(update_fields=['sentido'])

        resultado = registrar_entrega(self.ruta, self.estudiante, inspector, 'qr')
        registro = RegistroEntrega.objects.get(pk=resultado['registro_entrega_id'])

        self.assertEqual(registro.tipo_receptor, 'delegado_institucional')
        self.assertEqual(registro.metodo_validacion, 'qr')
        self.assertEqual(registro.destino, 'Escuela El Carmen 270')
        self.assertIn('recibido por el delegado', resultado['notificacion'].mensaje)
        self.assertTrue(Notificacion.objects.filter(estudiante=self.estudiante, tipo='estudiante_llego').exists())

    def test_gestion_autorizados_notifica_solo_al_conductor_de_la_ruta(self):
        self.client.force_authenticate(self.apoderado.usuario)
        url = f'/api/estudiantes/{self.estudiante.id}/personas-autorizadas/'

        creada = self.client.post(url, {
            'nombre': 'Persona Mobile', 'rut': '99.999.999-9', 'telefono': '+56911111111'
        }, format='json')
        self.assertEqual(creada.status_code, 201, creada.data)
        persona_id = creada.data['id']
        modificada = self.client.patch(f'{url}{persona_id}/', {'nombre': 'Persona Actualizada'}, format='json')
        self.assertEqual(modificada.status_code, 200, modificada.data)
        eliminada = self.client.delete(f'{url}{persona_id}/')
        self.assertEqual(eliminada.status_code, 204)

        avisos = Notificacion.objects.filter(titulo='Personas autorizadas actualizadas')
        self.assertEqual(avisos.count(), 3)
        self.assertEqual(set(avisos.values_list('destinatario_id', flat=True)), {self.conductor.usuario_id})
