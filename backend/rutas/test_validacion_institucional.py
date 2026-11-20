from datetime import date, timedelta

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase, APIClient

from usuarios.models import (
    CodigoQREntrega,
    Colegio,
    DelegadoSede,
    Estudiante,
    PerfilApoderado,
    PerfilConductor,
    PerfilDelegado,
    PersonaAutorizada,
    RegistroAbordaje,
    Ruta,
    Sede,
    Usuario,
)


# Modo normal: el QR del inspector es de un solo uso (el QR fijo de demostración se prueba en test_qr_demo.py).
@override_settings(MODO_DEMOSTRACION=False)
class ValidacionInstitucionalAbordajeTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio Institucional')
        self.otro_colegio = Colegio.objects.create(nombre='Colegio Ajeno')
        self.conductor_user = Usuario.objects.create_user(
            username='conductor-institucional@example.com',
            email='conductor-institucional@example.com',
            password='Password123!',
            rol='conductor',
            colegio=self.colegio,
        )
        self.conductor = PerfilConductor.objects.create(
            usuario=self.conductor_user,
            colegio=self.colegio,
            rut='11.111.111-1',
        )
        apoderado_user = Usuario.objects.create_user(
            username='apoderado-institucional@example.com',
            email='apoderado-institucional@example.com',
            password='Password123!',
            rol='apoderado',
            colegio=self.colegio,
        )
        self.apoderado = PerfilApoderado.objects.create(
            usuario=apoderado_user, colegio=self.colegio, rut='22.222.222-2'
        )
        self.estudiante = Estudiante.objects.create(
            apoderado=self.apoderado,
            colegio=self.colegio,
            nombre='Ana',
            apellido='Institucional',
            rut='33.333.333-3',
            fecha_nacimiento=date(2015, 1, 1),
            curso='5 basico',
            direccion_principal='Colegio 123',
        )
        self.ruta = Ruta.objects.create(
            nombre='Vuelta institucional',
            colegio=self.colegio,
            conductor_perfil=self.conductor,
            sentido='desde_colegio',
            estado='activa',
        )
        self.ruta.estudiantes.add(self.estudiante)
        self.inspector_user = Usuario.objects.create_user(
            username='inspector-institucional@example.com',
            email='inspector-institucional@example.com',
            password='Password123!',
            rol='delegado',
            colegio=self.colegio,
            first_name='Ines',
            last_name='Inspectora',
        )
        self.inspector = PerfilDelegado.objects.create(
            usuario=self.inspector_user,
            colegio=self.colegio,
            rut='44.444.444-4',
            tipo_delegado='inspector',
        )
        # Todo inspector tiene su sede; el estudiante sin sede lo recibe cualquier inspector del colegio.
        DelegadoSede.objects.create(
            delegado=self.inspector, sede=Sede.objects.create(colegio=self.colegio, nombre='Sede inspector'),
        )
        self.client = APIClient()

    def generar_qr(self, usuario=None):
        self.client.force_authenticate(usuario or self.inspector_user)
        respuesta = self.client.post('/api/rutas/generar-qr-entrega/', {}, format='json')
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        return respuesta.data['qr_payload']

    def datos(self, qr, estudiante=None, ruta=None):
        return {
            'ruta_id': (ruta or self.ruta).id,
            'estudiante_id': (estudiante or self.estudiante).id,
            'qr_payload': qr,
        }

    def consultar(self, qr, **kwargs):
        self.client.force_authenticate(self.conductor_user)
        return self.client.post(
            '/api/rutas/consultar-validacion-institucional/',
            self.datos(qr, **kwargs),
            format='json',
        )

    def confirmar(self, qr, **kwargs):
        self.client.force_authenticate(self.conductor_user)
        return self.client.post(
            '/api/rutas/confirmar-abordaje-institucional/',
            self.datos(qr, **kwargs),
            format='json',
        )

    def test_consulta_y_confirmacion_exitosa_persisten_auditoria(self):
        qr = self.generar_qr()
        consulta = self.consultar(qr)
        confirmacion = self.confirmar(qr)

        self.assertEqual(consulta.status_code, 200, consulta.data)
        self.assertEqual(confirmacion.status_code, 200, confirmacion.data)
        self.assertTrue(self.ruta.estudiantes_abordados.filter(pk=self.estudiante.pk).exists())
        registro = RegistroAbordaje.objects.get(ruta=self.ruta, estudiante=self.estudiante)
        self.assertEqual(registro.conductor, self.conductor)
        self.assertEqual(registro.colegio, self.colegio)
        self.assertEqual(registro.delegado, self.inspector)
        self.assertEqual(registro.metodo_validacion, 'validacion_institucional')
        self.assertIsNotNone(registro.abordado_en)

    def test_vuelta_rechaza_el_qr_del_estudiante(self):
        self.ruta.estado = 'en_ruta'
        self.ruta.save(update_fields=['estado', 'updated_at'])
        self.client.force_authenticate(self.apoderado.usuario)
        generado = self.client.post(
            '/api/rutas/generar-qr-entrega/',
            {'estudiante_id': self.estudiante.id, 'proposito': 'abordaje'}, format='json',
        )
        self.client.force_authenticate(self.conductor_user)
        respuesta = self.client.post(
            '/api/rutas/escanear-qr/', {'qr_payload': generado.data['qr_payload']}, format='json',
        )
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('inspector', respuesta.data['message'])
        self.assertFalse(self.ruta.estudiantes_abordados.exists())

    def _felipe(self, *estudiantes):
        usuario = Usuario.objects.create_user(
            username='felipe@example.com', email='felipe@example.com', password='Password123!',
            rol='delegado', first_name='Felipe',
        )
        perfil = PerfilDelegado.objects.create(usuario=usuario, rut='21900121-1', tipo_delegado='autorizado')
        for estudiante in estudiantes:
            PersonaAutorizada.objects.create(
                estudiante=estudiante, apoderado=self.apoderado, colegio=self.colegio,
                nombre='Felipe', rut='21900121-1',
            )
        return usuario, perfil

    def _segundo_estudiante(self):
        otro = Estudiante.objects.create(
            apoderado=self.apoderado, colegio=self.colegio, nombre='Beto', apellido='Dos',
            rut='77.777.777-7', fecha_nacimiento=date(2015, 1, 1), curso='5 basico',
            direccion_principal='Otra 456',
        )
        self.ruta.estudiantes.add(otro)
        return otro

    def _en_ruta(self, sentido):
        self.ruta.sentido = sentido
        self.ruta.estado = 'en_ruta'
        self.ruta.save(update_fields=['sentido', 'estado', 'updated_at'])

    def _qr_de(self, usuario, estudiante=None):
        self.client.force_authenticate(usuario)
        datos = {'estudiante_id': estudiante.id} if estudiante else {}
        respuesta = self.client.post('/api/rutas/generar-qr-entrega/', datos, format='json')
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.client.force_authenticate(self.conductor_user)
        return respuesta.data['qr_payload']

    def _confirmar_autorizado(self, qr, *estudiantes):
        return self.client.post(
            '/api/rutas/confirmar-entrega-multiple/',
            {'estudiante_ids': [est.id for est in estudiantes], 'qr_payload': qr}, format='json',
        )

    def test_un_solo_qr_de_la_persona_autorizada_sirve_en_ambos_sentidos(self):
        usuario, perfil = self._felipe(self.estudiante)

        self._en_ruta('hacia_colegio')
        qr = self._qr_de(usuario, self.estudiante)
        consulta = self.client.post('/api/rutas/consultar-qr-entrega/', {'qr_payload': qr}, format='json')
        self.assertTrue(consulta.data['abordaje_autorizado'])
        self.assertEqual(self._confirmar_autorizado(qr, self.estudiante).status_code, 200)
        self.assertTrue(self.ruta.estudiantes_abordados.filter(pk=self.estudiante.pk).exists())
        self.assertFalse(self.ruta.estudiantes_entregados.exists())
        self.assertEqual(RegistroAbordaje.objects.get().delegado, perfil)

        self.ruta.sentido = 'desde_colegio'
        self.ruta.reparto_iniciado_en = timezone.now()
        self.ruta.save(update_fields=['sentido', 'reparto_iniciado_en', 'updated_at'])
        self.ruta.paradas_completadas.clear()
        qr = self._qr_de(usuario, self.estudiante)
        respuesta = self._confirmar_autorizado(qr, self.estudiante)
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertTrue(self.ruta.estudiantes_entregados.filter(pk=self.estudiante.pk).exists())

    def test_qr_general_con_varios_estudiantes_solo_sirve_en_la_ida(self):
        otro = self._segundo_estudiante()
        usuario, _ = self._felipe(self.estudiante, otro)

        self._en_ruta('hacia_colegio')
        qr = self._qr_de(usuario)
        self.assertEqual(self._confirmar_autorizado(qr, self.estudiante, otro).status_code, 200)
        self.assertEqual(self.ruta.estudiantes_abordados.count(), 2)

        self.ruta.sentido = 'desde_colegio'
        self.ruta.reparto_iniciado_en = timezone.now()
        self.ruta.save(update_fields=['sentido', 'reparto_iniciado_en', 'updated_at'])
        self.ruta.paradas_completadas.clear()
        self.ruta.paradas_completadas.add(self.estudiante)  # Ya se resolvió: otro es la parada actual.
        general = self._qr_de(usuario)
        consulta = self.client.post('/api/rutas/consultar-qr-entrega/', {'qr_payload': general}, format='json')
        self.assertEqual(consulta.status_code, 400)
        self.assertEqual(self._confirmar_autorizado(general, self.estudiante).status_code, 400)

        individual = self._qr_de(usuario, otro)
        consulta = self.client.post('/api/rutas/consultar-qr-entrega/', {'qr_payload': individual}, format='json')
        self.assertEqual([item['id'] for item in consulta.data['estudiantes']], [otro.id])
        self.assertEqual(self._confirmar_autorizado(individual, otro).status_code, 200)
        self.assertFalse(self.ruta.estudiantes_entregados.filter(pk=self.estudiante.pk).exists())

    def test_persona_autorizada_no_genera_qr_de_un_estudiante_ajeno(self):
        usuario, _ = self._felipe()
        self.client.force_authenticate(usuario)
        respuesta = self.client.post(
            '/api/rutas/generar-qr-entrega/', {'estudiante_id': self.estudiante.id}, format='json',
        )
        self.assertEqual(respuesta.status_code, 404)

    def test_lista_estudiantes_de_persona_autorizada_sin_vinculo_al_perfil(self):
        usuario, _ = self._felipe(self.estudiante)
        self.assertFalse(PersonaAutorizada.objects.exclude(perfil_delegado=None).exists())
        self.client.force_authenticate(usuario)
        respuesta = self.client.get('/api/delegados/estudiantes/')
        self.assertEqual([item['id'] for item in respuesta.data], [self.estudiante.id])

    def test_qr_vencido_es_rechazado(self):
        qr = self.generar_qr()
        CodigoQREntrega.objects.update(expira_en=timezone.now() - timedelta(seconds=1))
        respuesta = self.consultar(qr)
        self.assertEqual(respuesta.status_code, 400)
        self.assertFalse(RegistroAbordaje.objects.exists())

    def test_qr_es_de_un_solo_uso(self):
        qr = self.generar_qr()
        self.assertEqual(self.confirmar(qr).status_code, 200)
        self.ruta.estudiantes_abordados.clear()
        RegistroAbordaje.objects.all().delete()
        respuesta = self.confirmar(qr)
        self.assertEqual(respuesta.status_code, 400)

    def test_delegado_de_otro_colegio_es_rechazado(self):
        usuario = Usuario.objects.create_user(
            username='inspector-ajeno@example.com', email='inspector-ajeno@example.com',
            password='Password123!', rol='delegado', colegio=self.otro_colegio,
        )
        PerfilDelegado.objects.create(
            usuario=usuario, colegio=self.otro_colegio, rut='55.555.555-5',
            tipo_delegado='inspector',
        )
        respuesta = self.consultar(self.generar_qr(usuario))
        self.assertEqual(respuesta.status_code, 403)

    def test_estudiante_ajeno_es_rechazado(self):
        ajeno = Estudiante.objects.create(
            apoderado=self.apoderado, colegio=self.colegio, nombre='Otro', apellido='Alumno',
            rut='66.666.666-6', fecha_nacimiento=date(2015, 1, 1), curso='5 basico',
            direccion_principal='Otra direccion',
        )
        respuesta = self.consultar(self.generar_qr(), estudiante=ajeno)
        self.assertEqual(respuesta.status_code, 403)

    def test_delegado_asignado_a_otra_sede_es_rechazado(self):
        sede_estudiante = Sede.objects.create(colegio=self.colegio, nombre='Sede estudiante')
        sede_delegado = Sede.objects.create(colegio=self.colegio, nombre='Sede delegado')
        self.estudiante.sede = sede_estudiante
        self.estudiante.save(update_fields=['sede', 'updated_at'])
        self.ruta.sede = sede_estudiante
        self.ruta.save(update_fields=['sede', 'updated_at'])
        DelegadoSede.objects.filter(delegado=self.inspector).update(sede=sede_delegado)

        respuesta = self.consultar(self.generar_qr())

        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(RegistroAbordaje.objects.exists())

    def test_validacion_funciona_en_cada_recorrido_de_la_ruta(self):
        self.assertEqual(self.confirmar(self.generar_qr()).status_code, 200)

        # Al finalizar se vacían los abordados; el registro anterior queda como historial.
        self.ruta.estudiantes_abordados.clear()
        respuesta = self.confirmar(self.generar_qr())

        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(RegistroAbordaje.objects.filter(
            ruta=self.ruta, estudiante=self.estudiante
        ).count(), 2)

    def test_abordaje_duplicado_es_rechazado_sin_consumir_nuevo_qr(self):
        self.assertEqual(self.confirmar(self.generar_qr()).status_code, 200)
        nuevo_qr = self.generar_qr()
        respuesta = self.confirmar(nuevo_qr)
        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(RegistroAbordaje.objects.filter(
            ruta=self.ruta, estudiante=self.estudiante
        ).count(), 1)
        codigo = CodigoQREntrega.objects.filter(usado_en__isnull=True).latest('creado_en')
        self.assertIsNone(codigo.usado_en)

    def test_solo_ruta_desde_colegio_activa_o_en_ruta(self):
        qr = self.generar_qr()
        self.ruta.sentido = 'hacia_colegio'
        self.ruta.save(update_fields=['sentido', 'reparto_iniciado_en', 'updated_at'])
        self.ruta.paradas_completadas.clear()
        self.assertEqual(self.consultar(qr).status_code, 400)
        self.ruta.sentido = 'desde_colegio'
        self.ruta.reparto_iniciado_en = timezone.now()
        self.ruta.estado = 'finalizada'
        self.ruta.save(update_fields=['sentido', 'estado', 'updated_at'])
        self.assertEqual(self.consultar(qr).status_code, 400)
