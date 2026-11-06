from datetime import date

from rest_framework.test import APITestCase

from usuarios.models import (
    Colegio,
    DelegadoSede,
    Estudiante,
    PerfilApoderado,
    PerfilDelegado,
    PersonaAutorizada,
    Sede,
    Usuario,
)


class ListaDelegadosAdminTests(APITestCase):
    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio A')
        self.otro_colegio = Colegio.objects.create(nombre='Colegio B')
        self.sede = Sede.objects.create(colegio=self.colegio, nombre='Sede A')
        admin = self._usuario('admin@example.com', 'admin_colegio', self.colegio)
        apoderado_user = self._usuario('apoderado@example.com', 'apoderado', self.colegio)
        self.apoderado = PerfilApoderado.objects.create(
            usuario=apoderado_user, colegio=self.colegio, rut='22.222.222-2',
        )
        self.seba = self._estudiante('Seba', '33.333.333-3')
        self.jaime = self._estudiante('Jaime', '44.444.444-4')

        self.natalia_user = self._usuario('natalia@example.com', 'delegado', self.colegio, 'Natalia')
        self.natalia = PerfilDelegado.objects.create(
            usuario=self.natalia_user, colegio=self.colegio, rut='15603923-3', tipo_delegado='inspector',
        )
        DelegadoSede.objects.create(delegado=self.natalia, sede=self.sede)

        # Como en el registro real: sin colegio y sin vínculo directo a la autorización.
        self.felipe_user = self._usuario('felipe@example.com', 'delegado', None, 'Felipe')
        PerfilDelegado.objects.create(usuario=self.felipe_user, rut='21900121-1', tipo_delegado='autorizado')
        self.autorizacion = PersonaAutorizada.objects.create(
            estudiante=self.seba, apoderado=self.apoderado, colegio=self.colegio,
            nombre='Felipe', rut='21900121-1',
        )
        self.client.force_authenticate(admin)

    def _usuario(self, email, rol, colegio, nombre=''):
        return Usuario.objects.create_user(
            username=email, email=email, password='Password123!', rol=rol, colegio=colegio, first_name=nombre,
        )

    def _estudiante(self, nombre, rut):
        return Estudiante.objects.create(
            apoderado=self.apoderado, colegio=self.colegio, sede=self.sede, nombre=nombre, apellido='Test',
            rut=rut, fecha_nacimiento=date(2015, 1, 1), curso='5 basico', direccion_principal='Calle 1',
        )

    def _lista(self):
        respuesta = self.client.get('/api/delegados/')
        self.assertEqual(respuesta.status_code, 200)
        return {item['id']: item for item in respuesta.data}

    def test_lista_ambos_tipos_con_sus_estudiantes(self):
        lista = self._lista()
        natalia = lista[self.natalia_user.id]
        felipe = lista[self.felipe_user.id]
        self.assertEqual(natalia['tipo_delegado'], 'inspector')
        self.assertEqual({e['id'] for e in natalia['estudiantes']}, {self.seba.id, self.jaime.id})
        self.assertEqual(felipe['tipo_delegado'], 'autorizado')
        self.assertEqual([e['id'] for e in felipe['estudiantes']], [self.seba.id])

    def test_persona_autorizada_de_otro_colegio_no_aparece(self):
        self.autorizacion.colegio = self.otro_colegio
        self.autorizacion.save(update_fields=['colegio'])
        self.assertNotIn(self.felipe_user.id, self._lista())

    def test_desvincular_quita_la_autorizacion_de_esa_persona(self):
        respuesta = self.client.post(
            '/api/delegados/desvincular-estudiante/',
            {'estudiante_id': self.seba.id, 'delegado_id': self.felipe_user.id}, format='json',
        )
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertFalse(PersonaAutorizada.objects.exists())

    def test_inspector_no_se_desvincula_por_estudiante(self):
        respuesta = self.client.post(
            '/api/delegados/desvincular-estudiante/',
            {'estudiante_id': self.seba.id, 'delegado_id': self.natalia_user.id}, format='json',
        )
        self.assertEqual(respuesta.status_code, 400)
