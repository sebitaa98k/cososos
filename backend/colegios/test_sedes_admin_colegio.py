"""Sedes: la plataforma las crea y desactiva; el colegio solo cambia el teléfono de las suyas."""
from rest_framework.test import APITestCase

from usuarios.models import Colegio, Sede
from usuarios.planes import asegurar_sede_principal

# Se importa el módulo (no la clase) para que sus pruebas no se ejecuten dos veces.
from . import test_planes as base


class SedesDelAdminDeColegioTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(
            nombre='Colegio Multi', rbd='2001', plan=Colegio.PLAN_AVANZADO, **base.UBICACION,
        )
        asegurar_sede_principal(self.colegio)
        self.principal = self.colegio.sede_principal()
        self.norte = Sede.objects.create(
            colegio=self.colegio, nombre='Sede Norte', **{**base.UBICACION, 'direccion': 'Norte 1', 'telefono': '111'},
        )
        self.admin = base._usuario('admin@multi.cl', 'admin_colegio', self.colegio)
        self.plataforma = base._usuario('plataforma@example.com', 'admin_plataforma')
        self.client.force_authenticate(self.admin)

    def test_ve_sus_sedes(self):
        respuesta = self.client.get(f'/api/colegios/{self.colegio.id}/sedes/')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual([sede['nombre'] for sede in respuesta.data][1:], ['Sede Norte'])

    def test_no_crea_sedes(self):
        respuesta = self.client.post(
            f'/api/colegios/{self.colegio.id}/sedes/', {'nombre': 'Sede Sur', **base.UBICACION}, format='json',
        )
        self.assertEqual(respuesta.status_code, 403)
        self.assertFalse(Sede.objects.filter(nombre='Sede Sur').exists())

    def test_no_desactiva_sedes(self):
        respuesta = self.client.delete(f'/api/sedes/{self.norte.id}/')
        self.assertEqual(respuesta.status_code, 403)
        self.assertIn('administrador de la plataforma', respuesta.data['message'])
        self.norte.refresh_from_db()
        self.assertTrue(self.norte.activa)

    def test_solo_cambia_el_telefono(self):
        respuesta = self.client.patch(f'/api/sedes/{self.norte.id}/', {
            'telefono': '+56911112222', 'nombre': 'Otro nombre', 'direccion': 'Otra 9',
        }, format='json')
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.norte.refresh_from_db()
        self.assertEqual(self.norte.telefono, '+56911112222')
        self.assertEqual(self.norte.nombre, 'Sede Norte')
        self.assertEqual(self.norte.direccion, 'Norte 1')

    def test_la_principal_se_edita_desde_el_colegio(self):
        respuesta = self.client.patch(f'/api/sedes/{self.principal.id}/', {'telefono': '999'}, format='json')
        self.assertEqual(respuesta.status_code, 403)
        self.assertIn('datos de contacto', respuesta.data['message'])

    def test_no_toca_las_sedes_de_otro_colegio(self):
        otro = Colegio.objects.create(nombre='Otro', rbd='2002', plan=Colegio.PLAN_AVANZADO, **base.UBICACION)
        ajena = Sede.objects.create(colegio=otro, nombre='Ajena')
        respuesta = self.client.patch(f'/api/sedes/{ajena.id}/', {'telefono': '1'}, format='json')
        self.assertIn(respuesta.status_code, (403, 404))

    def test_no_reactiva_sedes_desde_la_papelera(self):
        Sede.objects.filter(pk=self.norte.pk).update(activa=False)
        grupos = {grupo['tipo'] for grupo in self.client.get('/api/papelera/').data}
        self.assertNotIn('sede', grupos)
        self.assertEqual(self.client.post(f'/api/papelera/sede/{self.norte.id}/reactivar/').status_code, 404)

    def test_no_repite_el_telefono_de_otra_sede(self):
        respuesta = self.client.patch(f'/api/sedes/{self.norte.id}/', {'telefono': base.UBICACION['telefono']}, format='json')
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn('telefono', respuesta.data)

    def test_la_plataforma_crea_edita_y_desactiva(self):
        self.client.force_authenticate(self.plataforma)
        creada = self.client.post(
            f'/api/colegios/{self.colegio.id}/sedes/',
            {**base.UBICACION, 'nombre': 'Sede Sur', 'telefono': '+56255556666'}, format='json',
        )
        self.assertEqual(creada.status_code, 201, creada.data)
        editada = self.client.patch(f'/api/sedes/{creada.data["id"]}/', {'nombre': 'Sede Sur 2'}, format='json')
        self.assertEqual(editada.data['nombre'], 'Sede Sur 2')
        self.assertEqual(self.client.delete(f'/api/sedes/{creada.data["id"]}/').status_code, 200)
