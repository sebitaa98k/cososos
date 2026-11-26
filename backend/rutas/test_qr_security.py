import json
from datetime import date
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from usuarios.models import (
    CodigoQREntrega,
    DelegadoSede,
    Colegio,
    Estudiante,
    Notificacion,
    PerfilApoderado,
    PerfilConductor,
    PerfilDelegado,
    RegistroEntrega,
    Sede,
    Ruta,
    Usuario,
)


@override_settings(MODO_DEMOSTRACION=False)
class QRAbordajeSecurityTests(TestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio QR Abordaje')
        self.apoderado_user = Usuario.objects.create_user(
            username='apoderado-abordaje@example.com',
            email='apoderado-abordaje@example.com',
            password='Password123!', rol='apoderado',
        )
        self.apoderado = PerfilApoderado.objects.create(
            usuario=self.apoderado_user, rut='10.101.101-1'
        )
        self.conductor_user = Usuario.objects.create_user(
            username='conductor-abordaje@example.com',
            email='conductor-abordaje@example.com',
            password='Password123!', rol='conductor', colegio=self.colegio,
        )
        self.conductor = PerfilConductor.objects.create(
            usuario=self.conductor_user, colegio=self.colegio, rut='20.202.202-2'
        )
        self.estudiante = Estudiante.objects.create(
            apoderado=self.apoderado, conductor=self.conductor, colegio=self.colegio,
            nombre='Alumno', apellido='Abordaje', rut='30.303.303-3',
            fecha_nacimiento=date(2015, 3, 3), curso='5 basico',
            direccion_principal='Calle Abordaje 123',
        )
        self.ruta = Ruta.objects.create(
            nombre='Ruta de abordaje', colegio=self.colegio,
            conductor_perfil=self.conductor, estado='en_ruta',
        )
        self.ruta.estudiantes.add(self.estudiante)
        self.client = APIClient()

    def generar_qr_abordaje(self, estudiante=None):
        estudiante = estudiante or self.estudiante
        self.client.force_authenticate(self.apoderado_user)
        respuesta = self.client.post(
            '/api/rutas/generar-qr-entrega/',
            {'estudiante_id': estudiante.id, 'proposito': 'abordaje'},
            format='json',
        )
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        payload = json.loads(respuesta.data['qr_payload'])
        self.assertEqual(payload['tipo'], 'RUTAS_SEGURAS_ABORDAJE')
        return respuesta.data['qr_payload']

    def escanear(self, qr_payload):
        self.client.force_authenticate(self.conductor_user)
        return self.client.post(
            '/api/rutas/escanear-qr/', {'qr_payload': qr_payload}, format='json'
        )

    def test_qr_de_abordaje_valido(self):
        respuesta = self.escanear(self.generar_qr_abordaje())

        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(respuesta.data['abordaje']['estudiante_id'], self.estudiante.id)

    def test_qr_de_estudiante_que_ya_subio_avisa_y_no_se_consume(self):
        self.ruta.estudiantes_abordados.add(self.estudiante)
        qr = self.generar_qr_abordaje()

        respuesta = self.escanear(qr)

        self.assertEqual(respuesta.status_code, 409, respuesta.data)
        self.assertIn('ya subió', respuesta.data['message'])
        self.assertFalse(CodigoQREntrega.objects.filter(usado_en__isnull=False).exists())

    def test_qr_de_abordaje_alterado_es_rechazado(self):
        payload = json.loads(self.generar_qr_abordaje())
        payload['token'] += 'alterado'

        respuesta = self.escanear(json.dumps(payload))

        self.assertEqual(respuesta.status_code, 400, respuesta.data)
        self.assertFalse(self.ruta.estudiantes_abordados.filter(pk=self.estudiante.pk).exists())

    def test_qr_de_abordaje_vencido_es_rechazado(self):
        qr_payload = self.generar_qr_abordaje()
        CodigoQREntrega.objects.update(expira_en=timezone.now() - timedelta(seconds=1))

        respuesta = self.escanear(qr_payload)

        self.assertEqual(respuesta.status_code, 400, respuesta.data)
        self.assertIn('expirado', respuesta.data['message'])
        self.assertFalse(self.ruta.estudiantes_abordados.filter(pk=self.estudiante.pk).exists())

    def test_qr_de_estudiante_de_otra_ruta_es_rechazado(self):
        otro_usuario = Usuario.objects.create_user(
            username='otro-qr-abordaje@example.com', email='otro-qr-abordaje@example.com',
            password='Password123!', rol='conductor', colegio=self.colegio,
        )
        otro_conductor = PerfilConductor.objects.create(
            usuario=otro_usuario, colegio=self.colegio, rut='40.404.404-4'
        )
        estudiante_ajeno = Estudiante.objects.create(
            apoderado=self.apoderado, conductor=otro_conductor, colegio=self.colegio,
            nombre='Alumno', apellido='Ajeno', rut='50.505.505-5',
            fecha_nacimiento=date(2015, 5, 5), curso='5 basico',
            direccion_principal='Calle Ajena 500',
        )
        otra_ruta = Ruta.objects.create(
            nombre='Ruta ajena', colegio=self.colegio,
            conductor_perfil=otro_conductor, estado='en_ruta',
        )
        otra_ruta.estudiantes.add(estudiante_ajeno)

        respuesta = self.escanear(self.generar_qr_abordaje(estudiante_ajeno))

        self.assertEqual(respuesta.status_code, 400, respuesta.data)
        self.assertFalse(otra_ruta.estudiantes_abordados.filter(pk=estudiante_ajeno.pk).exists())

    def test_qr_valido_persiste_el_abordaje(self):
        respuesta = self.escanear(self.generar_qr_abordaje())

        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertTrue(self.ruta.estudiantes_abordados.filter(pk=self.estudiante.pk).exists())
        self.assertTrue(self.ruta.paradas_completadas.filter(pk=self.estudiante.pk).exists())
        self.assertTrue(Notificacion.objects.filter(
            estudiante=self.estudiante, tipo='estudiante_abordo'
        ).exists())

    def test_estudiante_id_sin_qr_es_rechazado(self):
        self.client.force_authenticate(self.conductor_user)
        respuesta = self.client.post(
            '/api/rutas/escanear-qr/',
            {'estudiante_id': self.estudiante.id},
            format='json',
        )

        self.assertEqual(respuesta.status_code, 400, respuesta.data)
        self.assertFalse(self.ruta.estudiantes_abordados.filter(pk=self.estudiante.pk).exists())

    def test_qr_de_abordaje_reutilizado_es_rechazado_sin_duplicar_aviso(self):
        qr_payload = self.generar_qr_abordaje()
        primera = self.escanear(qr_payload)
        segunda = self.escanear(qr_payload)

        self.assertEqual(primera.status_code, 200, primera.data)
        self.assertEqual(segunda.status_code, 400, segunda.data)
        self.assertEqual(Notificacion.objects.filter(
            estudiante=self.estudiante, tipo='estudiante_abordo'
        ).count(), 1)


# Modo normal: los QR son de un solo uso (el QR fijo de demostración se prueba en test_qr_demo.py).
@override_settings(MODO_DEMOSTRACION=False)
class QREntregaSecurityTests(TestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio QR')
        self.apoderado_user = Usuario.objects.create_user(
            username='apoderado-qr@example.com', email='apoderado-qr@example.com',
            password='Password123!', rol='apoderado',
        )
        self.apoderado = PerfilApoderado.objects.create(
            usuario=self.apoderado_user, rut='11.111.111-1'
        )
        self.conductor_user = Usuario.objects.create_user(
            username='conductor-qr@example.com', email='conductor-qr@example.com',
            password='Password123!', rol='conductor', colegio=self.colegio,
        )
        self.conductor = PerfilConductor.objects.create(
            usuario=self.conductor_user, colegio=self.colegio, rut='22.222.222-2'
        )
        self.estudiante = Estudiante.objects.create(
            apoderado=self.apoderado, conductor=self.conductor, colegio=self.colegio,
            nombre='Ana', apellido='QR', rut='33.333.333-3',
            fecha_nacimiento=date(2015, 1, 1), curso='5 basico',
            direccion_principal='Calle QR 123',
        )
        # La asignación conductor-estudiante se deriva de la ruta.
        self.ruta = Ruta.objects.create(
            nombre='Ruta QR', colegio=self.colegio, conductor_perfil=self.conductor,
            estado='en_ruta',
        )
        self.ruta.estudiantes.add(self.estudiante)
        self.ruta.estudiantes_abordados.add(self.estudiante)
        self.ruta.paradas_completadas.add(self.estudiante)
        self.client = APIClient()

    def generar_qr(self):
        self.client.force_authenticate(self.apoderado_user)
        respuesta = self.client.post('/api/rutas/generar-qr-entrega/', {}, format='json')
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        return respuesta.data['qr_payload']

    def usar_vuelta(self):
        # El apoderado y sus autorizados reciben al estudiante en la vuelta (colegio → casa).
        self.ruta.sentido = 'desde_colegio'
        self.ruta.reparto_iniciado_en = timezone.now()
        self.ruta.save(update_fields=['sentido', 'reparto_iniciado_en', 'updated_at'])
        self.ruta.paradas_completadas.clear()

    def test_en_la_ida_el_qr_del_apoderado_sirve_para_que_suba_su_hijo(self):
        # Un solo QR del apoderado: en la ida registra la subida (no la entrega).
        self.ruta.estudiantes_abordados.remove(self.estudiante)
        self.ruta.paradas_completadas.remove(self.estudiante)
        qr = self.generar_qr()
        self.client.force_authenticate(self.conductor_user)

        consulta = self.client.post('/api/rutas/consultar-qr-entrega/', {'qr_payload': qr}, format='json')
        self.assertEqual(consulta.status_code, 200, consulta.data)
        self.assertTrue(consulta.data['abordaje_autorizado'])
        self.assertEqual([e['id'] for e in consulta.data['estudiantes']], [self.estudiante.id])

        subida = self.client.post(
            '/api/rutas/confirmar-entrega-multiple/',
            {'qr_payload': qr, 'estudiante_ids': [self.estudiante.id]}, format='json',
        )
        self.assertEqual(subida.status_code, 200, subida.data)
        self.assertTrue(self.ruta.estudiantes_abordados.filter(pk=self.estudiante.pk).exists())
        self.assertFalse(self.ruta.estudiantes_entregados.filter(pk=self.estudiante.pk).exists())

    def test_en_la_ida_el_qr_del_apoderado_no_sirve_si_su_hijo_ya_subio(self):
        qr = self.generar_qr()
        self.client.force_authenticate(self.conductor_user)

        consulta = self.client.post('/api/rutas/consultar-qr-entrega/', {'qr_payload': qr}, format='json')

        self.assertEqual(consulta.status_code, 400, consulta.data)
        self.assertIn('falta por subir', consulta.data['message'])

    def test_en_la_vuelta_solo_se_listan_estudiantes_a_bordo(self):
        self.usar_vuelta()
        self.ruta.estudiantes_abordados.remove(self.estudiante)
        qr = self.generar_qr()
        self.client.force_authenticate(self.conductor_user)

        consulta = self.client.post('/api/rutas/consultar-qr-entrega/', {'qr_payload': qr}, format='json')

        self.assertEqual(consulta.status_code, 400, consulta.data)
        self.assertIn('a bordo', consulta.data['message'])

    def crear_inspector(self, colegio=None, sufijo='institucional'):
        colegio = colegio or self.colegio
        numero = PerfilDelegado.objects.count() + 1
        usuario = Usuario.objects.create_user(
            username=f'inspector-{sufijo}@example.com', email=f'inspector-{sufijo}@example.com',
            password='Password123!', rol='delegado', colegio=colegio,
            first_name='Juan', last_name='Inspector',
        )
        perfil = PerfilDelegado.objects.create(
            usuario=usuario, colegio=colegio, rut=f'66.666.66{numero}-{numero}',
            tipo_delegado='inspector',
        )
        DelegadoSede.objects.create(
            delegado=perfil, sede=Sede.objects.create(colegio=colegio, nombre=f'Sede {sufijo}'),
        )
        self.client.force_authenticate(usuario)
        respuesta = self.client.post('/api/rutas/generar-qr-entrega/', {}, format='json')
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        return perfil, respuesta.data['qr_payload']

    def test_recepcion_institucional_funciona_en_cada_recorrido_de_la_ruta(self):
        inspector, qr = self.crear_inspector()
        datos = {'qr_payload': qr, 'estudiante_ids': [self.estudiante.id]}
        self.client.force_authenticate(self.conductor_user)
        primera = self.client.post('/api/rutas/confirmar-entrega-multiple/', datos, format='json')
        self.assertEqual(primera.status_code, 200, primera.data)

        # La ruta es diaria: al día siguiente se reinicia y el estudiante vuelve a subir.
        self.ruta.estudiantes_entregados.clear()
        self.client.force_authenticate(inspector.usuario)
        nuevo_qr = self.client.post('/api/rutas/generar-qr-entrega/', {}, format='json').data['qr_payload']
        self.client.force_authenticate(self.conductor_user)
        segunda = self.client.post(
            '/api/rutas/confirmar-entrega-multiple/',
            {'qr_payload': nuevo_qr, 'estudiante_ids': [self.estudiante.id]}, format='json',
        )

        self.assertEqual(segunda.status_code, 200, segunda.data)
        self.assertEqual(RegistroEntrega.objects.filter(ruta=self.ruta, estudiante=self.estudiante).count(), 2)

    def test_qr_inspector_recibe_todos_los_abordados_pendientes(self):
        segundo = Estudiante.objects.create(
            apoderado=self.apoderado, conductor=self.conductor, colegio=self.colegio,
            nombre='Beto', apellido='QR', rut='77.777.777-7', fecha_nacimiento=date(2015, 1, 1),
            curso='5 basico', direccion_principal='Calle QR 456',
        )
        self.ruta.estudiantes.add(segundo)
        self.ruta.estudiantes_abordados.add(segundo)
        self.ruta.paradas_completadas.add(segundo)
        inspector, qr = self.crear_inspector()
        self.client.force_authenticate(self.conductor_user)

        consulta = self.client.post('/api/rutas/consultar-qr-entrega/', {'qr_payload': qr}, format='json')
        self.assertEqual(consulta.status_code, 200, consulta.data)
        self.assertTrue(consulta.data['entrega_institucional'])
        self.assertEqual(consulta.data['cantidad_estudiantes'], 2)
        self.assertEqual(consulta.data['persona']['rol'], 'Inspector Institucional')

        ids = [item['id'] for item in consulta.data['estudiantes']]
        confirmacion = self.client.post(
            '/api/rutas/confirmar-entrega-multiple/',
            {'qr_payload': qr, 'estudiante_ids': ids}, format='json',
        )
        self.assertEqual(confirmacion.status_code, 200, confirmacion.data)
        self.assertEqual(self.ruta.estudiantes_entregados.count(), 2)
        registros = RegistroEntrega.objects.filter(ruta=self.ruta)
        self.assertEqual(registros.count(), 2)
        self.assertEqual(set(registros.values_list('perfil_delegado_id', flat=True)), {inspector.id})
        self.assertEqual(set(registros.values_list('colegio_id', flat=True)), {self.colegio.id})
        self.assertEqual(set(registros.values_list('metodo_validacion', flat=True)), {'qr'})
        self.assertEqual(Notificacion.objects.filter(tipo='estudiante_llego').count(), 2)

        repetida = self.client.post(
            '/api/rutas/confirmar-entrega-multiple/',
            {'qr_payload': qr, 'estudiante_ids': ids}, format='json',
        )
        self.assertEqual(repetida.status_code, 400)

    def test_ruta_ida_no_finaliza_con_estudiantes_pendientes(self):
        self.client.force_authenticate(self.conductor_user)

        respuesta = self.client.post(
            '/api/rutas/finalizar/', {'ruta_id': self.ruta.id}, format='json'
        )

        self.assertEqual(respuesta.status_code, 409, respuesta.data)
        self.assertTrue(respuesta.data['requiere_recepcion_institucional'])
        self.assertEqual(respuesta.data['estudiantes_pendientes'], 1)
        self.ruta.refresh_from_db()
        self.assertEqual(self.ruta.estado, 'en_ruta')

    def test_ruta_ida_finaliza_despues_de_recepcion_institucional(self):
        _, qr = self.crear_inspector(sufijo='cierre')
        self.client.force_authenticate(self.conductor_user)

        entrega = self.client.post(
            '/api/rutas/confirmar-entrega-multiple/',
            {'qr_payload': qr, 'estudiante_ids': [self.estudiante.id]}, format='json',
        )
        cierre = self.client.post(
            '/api/rutas/finalizar/', {'ruta_id': self.ruta.id}, format='json'
        )

        self.assertEqual(entrega.status_code, 200, entrega.data)
        self.assertEqual(cierre.status_code, 200, cierre.data)
        self.ruta.refresh_from_db()
        self.assertEqual(self.ruta.estado, 'finalizada')
        self.assertTrue(self.ruta.estudiantes_entregados.filter(pk=self.estudiante.pk).exists())
        self.assertTrue(RegistroEntrega.objects.filter(
            ruta=self.ruta, estudiante=self.estudiante, metodo_validacion='qr'
        ).exists())

    def test_ruta_vuelta_no_finaliza_con_estudiantes_a_bordo(self):
        self.usar_vuelta()
        self.client.force_authenticate(self.conductor_user)

        respuesta = self.client.post(
            '/api/rutas/finalizar/', {'ruta_id': self.ruta.id}, format='json'
        )

        self.assertEqual(respuesta.status_code, 409, respuesta.data)
        self.assertIn('Ana Qr', respuesta.data['message'])
        self.assertNotIn('requiere_recepcion_institucional', respuesta.data)
        self.ruta.refresh_from_db()
        self.assertEqual(self.ruta.estado, 'en_ruta')

    def test_ruta_vuelta_no_exige_recepcion_institucional(self):
        self.ruta.sentido = 'desde_colegio'
        self.ruta.reparto_iniciado_en = timezone.now()
        self.ruta.save(update_fields=['sentido', 'reparto_iniciado_en', 'updated_at'])
        self.ruta.paradas_completadas.clear()
        self.ruta.estudiantes_entregados.add(self.estudiante)
        self.client.force_authenticate(self.conductor_user)

        respuesta = self.client.post(
            '/api/rutas/finalizar/', {'ruta_id': self.ruta.id}, format='json'
        )

        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.ruta.refresh_from_db()
        self.assertEqual(self.ruta.estado, 'finalizada')

    def test_qr_inspector_no_permite_recepcion_parcial(self):
        _, qr = self.crear_inspector(sufijo='parcial')
        segundo = Estudiante.objects.create(
            apoderado=self.apoderado, conductor=self.conductor, colegio=self.colegio,
            nombre='Cata', apellido='QR', rut='88.888.888-8', fecha_nacimiento=date(2015, 1, 1),
            curso='5 basico', direccion_principal='Calle QR 789',
        )
        self.ruta.estudiantes.add(segundo)
        self.ruta.estudiantes_abordados.add(segundo)
        self.ruta.paradas_completadas.add(segundo)
        self.client.force_authenticate(self.conductor_user)
        respuesta = self.client.post(
            '/api/rutas/confirmar-entrega-multiple/',
            {'qr_payload': qr, 'estudiante_ids': [self.estudiante.id]}, format='json',
        )
        self.assertEqual(respuesta.status_code, 400)
        self.assertFalse(RegistroEntrega.objects.exists())

    def test_qr_inspector_de_otro_colegio_es_rechazado(self):
        otro = Colegio.objects.create(nombre='Colegio Inspector Ajeno')
        _, qr = self.crear_inspector(otro, 'ajeno')
        self.client.force_authenticate(self.conductor_user)
        respuesta = self.client.post('/api/rutas/consultar-qr-entrega/', {'qr_payload': qr}, format='json')
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(RegistroEntrega.objects.exists())

    def test_rechaza_qr_inventado(self):
        self.client.force_authenticate(self.conductor_user)
        respuesta = self.client.post(
            '/api/rutas/consultar-qr-entrega/',
            {'qr_payload': '{"tipo":"RUTAS_SEGURAS_ENTREGA","token":"inventado"}'},
            format='json',
        )
        self.assertEqual(respuesta.status_code, 400)

    def test_qr_valido_se_consume_una_sola_vez(self):
        self.usar_vuelta()
        qr = self.generar_qr()
        self.client.force_authenticate(self.conductor_user)
        consulta = self.client.post(
            '/api/rutas/consultar-qr-entrega/', {'qr_payload': qr}, format='json'
        )
        self.assertEqual(consulta.status_code, 200, consulta.data)

        payload = {'qr_payload': qr, 'estudiante_ids': [self.estudiante.id]}
        primera = self.client.post('/api/rutas/confirmar-entrega-multiple/', payload, format='json')
        segunda = self.client.post('/api/rutas/confirmar-entrega-multiple/', payload, format='json')
        self.assertEqual(primera.status_code, 200, primera.data)
        self.assertEqual(segunda.status_code, 400)
        self.assertTrue(self.ruta.estudiantes_entregados.filter(pk=self.estudiante.pk).exists())
        self.assertEqual(self.estudiante.registros_entrega.get(ruta=self.ruta).metodo_validacion, 'qr')
        self.assertTrue(self.ruta.paradas_completadas.filter(pk=self.estudiante.pk).exists())

        ruta_actual = self.client.get('/api/rutas/mi-ruta/')
        self.assertEqual(ruta_actual.status_code, 200, ruta_actual.data)
        parada = ruta_actual.data['paradas'][0]
        self.assertEqual(parada['estado'], 'entregado')
        self.assertTrue(parada['entregado'])

    def test_no_permite_entregar_estudiante_que_no_haya_abordado(self):
        self.usar_vuelta()
        self.ruta.estudiantes_abordados.remove(self.estudiante)
        qr = self.generar_qr()
        self.client.force_authenticate(self.conductor_user)

        respuesta = self.client.post(
            '/api/rutas/confirmar-entrega-multiple/',
            {'qr_payload': qr, 'estudiante_ids': [self.estudiante.id]},
            format='json',
        )

        self.assertEqual(respuesta.status_code, 400, respuesta.data)
        self.assertIn('no haya abordado', respuesta.data['message'])
        self.assertFalse(self.ruta.estudiantes_entregados.filter(pk=self.estudiante.pk).exists())
        self.assertFalse(Notificacion.objects.filter(
            estudiante=self.estudiante, tipo='estudiante_llego'
        ).exists())

    def test_no_permite_entregar_estudiante_de_otra_ruta_activa(self):
        self.usar_vuelta()
        otro_usuario = Usuario.objects.create_user(
            username='otro-conductor@example.com', email='otro-conductor@example.com',
            password='Password123!', rol='conductor', colegio=self.colegio,
        )
        otro_conductor = PerfilConductor.objects.create(
            usuario=otro_usuario, colegio=self.colegio, rut='44.444.444-4'
        )
        estudiante_ajeno = Estudiante.objects.create(
            apoderado=self.apoderado, conductor=otro_conductor, colegio=self.colegio,
            nombre='Berta', apellido='Ajena', rut='55.555.555-5',
            fecha_nacimiento=date(2015, 2, 2), curso='5 basico',
            direccion_principal='Calle Ajena 456',
        )
        otra_ruta = Ruta.objects.create(
            nombre='Otra ruta', colegio=self.colegio,
            conductor_perfil=otro_conductor, estado='en_ruta',
        )
        otra_ruta.estudiantes.add(estudiante_ajeno)
        otra_ruta.estudiantes_abordados.add(estudiante_ajeno)
        qr = self.generar_qr()
        self.client.force_authenticate(self.conductor_user)

        respuesta = self.client.post(
            '/api/rutas/confirmar-entrega-multiple/',
            {'qr_payload': qr, 'estudiante_ids': [estudiante_ajeno.id]},
            format='json',
        )

        self.assertEqual(respuesta.status_code, 403, respuesta.data)
        self.assertFalse(otra_ruta.estudiantes_entregados.filter(pk=estudiante_ajeno.pk).exists())

    @patch('usuarios.face_recognition_service.procesar_identificacion_facial')
    def test_entrega_facial_persiste_el_mismo_estado(self, procesar):
        self.usar_vuelta()
        procesar.return_value = {
            'coincidencia': True,
            'estudiante_id': self.estudiante.id,
            'nombre_identificado': 'Apoderado QR',
        }
        self.client.force_authenticate(self.conductor_user)

        respuesta = self.client.post(
            '/api/rutas/escaneo-facial/',
            {'imagen': 'imagen-simulada', 'modo': 'entregar', 'confirmar': True},
            format='json',
        )

        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(respuesta.data['entrega']['estado'], 'entregado')
        self.assertTrue(self.ruta.estudiantes_entregados.filter(pk=self.estudiante.pk).exists())
        self.assertTrue(self.ruta.paradas_completadas.filter(pk=self.estudiante.pk).exists())
        self.assertEqual(self.estudiante.registros_entrega.get(ruta=self.ruta).metodo_validacion, 'facial')
        self.assertTrue(Notificacion.objects.filter(
            estudiante=self.estudiante, tipo='estudiante_llego'
        ).exists())

    def crear_hermano_a_bordo(self):
        hermano = Estudiante.objects.create(
            apoderado=self.apoderado, conductor=self.conductor, colegio=self.colegio,
            nombre='Beto', apellido='QR', rut='88.888.888-8', fecha_nacimiento=date(2016, 1, 1),
            curso='3 basico', direccion_principal='Otra Casa 456',
        )
        self.ruta.estudiantes.add(hermano)
        self.ruta.estudiantes_abordados.add(hermano)
        self.ruta.paradas_completadas.add(hermano)
        return hermano

    def entregar_con_rostro(self, estudiante_id):
        self.client.force_authenticate(self.conductor_user)
        return self.client.post(
            '/api/rutas/escaneo-facial/',
            {'imagen': 'imagen-simulada', 'modo': 'entregar', 'confirmar': True,
             'ruta_id': self.ruta.id, 'estudiante_id': estudiante_id},
            format='json',
        )

    @patch('usuarios.face_recognition_service.procesar_identificacion_facial')
    def test_entrega_facial_valida_el_rostro_del_estudiante_de_la_parada(self, procesar):
        self.usar_vuelta()
        hermano = self.crear_hermano_a_bordo()
        self.ruta.paradas_completadas.set([self.estudiante])  # El hermano es la parada actual.
        procesar.return_value = {
            'coincidencia': True, 'estudiante_id': hermano.id, 'tipo_identificado': 'ESTUDIANTE',
        }

        respuesta = self.entregar_con_rostro(hermano.id)

        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(respuesta.data['entrega']['tipo_receptor'], 'domicilio')
        self.assertTrue(self.ruta.estudiantes_entregados.filter(pk=hermano.pk).exists())
        self.assertFalse(self.ruta.estudiantes_entregados.filter(pk=self.estudiante.pk).exists())
        registro = hermano.registros_entrega.get(ruta=self.ruta)
        self.assertEqual(registro.metodo_validacion, 'facial')
        self.assertIsNone(registro.perfil_delegado)

    @patch('usuarios.face_recognition_service.procesar_identificacion_facial')
    def test_entrega_facial_rechaza_el_rostro_de_otro_estudiante(self, procesar):
        self.usar_vuelta()
        hermano = self.crear_hermano_a_bordo()
        procesar.return_value = {
            'coincidencia': True, 'estudiante_id': self.estudiante.id, 'tipo_identificado': 'ESTUDIANTE',
        }

        respuesta = self.entregar_con_rostro(hermano.id)

        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertFalse(respuesta.data['coincidencia'])
        self.assertFalse(self.ruta.estudiantes_entregados.exists())

    @patch('usuarios.face_recognition_service.procesar_identificacion_facial')
    def test_en_la_ida_no_se_entrega_con_rostro(self, procesar):
        procesar.return_value = {'coincidencia': True, 'estudiante_id': self.estudiante.id}

        respuesta = self.entregar_con_rostro(self.estudiante.id)

        self.assertEqual(respuesta.status_code, 400, respuesta.data)
        self.assertFalse(self.ruta.estudiantes_entregados.exists())

    @patch('usuarios.face_recognition_service.procesar_identificacion_facial')
    def test_entrega_facial_rechaza_estudiante_que_no_abordo(self, procesar):
        self.usar_vuelta()
        self.ruta.estudiantes_abordados.remove(self.estudiante)
        procesar.return_value = {
            'coincidencia': True,
            'estudiante_id': self.estudiante.id,
            'nombre_identificado': 'Apoderado QR',
        }
        self.client.force_authenticate(self.conductor_user)

        respuesta = self.client.post(
            '/api/rutas/escaneo-facial/',
            {'imagen': 'imagen-simulada', 'modo': 'entregar', 'confirmar': True},
            format='json',
        )

        self.assertEqual(respuesta.status_code, 400, respuesta.data)
        self.assertIn('no haya abordado', respuesta.data['message'])
        self.assertFalse(self.ruta.estudiantes_entregados.filter(pk=self.estudiante.pk).exists())

    def test_otro_rol_no_puede_modificar_notificacion_por_id(self):
        notificacion = Notificacion.objects.create(
            apoderado=self.apoderado, estudiante=self.estudiante,
            titulo='Privada', mensaje='Mensaje privado'
        )
        self.client.force_authenticate(self.conductor_user)
        marcar = self.client.post(f'/api/notificaciones/{notificacion.id}/marcar-leido/')
        eliminar = self.client.delete(f'/api/notificaciones/{notificacion.id}/eliminar/')
        self.assertEqual(marcar.status_code, 404)
        self.assertEqual(eliminar.status_code, 404)
        notificacion.refresh_from_db()
        self.assertFalse(notificacion.leido)
