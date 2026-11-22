"""Papelera: "Mover al colegio" lo que quedó en una sede cerrada al bajar de Avanzado a Básico o Estándar."""
from rest_framework.test import APITestCase

from usuarios.models import Colegio, DelegadoSede, Estudiante, Furgon, Ruta, Usuario

# Se importa el módulo (no la clase) para que sus pruebas no se ejecuten dos veces.
from . import test_planes as base


class MoverAlColegioTests(APITestCase):
    # Colegio Avanzado con Sede Central (principal) y Sede Norte, que tiene un estudiante, un furgón,
    # una ruta y un inspector. Al bajar a Básico, la Sede Norte se cierra con todo.
    setUp = base.BajarDePlanTests.setUp
    _estudiante = base.BajarDePlanTests._estudiante
    _cambiar_plan = base.BajarDePlanTests._cambiar_plan

    def _bajar_a_basico(self):
        respuesta = self._cambiar_plan('basico')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)

    def _item(self, tipo, pk):
        grupos = self.client.get('/api/papelera/').data
        grupo = next(grupo for grupo in grupos if grupo['tipo'] == tipo)
        return next(item for item in grupo['items'] if item['id'] == pk)

    def _mover(self, tipo, pk):
        return self.client.post(f'/api/papelera/{tipo}/{pk}/mover-al-colegio/')

    def test_la_papelera_marca_lo_que_se_puede_mover(self):
        self._bajar_a_basico()
        for tipo, pk in (
            ('estudiante', self.hijo_norte.id), ('furgon', self.furgon_norte.id),
            ('ruta', self.ruta_norte.id), ('delegado', self.inspector_user.id),
        ):
            self.assertTrue(self._item(tipo, pk)['puede_mover'], tipo)

    def test_lo_desactivado_a_mano_en_la_sede_principal_no_se_mueve(self):
        self._bajar_a_basico()
        self.client.delete(f'/api/estudiantes/{self.hijo_central.id}/')
        self.assertFalse(Estudiante.todos.get(pk=self.hijo_central.pk).activo)

        self.assertFalse(self._item('estudiante', self.hijo_central.id)['puede_mover'])
        self.assertEqual(self._mover('estudiante', self.hijo_central.id).status_code, 409)

    def test_mueve_al_estudiante_a_la_sede_principal_sin_ruta(self):
        self._bajar_a_basico()

        respuesta = self._mover('estudiante', self.hijo_norte.id)

        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertIn('sin ruta', respuesta.data['message'])
        estudiante = Estudiante.objects.get(pk=self.hijo_norte.pk)
        self.assertEqual(estudiante.sede_id, self.principal.id)
        self.assertFalse(Ruta.estudiantes.through.objects.filter(estudiante_id=estudiante.id).exists())

    def test_mueve_el_furgon_a_la_sede_principal(self):
        self._bajar_a_basico()

        self.assertEqual(self._mover('furgon', self.furgon_norte.id).status_code, 200)

        furgon = Furgon.objects.get(pk=self.furgon_norte.pk)
        self.assertEqual(furgon.sede_id, self.principal.id)

    def test_la_ruta_vuelve_vacia_y_sin_el_furgon_si_sigue_desactivado(self):
        self._bajar_a_basico()

        respuesta = self._mover('ruta', self.ruta_norte.id)

        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        ruta = Ruta.objects.get(pk=self.ruta_norte.pk)
        self.assertEqual(ruta.sede_id, self.principal.id)
        # Se cuenta en la tabla intermedia: `ruta.estudiantes` solo muestra a los activos.
        self.assertFalse(Ruta.estudiantes.through.objects.filter(ruta_id=ruta.id).exists())
        self.assertIsNone(ruta.furgon_id)
        self.assertIn('sin furgón', respuesta.data['message'])
        # Su estudiante no volvió solo: sigue en la papelera.
        self.assertFalse(Estudiante.todos.get(pk=self.hijo_norte.pk).activo)

    def test_la_ruta_conserva_su_furgon_si_ya_se_movio(self):
        self._bajar_a_basico()
        self._mover('furgon', self.furgon_norte.id)

        self.assertEqual(self._mover('ruta', self.ruta_norte.id).status_code, 200)

        self.assertEqual(Ruta.objects.get(pk=self.ruta_norte.pk).furgon_id, self.furgon_norte.id)

    def test_mueve_al_inspector_a_la_sede_principal(self):
        self._bajar_a_basico()

        self.assertEqual(self._mover('delegado', self.inspector_user.id).status_code, 200)

        self.inspector_user.refresh_from_db()
        self.assertTrue(self.inspector_user.is_active)
        self.assertEqual(DelegadoSede.objects.get(delegado__usuario=self.inspector_user).sede_id, self.principal.id)

    def test_reactivar_no_sirve_para_lo_de_una_sede_cerrada(self):
        self._bajar_a_basico()

        respuesta = self.client.post(f'/api/papelera/delegado/{self.inspector_user.id}/reactivar/')

        self.assertEqual(respuesta.status_code, 409, respuesta.data)
        self.assertIn('Mover al colegio', respuesta.data['message'])
        self.inspector_user.refresh_from_db()
        self.assertFalse(self.inspector_user.is_active)

    def test_estudiante_con_apoderado_desactivado_no_se_mueve(self):
        self._bajar_a_basico()
        Usuario.objects.filter(pk=self.apoderado.usuario_id).update(is_active=False)

        respuesta = self._mover('estudiante', self.hijo_norte.id)

        self.assertEqual(respuesta.status_code, 409, respuesta.data)
        self.assertIn('apoderado', respuesta.data['message'])

    def test_con_el_colegio_desactivado_todo_espera_en_la_papelera(self):
        self._bajar_a_basico()
        Colegio.objects.filter(pk=self.colegio.pk).update(activo=False)

        respuesta = self._mover('furgon', self.furgon_norte.id)

        self.assertEqual(respuesta.status_code, 409, respuesta.data)
        self.assertIn('Primero reactiva el colegio', respuesta.data['message'])

    def test_si_vuelve_a_avanzado_ya_no_se_mueve_sino_que_se_reactiva(self):
        self._bajar_a_basico()
        self.assertEqual(self._cambiar_plan('avanzado').status_code, 200)

        self.assertFalse(self._item('estudiante', self.hijo_norte.id)['puede_mover'])
        self.assertEqual(self._mover('estudiante', self.hijo_norte.id).status_code, 409)

    def test_el_admin_de_otro_colegio_no_puede_moverlo(self):
        self._bajar_a_basico()
        otro = Colegio.objects.create(nombre='Otro Colegio', rbd='9999', email_contacto='o@example.com')
        admin_otro = base._usuario('admin-otro@example.com', 'admin_colegio', otro)
        self.client.force_authenticate(admin_otro)

        self.assertEqual(self._mover('estudiante', self.hijo_norte.id).status_code, 404)
        self.assertFalse(Estudiante.todos.get(pk=self.hijo_norte.pk).activo)

    def test_el_admin_del_colegio_mueve_lo_suyo(self):
        self._bajar_a_basico()
        admin = base._usuario('admin-multi@example.com', 'admin_colegio', self.colegio)
        self.client.force_authenticate(admin)

        self.assertEqual(self._mover('furgon', self.furgon_norte.id).status_code, 200)
