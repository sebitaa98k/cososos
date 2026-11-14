from datetime import date, datetime, time, timezone as dt_timezone
from unittest.mock import patch

from rest_framework.test import APITestCase

from usuarios.pruebas import asignar_sede
from usuarios.models import (
    Colegio,
    Estudiante,
    Furgon,
    PerfilApoderado,
    PerfilConductor,
    PerfilDelegado,
    RecorridoRuta,
    Ruta,
    Usuario,
)

from .abordaje import registrar_abordaje, registrar_entrega
from .auditoria import minutos_de_atraso


def _usuario(email, rol, colegio, nombre=''):
    return Usuario.objects.create_user(
        username=email, email=email, password='Password123!', rol=rol, colegio=colegio, first_name=nombre,
    )


class AuditoriaRecorridosTests(APITestCase):
    def setUp(self):
        self.colegio = self._colegio('Colegio A')
        self.admin = _usuario('admin-a@example.com', 'admin_colegio', self.colegio)
        self.conductor_user = _usuario('conductor-a@example.com', 'conductor', self.colegio, 'Carlos')
        self.conductor = PerfilConductor.objects.create(
            usuario=self.conductor_user, colegio=self.colegio, rut='11.111.111-1',
        )
        self.apoderado = PerfilApoderado.objects.create(
            usuario=_usuario('apoderado-a@example.com', 'apoderado', self.colegio, 'Ana'),
            colegio=self.colegio, rut='22.222.222-2',
        )
        self.inspector = asignar_sede(PerfilDelegado.objects.create(
            usuario=_usuario('inspector-a@example.com', 'delegado', self.colegio, 'Natalia'),
            colegio=self.colegio, rut='15603923-3', tipo_delegado='inspector',
        ))
        self.seba = self._estudiante('Seba', '33.333.333-3')
        self.jaime = self._estudiante('Jaime', '44.444.444-4')
        self.furgon = Furgon.objects.create(
            colegio=self.colegio, patente='AUDI01', marca_modelo='Van', capacidad=10,
        )
        self.ruta = Ruta.objects.create(
            nombre='Ruta ida', colegio=self.colegio, conductor_perfil=self.conductor, furgon=self.furgon,
            sentido='hacia_colegio', estado='activa', hora_programada=time(7, 30),
        )
        self.ruta.estudiantes.add(self.seba, self.jaime)

    def _colegio(self, nombre):
        return Colegio.objects.create(
            nombre=nombre, direccion='Calle 1', latitud='-33.45', longitud='-70.66',
        )

    def _estudiante(self, nombre, rut):
        return Estudiante.objects.create(
            apoderado=self.apoderado, colegio=self.colegio, nombre=nombre, apellido='Test', rut=rut,
            fecha_nacimiento=date(2015, 1, 1), curso='5 basico', direccion_principal='Calle 2',
            latitud='-33.44', longitud='-70.65', ubicacion_confirmada=True,
        )

    def _post_conductor(self, url, datos):
        self.client.force_authenticate(self.conductor_user)
        return self.client.post(url, datos, format='json')

    def _recorrer_ida(self):
        respuesta = self._post_conductor('/api/rutas/iniciar/', {'ruta_id': self.ruta.id})
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.ruta.refresh_from_db()
        registrar_abordaje(self.ruta, self.seba, metodo='facial')
        self.ruta.refresh_from_db()
        respuesta = self._post_conductor(
            '/api/rutas/marcar-ausente/', {'ruta_id': self.ruta.id, 'estudiante_id': self.jaime.id},
        )
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        registrar_entrega(self.ruta, self.seba, self.inspector, 'qr')
        respuesta = self._post_conductor('/api/rutas/finalizar/', {'ruta_id': self.ruta.id})
        self.assertEqual(respuesta.status_code, 200, respuesta.data)

    def _listar(self, usuario=None, **params):
        self.client.force_authenticate(usuario or self.admin)
        return self.client.get('/api/auditoria/recorridos/', params)

    def test_el_recorrido_guarda_quien_subio_quien_recibio_y_quien_falto(self):
        self._recorrer_ida()

        respuesta = self._listar()
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        recorrido = respuesta.data['recorridos'][0]
        self.assertEqual(recorrido['estado'], 'finalizado')
        self.assertEqual(recorrido['conductor_nombre'], 'Carlos')
        self.assertEqual(recorrido['furgon_patente'], 'AUDI01')
        alumnos = {item['nombre']: item for item in recorrido['alumnos']}
        seba = alumnos['Seba Test']
        self.assertEqual(seba['estado'], 'entregado')
        self.assertEqual(seba['subida']['metodo'], 'Reconocimiento facial')
        self.assertEqual(seba['entrega']['persona_nombre'], 'Natalia')
        self.assertEqual(seba['entrega']['persona_rol'], 'Inspector/a')
        self.assertEqual(alumnos['Jaime Test']['estado'], 'ausente')
        tipos = [evento['tipo'] for evento in recorrido['eventos']]
        self.assertEqual(tipos[0], 'inicio')
        self.assertEqual(tipos[-1], 'fin')

    def test_cada_recorrido_queda_aparte_aunque_la_ruta_se_repita(self):
        self._recorrer_ida()
        self.ruta.refresh_from_db()
        self.ruta.estado = 'activa'
        self.ruta.save(update_fields=['estado', 'updated_at'])
        self.ruta.estudiantes_abordados.clear()
        self._recorrer_ida()

        self.assertEqual(RecorridoRuta.objects.filter(ruta=self.ruta).count(), 2)
        for recorrido in self._listar().data['recorridos']:
            self.assertEqual(len([e for e in recorrido['eventos'] if e['tipo'] == 'inicio']), 1)

    def test_borrar_la_ruta_no_borra_su_historial(self):
        RecorridoRuta.objects.create(ruta=self.ruta, colegio=self.colegio, nombre_ruta='Ruta vieja')
        self.ruta.delete()
        recorrido = self._listar().data['recorridos'][0]
        self.assertEqual(recorrido['nombre_ruta'], 'Ruta vieja')
        self.assertIsNone(recorrido['ruta_id'])

    def test_cada_colegio_ve_solo_lo_suyo(self):
        self._recorrer_ida()
        otro = self._colegio('Colegio B')
        admin_otro = _usuario('admin-b@example.com', 'admin_colegio', otro)
        self.assertEqual(self._listar(admin_otro).data['recorridos'], [])
        self.assertEqual(len(self._listar().data['recorridos']), 1)

    def test_solo_administradores_y_solo_lectura(self):
        self._recorrer_ida()
        self.assertEqual(self._listar(self.conductor_user).status_code, 403)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.post('/api/auditoria/recorridos/', {}, format='json').status_code, 405)

    def test_filtros(self):
        self._recorrer_ida()
        self.assertEqual(len(self._listar(buscar='natalia').data['recorridos']), 1)
        self.assertEqual(self._listar(buscar='nadie').data['recorridos'], [])
        self.assertEqual(self._listar(hasta='2020-01-01').data['recorridos'], [])
        self.assertEqual(self._listar(desde='mala').status_code, 400)
        RecorridoRuta.objects.update(minutos_atraso=5)
        self.assertEqual(self._listar(solo_atrasos='1').data['recorridos'], [])
        RecorridoRuta.objects.update(minutos_atraso=25)
        recorrido = self._listar(solo_atrasos='1').data['recorridos'][0]
        self.assertTrue(recorrido['atrasado'])

    def test_atraso_se_mide_en_hora_de_chile(self):
        # 12:00 UTC del 5 de noviembre son las 09:00 en Chile (UTC-3).
        inicio = datetime(2026, 11, 5, 12, 0, tzinfo=dt_timezone.utc)
        self.assertEqual(minutos_de_atraso(time(8, 30), inicio), 30)
        self.assertEqual(minutos_de_atraso(time(9, 30), inicio), 0)
        self.assertIsNone(minutos_de_atraso(None, inicio))

    def test_facial_en_la_ida_sube_y_la_entrega_se_rechaza(self):
        self.ruta.estado = 'en_ruta'
        self.ruta.save(update_fields=['estado', 'updated_at'])
        coincidencia = {'coincidencia': True, 'estudiante_id': self.seba.id, 'mensaje': 'ok'}
        ruta_servicio = 'usuarios.face_recognition_service.procesar_identificacion_facial'
        with patch(ruta_servicio, return_value=dict(coincidencia)):
            entrega = self._post_conductor(
                '/api/rutas/escaneo-facial/', {'imagen': 'x', 'modo': 'entregar', 'confirmar': True},
            )
        self.assertEqual(entrega.status_code, 400)
        self.assertIn('En la ida', entrega.data['message'])
        with patch(ruta_servicio, return_value=dict(coincidencia)):
            abordaje = self._post_conductor(
                '/api/rutas/escaneo-facial/', {'imagen': 'x', 'modo': 'abordar', 'confirmar': True},
            )
        self.assertEqual(abordaje.status_code, 200, abordaje.data)
        self.assertTrue(self.ruta.estudiantes_abordados.filter(pk=self.seba.pk).exists())
