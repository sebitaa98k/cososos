"""Planes de los colegios: sede principal automática, colegios multisede y cambio de plan."""
from datetime import date

from rest_framework.test import APITestCase

from usuarios.models import (
    Colegio, DelegadoSede, Estudiante, Furgon, PerfilApoderado, PerfilConductor, PerfilDelegado, Ruta, Sede, Usuario,
)
from usuarios.terminos import VERSION_VIGENTE

UBICACION = {
    'direccion': 'Calle 1', 'comuna': 'Santiago', 'region': 'Región Metropolitana de Santiago',
    'latitud': '-33.450000', 'longitud': '-70.660000', 'telefono': '+56222222222',
}


def _usuario(email, rol, colegio=None):
    return Usuario.objects.create_user(
        username=email, email=email, password='Password123!', rol=rol, colegio=colegio,
        first_name=email.split('@')[0], terminos_version_aceptada=VERSION_VIGENTE,
    )


class CrearColegioConSedePrincipalTests(APITestCase):
    def setUp(self):
        self.plataforma = _usuario('plataforma@example.com', 'admin_plataforma')
        self.client.force_authenticate(self.plataforma)

    def _crear(self, plan, rbd):
        respuesta = self.client.post('/api/colegios/', {
            'nombre': f'Colegio {rbd}', 'rbd': rbd, 'email_contacto': 'c@example.com', 'plan': plan, **UBICACION,
        }, format='json')
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        return Colegio.objects.get(pk=respuesta.data['id']), respuesta.data

    def test_basico_crea_su_sede_principal_oculta_con_los_datos_del_colegio(self):
        colegio, datos = self._crear('basico', '1001')
        self.assertFalse(datos['es_multisede'])
        self.assertEqual(datos['total_sedes'], 0)
        principal = Sede.objects.get(colegio=colegio)
        self.assertTrue(principal.es_principal)
        self.assertEqual(principal.direccion, 'Calle 1')
        self.assertEqual(str(principal.latitud), '-33.450000')
        self.assertEqual(principal.telefono, '+56222222222')

        sedes = self.client.get(f'/api/colegios/{colegio.id}/sedes/').data
        self.assertEqual(len(sedes), 1)
        self.assertTrue(sedes[0]['oculta'])

    def test_basico_y_estandar_no_admiten_mas_sedes(self):
        for plan, rbd in (('basico', '1002'), ('estandar', '1003')):
            colegio, _ = self._crear(plan, rbd)
            respuesta = self.client.post(f'/api/colegios/{colegio.id}/sedes/', {'nombre': 'Otra', **UBICACION}, format='json')
            self.assertEqual(respuesta.status_code, 400, respuesta.data)
            self.assertEqual(colegio.sedes.count(), 1)

    def test_avanzado_muestra_la_sede_principal_y_admite_mas_sedes(self):
        colegio, datos = self._crear('avanzado', '1004')
        self.assertTrue(datos['es_multisede'])
        self.assertEqual(datos['total_sedes'], 1)
        sedes = self.client.get(f'/api/colegios/{colegio.id}/sedes/').data
        self.assertFalse(sedes[0]['oculta'])
        self.assertTrue(sedes[0]['es_principal'])
        respuesta = self.client.post(
            f'/api/colegios/{colegio.id}/sedes/', {**UBICACION, 'nombre': 'Sede Norte', 'telefono': '+56233334444'}, format='json',
        )
        self.assertEqual(respuesta.status_code, 201, respuesta.data)

    def test_editar_el_colegio_actualiza_su_sede_principal(self):
        for plan, rbd in (('basico', '1005'), ('avanzado', '1006')):
            colegio, _ = self._crear(plan, rbd)
            respuesta = self.client.patch(f'/api/colegios/{colegio.id}/', {
                'direccion': 'Nueva 200', 'latitud': '-33.400000', 'longitud': '-70.600000', 'telefono': '+56999999999',
            }, format='json')
            self.assertEqual(respuesta.status_code, 200, respuesta.data)
            principal = colegio.sede_principal()
            self.assertEqual(principal.direccion, 'Nueva 200')
            self.assertEqual(str(principal.latitud), '-33.400000')
            self.assertEqual(principal.telefono, '+56999999999')

    def test_la_ubicacion_de_la_sede_principal_se_cambia_desde_el_colegio(self):
        colegio, _ = self._crear('avanzado', '1007')
        principal = colegio.sede_principal()
        respuesta = self.client.patch(f'/api/sedes/{principal.id}/', {'nombre': 'Casa Central', 'direccion': 'Otra 1'}, format='json')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        principal.refresh_from_db()
        self.assertEqual(principal.nombre, 'Casa Central')
        self.assertEqual(principal.direccion, 'Calle 1')

    def test_la_sede_principal_no_se_desactiva_sola(self):
        colegio, _ = self._crear('avanzado', '1008')
        respuesta = self.client.delete(f'/api/sedes/{colegio.sede_principal().id}/')
        self.assertEqual(respuesta.status_code, 409, respuesta.data)

    def test_un_colegio_vacio_se_desactiva_y_se_reactiva_con_su_sede_principal(self):
        colegio, _ = self._crear('basico', '1009')
        self.assertEqual(self.client.delete(f'/api/colegios/{colegio.id}/').status_code, 200)
        self.assertFalse(colegio.sede_principal().activa)
        respuesta = self.client.post(f'/api/papelera/colegio/{colegio.id}/reactivar/')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertTrue(colegio.sede_principal().activa)


class RegistrosEnColegioDeUnaSedeTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio Básico', **UBICACION)
        self.admin = _usuario('admin@example.com', 'admin_colegio', self.colegio)
        self.client.force_authenticate(self.admin)

    def test_el_furgon_queda_en_la_sede_principal_sin_elegirla(self):
        respuesta = self.client.post('/api/furgones/', {
            'patente': 'BASI01', 'marca_modelo': 'Van', 'capacidad': 10, 'colegio': self.colegio.id,
        }, format='json')
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertEqual(respuesta.data['sede_nombre'], '')
        furgon = Furgon.objects.get(patente='BASI01')
        self.assertEqual(furgon.sede, self.colegio.sede_principal())

    def test_el_inspector_queda_en_la_sede_principal_sin_elegirla(self):
        respuesta = self.client.post('/api/delegados/', {
            'nombre': 'Ines', 'apellido': 'Pector', 'email': 'ines@example.com',
            'rut': '12345678-5', 'telefono': '+56911111111', 'tipo_delegado': 'sede',
        }, format='json')
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        relacion = DelegadoSede.objects.get(delegado__usuario__email='ines@example.com')
        self.assertEqual(relacion.sede, self.colegio.sede_principal())


class BajarDePlanTests(APITestCase):
    def setUp(self):
        self.plataforma = _usuario('plataforma@example.com', 'admin_plataforma')
        self.colegio = Colegio.objects.create(
            nombre='Colegio Multi', rbd='2001', email_contacto='m@example.com', plan=Colegio.PLAN_AVANZADO, **UBICACION,
        )
        self.principal = Sede.objects.create(colegio=self.colegio, nombre='Sede Central', es_principal=True, **UBICACION)
        self.norte = Sede.objects.create(colegio=self.colegio, nombre='Sede Norte', **UBICACION)

        apoderado_user = _usuario('apo@example.com', 'apoderado', self.colegio)
        self.apoderado = PerfilApoderado.objects.create(usuario=apoderado_user, colegio=self.colegio, rut='22222222-2')
        conductor_user = _usuario('cond@example.com', 'conductor', self.colegio)
        conductor = PerfilConductor.objects.create(usuario=conductor_user, colegio=self.colegio, rut='11111111-1')

        # Un hermano en cada sede: solo se desactiva el de la sede que se cierra.
        self.hijo_central = self._estudiante('Ana', '30000001-0', self.principal)
        self.hijo_norte = self._estudiante('Beto', '30000002-9', self.norte)
        self.furgon_norte = Furgon.objects.create(colegio=self.colegio, sede=self.norte, patente='NORT01', marca_modelo='Van')
        self.ruta_norte = Ruta.objects.create(
            nombre='Ida Norte', colegio=self.colegio, sede=self.norte, conductor_perfil=conductor, furgon=self.furgon_norte,
        )
        self.ruta_norte.estudiantes.add(self.hijo_norte)

        inspector_user = _usuario('insp@example.com', 'delegado', self.colegio)
        inspector = PerfilDelegado.objects.create(
            usuario=inspector_user, colegio=self.colegio, rut='33333333-3', tipo_delegado='inspector',
        )
        DelegadoSede.objects.create(sede=self.norte, delegado=inspector)
        self.inspector_user = inspector_user
        self.client.force_authenticate(self.plataforma)

    def _estudiante(self, nombre, rut, sede):
        return Estudiante.objects.create(
            apoderado=self.apoderado, colegio=self.colegio, sede=sede, nombre=nombre, apellido='Test',
            rut=rut, fecha_nacimiento=date(2015, 1, 1), curso='5', direccion_principal='Calle 1',
        )

    def _cambiar_plan(self, plan):
        return self.client.patch(f'/api/colegios/{self.colegio.id}/', {'plan': plan}, format='json')

    def test_se_mantiene_la_principal_y_las_demas_se_desactivan_con_todo(self):
        respuesta = self._cambiar_plan('basico')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertIn('Sede Norte', respuesta.data['message'])

        self.colegio.refresh_from_db()
        self.assertEqual(self.colegio.plan, 'basico')
        self.assertTrue(Sede.objects.get(pk=self.principal.pk).activa)
        self.assertFalse(Sede.objects.get(pk=self.norte.pk).activa)
        self.assertFalse(Estudiante.todos.get(pk=self.hijo_norte.pk).activo)
        self.assertFalse(Furgon.todos.get(pk=self.furgon_norte.pk).activo)
        self.assertFalse(Ruta.todos.get(pk=self.ruta_norte.pk).activo)
        self.inspector_user.refresh_from_db()
        self.assertFalse(self.inspector_user.is_active)

        # El apoderado y su hijo de la sede principal siguen activos.
        self.assertTrue(Estudiante.objects.filter(pk=self.hijo_central.pk).exists())
        self.assertTrue(Usuario.objects.get(pk=self.apoderado.usuario_id).is_active)

    def test_no_se_baja_de_plan_con_un_recorrido_en_curso(self):
        Ruta.objects.filter(pk=self.ruta_norte.pk).update(estado='en_ruta')
        respuesta = self._cambiar_plan('estandar')
        self.assertEqual(respuesta.status_code, 400, respuesta.data)
        self.assertIn('recorridos en curso', str(respuesta.data['plan']))
        self.colegio.refresh_from_db()
        self.assertEqual(self.colegio.plan, 'avanzado')
        self.assertTrue(Sede.objects.get(pk=self.norte.pk).activa)
        self.assertTrue(Estudiante.objects.filter(pk=self.hijo_norte.pk).exists())

    def test_las_sedes_desactivadas_no_se_reactivan_sin_volver_a_avanzado(self):
        self._cambiar_plan('basico')
        respuesta = self.client.post(f'/api/papelera/sede/{self.norte.id}/reactivar/')
        self.assertEqual(respuesta.status_code, 409, respuesta.data)

        self.assertEqual(self._cambiar_plan('avanzado').status_code, 200)
        respuesta = self.client.post(f'/api/papelera/sede/{self.norte.id}/reactivar/')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)

    def test_el_admin_del_colegio_no_cambia_el_plan(self):
        admin = _usuario('admin@example.com', 'admin_colegio', self.colegio)
        self.client.force_authenticate(admin)
        self._cambiar_plan('basico')
        self.colegio.refresh_from_db()
        self.assertEqual(self.colegio.plan, 'avanzado')
