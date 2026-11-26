from datetime import date, datetime, time, timedelta

from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from rutas.auditoria import registrar_evento, registrar_fin, registrar_inicio, registrar_salida_vuelta
from usuarios.inasistencias import ZONA_CHILE
from usuarios.models import Colegio, Estudiante, EventoRecorrido, PerfilApoderado, RecorridoRuta, Ruta, Usuario
from usuarios.terminos import VERSION_VIGENTE


class ReporteRecorridosTests(APITestCase):
    url = '/api/reportes/recorridos/'

    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio Reportes')
        self.otro_colegio = Colegio.objects.create(nombre='Otro Reportes')
        self.admin = self.crear_admin('admin-a@example.com', 'admin_colegio', self.colegio)
        self.plataforma = self.crear_admin('plataforma@example.com', 'admin_plataforma', None)
        usuario = Usuario.objects.create_user(
            username='familia@example.com', email='familia@example.com', password='Clave12345',
            rol='apoderado', colegio=self.colegio,
        )
        perfil = PerfilApoderado.objects.create(usuario=usuario, rut='44444444-4', colegio=self.colegio)
        self.ana = self.crear_alumno(perfil, 'Ana', '55555555-5')
        self.luis = self.crear_alumno(perfil, 'Luis', '66666666-6')

    def crear_alumno(self, perfil, nombre, rut):
        estudiante = Estudiante.objects.create(
            apoderado=perfil, colegio=self.colegio, nombre=nombre, apellido='Paz', rut=rut,
            fecha_nacimiento=date(2015, 1, 1), curso='5A', direccion_principal='Calle 1',
        )
        return {'id': estudiante.id, 'nombre': f'{nombre} Paz'}

    def crear_admin(self, email, rol, colegio):
        return Usuario.objects.create_user(username=email, email=email, password='Clave12345', rol=rol, colegio=colegio)

    def autenticar(self, usuario):
        token, _ = Token.objects.get_or_create(user=usuario)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def recorrido(self, colegio=None, terminado=True, atraso=0, alumnos=None, nombre='Ruta 1', conductor='Pedro'):
        ahora = timezone.now()
        return RecorridoRuta.objects.create(
            colegio=colegio or self.colegio, nombre_ruta=nombre, conductor_nombre=conductor,
            estudiantes=alumnos if alumnos is not None else [self.ana, self.luis],
            minutos_atraso=atraso, iniciado_en=ahora, finalizado_en=ahora if terminado else None,
        )

    def evento(self, recorrido, tipo, alumno=None):
        return EventoRecorrido.objects.create(
            recorrido=recorrido, tipo=tipo,
            estudiante_id=alumno['id'] if alumno else None,
            estudiante_nombre=alumno['nombre'] if alumno else '',
        )

    def obtener(self, usuario=None, **parametros):
        self.autenticar(usuario or self.admin)
        respuesta = self.client.get(self.url, parametros)
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        return respuesta.data

    def test_resume_asistencia_entregas_y_emergencias(self):
        recorrido = self.recorrido()
        self.evento(recorrido, 'abordaje', self.ana)
        self.evento(recorrido, 'entrega', self.ana)
        self.evento(recorrido, 'ausente', self.luis)
        self.evento(recorrido, 'emergencia')

        resumen = self.obtener()['resumen']

        self.assertEqual(resumen['recorridos'], 1)
        self.assertEqual(resumen['viajes'], 1)
        self.assertEqual(resumen['entregados'], 1)
        self.assertEqual(resumen['no_subio'], 1)
        self.assertEqual(resumen['emergencias'], 1)

    def test_correccion_cuenta_una_sola_vez_con_el_estado_final(self):
        recorrido = self.recorrido(alumnos=[self.ana])
        self.evento(recorrido, 'abordaje', self.ana)
        self.evento(recorrido, 'ausente', self.ana)

        resumen = self.obtener()['resumen']

        self.assertEqual(resumen['viajes'], 0)
        self.assertEqual(resumen['no_subio'], 1)

    def test_reincorporado_y_entregado_no_cuenta_como_no_recibido(self):
        recorrido = self.recorrido(alumnos=[self.ana])
        for tipo in ('abordaje', 'no_recibido', 'reincorporado', 'entrega'):
            self.evento(recorrido, tipo, self.ana)

        resumen = self.obtener()['resumen']

        self.assertEqual(resumen['no_recibidos'], 0)
        self.assertEqual(resumen['entregados'], 1)
        self.assertEqual(resumen['viajes'], 1)

    def test_devuelto_al_colegio_cuenta_como_no_recibido(self):
        recorrido = self.recorrido(alumnos=[self.ana])
        for tipo in ('abordaje', 'no_recibido', 'entrega'):
            self.evento(recorrido, tipo, self.ana)

        resumen = self.obtener()['resumen']

        self.assertEqual(resumen['no_recibidos'], 1)
        self.assertEqual(resumen['entregados'], 0)
        self.assertEqual(resumen['viajes'], 1)

        self.autenticar(self.admin)
        alumno = self.client.get('/api/auditoria/recorridos/').data['recorridos'][0]['alumnos'][0]
        self.assertEqual(alumno['estado'], 'no_recibido')
        self.assertEqual(alumno['estado_nombre'], 'No se recibió: volvió al colegio')
        self.assertIsNotNone(alumno['entrega'])

    def test_estudiante_sin_resultado_queda_en_sin_registro(self):
        self.recorrido(alumnos=[self.ana])

        fila = self.obtener()['por_estudiante'][0]

        self.assertEqual(fila['recorridos'], 1)
        self.assertEqual(fila['sin_registro'], 1)

    def test_excluye_recorridos_sin_terminar(self):
        self.recorrido(terminado=False)
        self.assertEqual(self.obtener()['resumen']['recorridos'], 0)

    def test_puntualidad_usa_tolerancia_y_omite_rutas_sin_horario(self):
        self.recorrido(atraso=10)
        self.recorrido(atraso=11)
        self.recorrido(atraso=None)

        resumen = self.obtener()['resumen']

        self.assertEqual(resumen['recorridos'], 3)
        self.assertEqual(resumen['con_horario'], 2)
        self.assertEqual(resumen['porcentaje_puntualidad'], 50)
        self.assertEqual(resumen['atraso_promedio_minutos'], 10.5)

    def test_sin_horarios_no_informa_puntualidad(self):
        self.recorrido(atraso=None)
        self.assertIsNone(self.obtener()['resumen']['porcentaje_puntualidad'])

    def test_agrupa_por_ruta_conductor_y_estudiante(self):
        primero = self.recorrido(nombre='Ruta A', conductor='Pedro', alumnos=[self.ana])
        self.evento(primero, 'abordaje', self.ana)
        segundo = self.recorrido(nombre='Ruta B', conductor='Pedro', alumnos=[self.ana])
        self.evento(segundo, 'ausente', self.ana)

        datos = self.obtener()

        self.assertEqual([fila['nombre'] for fila in datos['por_ruta']], ['Ruta A', 'Ruta B'])
        self.assertEqual(len(datos['por_conductor']), 1)
        self.assertEqual(datos['por_conductor'][0]['recorridos'], 2)
        estudiante = datos['por_estudiante'][0]
        self.assertEqual(estudiante['nombre'], 'Ana Paz')
        self.assertEqual(estudiante['recorridos'], 2)
        self.assertEqual(estudiante['viajes'], 1)
        self.assertEqual(estudiante['no_subio'], 1)
        self.assertNotIn('rut', estudiante)

    def test_filtra_por_fechas(self):
        antiguo = self.recorrido()
        RecorridoRuta.objects.filter(pk=antiguo.pk).update(creado_en=timezone.now() - timedelta(days=60))
        self.recorrido()

        self.assertEqual(self.obtener()['resumen']['recorridos'], 1)
        hace_mucho = (timezone.now() - timedelta(days=90)).date().isoformat()
        self.assertEqual(self.obtener(desde=hace_mucho)['resumen']['recorridos'], 2)

    def test_fechas_invalidas(self):
        self.autenticar(self.admin)
        self.assertEqual(self.client.get(self.url, {'desde': 'ayer'}).status_code, 400)
        self.assertEqual(
            self.client.get(self.url, {'desde': '2026-11-10', 'hasta': '2026-11-01'}).status_code, 400,
        )

    def test_admin_colegio_solo_ve_su_colegio(self):
        self.recorrido()
        self.recorrido(colegio=self.otro_colegio)

        datos = self.obtener()

        self.assertEqual(datos['resumen']['recorridos'], 1)
        self.assertEqual(datos['colegio_nombre'], 'Colegio Reportes')

    def test_plataforma_ve_todos_o_el_seleccionado(self):
        self.recorrido()
        self.recorrido(colegio=self.otro_colegio)

        todos = self.obtener(self.plataforma)
        self.assertEqual(todos['resumen']['recorridos'], 2)
        self.assertEqual(todos['colegio_nombre'], 'Todos los colegios')

        uno = self.obtener(self.plataforma, colegio_id=self.otro_colegio.id)
        self.assertEqual(uno['resumen']['recorridos'], 1)
        self.assertEqual(uno['colegio_nombre'], 'Otro Reportes')

    def test_solo_administradores(self):
        usuario = Usuario.objects.create_user(
            username='apo@example.com', email='apo@example.com', password='Clave12345',
            rol='apoderado', colegio=self.colegio, terminos_version_aceptada=VERSION_VIGENTE,
        )
        PerfilApoderado.objects.create(usuario=usuario, rut='11111111-1', colegio=self.colegio)
        self.autenticar(usuario)
        self.assertEqual(self.client.get(self.url).status_code, 403)


class PuntualidadPorSentidoTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio Horarios')

    def ruta(self, sentido):
        return Ruta.objects.create(
            nombre=f'Ruta {sentido}', colegio=self.colegio, sentido=sentido, estado='en_ruta',
            hora_programada=time(8, 0), iniciada_en=datetime(2026, 11, 10, 6, 0, tzinfo=ZONA_CHILE),
        )

    def test_ida_mide_la_llegada_con_el_ultimo_qr(self):
        ruta = self.ruta('hacia_colegio')
        registrar_inicio(ruta)
        recorrido = RecorridoRuta.objects.get(ruta=ruta)
        self.assertIsNone(recorrido.minutos_atraso)

        evento = registrar_evento(ruta, 'entrega')
        EventoRecorrido.objects.filter(pk=evento.pk).update(
            creado_en=datetime(2026, 11, 10, 8, 20, tzinfo=ZONA_CHILE),
        )
        registrar_fin(ruta, set())

        recorrido.refresh_from_db()
        self.assertEqual(recorrido.minutos_atraso, 20)

    def test_ida_sin_entregas_no_tiene_llegada(self):
        ruta = self.ruta('hacia_colegio')
        registrar_inicio(ruta)
        registrar_fin(ruta, set())
        self.assertIsNone(RecorridoRuta.objects.get(ruta=ruta).minutos_atraso)

    def test_vuelta_mide_la_salida_al_iniciar_reparto(self):
        ruta = self.ruta('desde_colegio')
        registrar_inicio(ruta)
        self.assertIsNone(RecorridoRuta.objects.get(ruta=ruta).minutos_atraso)

        ruta.reparto_iniciado_en = datetime(2026, 11, 10, 8, 15, tzinfo=ZONA_CHILE)
        registrar_salida_vuelta(ruta)
        registrar_fin(ruta, set())

        self.assertEqual(RecorridoRuta.objects.get(ruta=ruta).minutos_atraso, 15)
