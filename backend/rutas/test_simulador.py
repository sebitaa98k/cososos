from django.test import override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from rutas.auditoria import registrar_inicio
from rutas.serializers import RutaSerializer
from usuarios.models import Colegio, PerfilConductor, RecorridoRuta, Ruta, Usuario

EN_DEMOSTRACION = override_settings(MODO_DEMOSTRACION=True)


class BaseSimulador(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio Simulador')
        self.otro_colegio = Colegio.objects.create(nombre='Otro Simulador')
        self.admin = self.usuario('admin@example.com', 'admin_colegio', self.colegio)
        self.admin_otro = self.usuario('otro@example.com', 'admin_colegio', self.otro_colegio)
        conductor = self.usuario('conductor@example.com', 'conductor', self.colegio)
        self.conductor = conductor
        self.perfil = PerfilConductor.objects.create(usuario=conductor, rut='11111111-1', colegio=self.colegio)
        self.ruta = Ruta.objects.create(
            nombre='Ruta demo', colegio=self.colegio, sentido='hacia_colegio', conductor_perfil=self.perfil,
        )

    def usuario(self, email, rol, colegio):
        return Usuario.objects.create_user(username=email, email=email, password='Clave12345', rol=rol, colegio=colegio)

    def autenticar(self, usuario):
        token, _ = Token.objects.get_or_create(user=usuario)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def activar(self, activa=True, usuario=None):
        self.autenticar(usuario or self.admin)
        return self.client.post(f'/api/rutas-admin/{self.ruta.id}/simulacion/', {'activa': activa}, format='json')


class ActivacionSimuladorTests(BaseSimulador):
    @override_settings(MODO_DEMOSTRACION=False)
    def test_fuera_de_demostracion_no_existe(self):
        self.assertEqual(self.activar().status_code, 404)
        self.ruta.refresh_from_db()
        self.assertFalse(self.ruta.simulacion_activa)

    @EN_DEMOSTRACION
    def test_el_administrador_la_activa_y_desactiva(self):
        respuesta = self.activar()
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertTrue(respuesta.data['ruta']['simulacion_activa'])
        self.assertFalse(self.activar(False).data['ruta']['simulacion_activa'])

    @EN_DEMOSTRACION
    def test_otro_colegio_y_el_conductor_no_pueden(self):
        self.assertEqual(self.activar(usuario=self.admin_otro).status_code, 404)
        self.assertEqual(self.activar(usuario=self.conductor).status_code, 403)
        self.ruta.refresh_from_db()
        self.assertFalse(self.ruta.simulacion_activa)

    @EN_DEMOSTRACION
    def test_no_se_activa_en_una_ruta_finalizada(self):
        Ruta.objects.filter(pk=self.ruta.pk).update(estado='finalizada')
        self.assertEqual(self.activar().status_code, 409)

    @override_settings(MODO_DEMOSTRACION=False)
    def test_fuera_de_demostracion_la_app_no_ve_simulacion(self):
        Ruta.objects.filter(pk=self.ruta.pk).update(simulacion_activa=True)
        self.ruta.refresh_from_db()
        datos = RutaSerializer(self.ruta).data
        self.assertFalse(datos['simulacion_activa'])
        self.assertFalse(datos['modo_demostracion'])


@EN_DEMOSTRACION
class RecorridoSimuladoTests(BaseSimulador):
    def iniciar(self):
        self.ruta.estado = 'en_ruta'
        self.ruta.iniciada_en = timezone.now()
        self.ruta.save(update_fields=['estado', 'iniciada_en'])
        registrar_inicio(self.ruta)
        return RecorridoRuta.objects.get(ruta=self.ruta)

    def test_el_recorrido_queda_marcado_como_simulado(self):
        self.activar()
        self.ruta.refresh_from_db()
        self.assertTrue(self.iniciar().simulado)

    def test_activarla_con_el_recorrido_en_curso_lo_marca(self):
        recorrido = self.iniciar()
        self.assertFalse(recorrido.simulado)
        self.activar()
        recorrido.refresh_from_db()
        self.assertTrue(recorrido.simulado)

    def test_se_apaga_sola_al_finalizar(self):
        self.activar()
        self.ruta.refresh_from_db()
        self.iniciar()
        self.autenticar(self.conductor)
        respuesta = self.client.post('/api/rutas/finalizar/', {'ruta_id': self.ruta.id}, format='json')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.ruta.refresh_from_db()
        self.assertFalse(self.ruta.simulacion_activa)
        self.assertEqual(self.ruta.estado, 'finalizada')

    def test_reportes_lo_excluyen_por_defecto_y_auditoria_lo_marca(self):
        recorrido = self.iniciar()
        RecorridoRuta.objects.filter(pk=recorrido.pk).update(simulado=True, finalizado_en=timezone.now())
        self.autenticar(self.admin)

        por_defecto = self.client.get('/api/reportes/recorridos/').data
        self.assertEqual(por_defecto['resumen']['recorridos'], 0)
        self.assertFalse(por_defecto['incluye_simulados'])

        incluidos = self.client.get('/api/reportes/recorridos/', {'incluir_simulados': '1'}).data
        self.assertEqual(incluidos['resumen']['recorridos'], 1)

        auditoria = self.client.get('/api/auditoria/recorridos/').data
        self.assertTrue(auditoria['recorridos'][0]['simulado'])
