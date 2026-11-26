from datetime import date

from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from usuarios.asignaciones import sincronizar_conductor_de_estudiantes
from usuarios.models import (
    Colegio,
    Estudiante,
    Furgon,
    InasistenciaEstudiante,
    Notificacion,
    PerfilApoderado,
    PerfilConductor,
    Ruta,
    Sede,
    Usuario,
)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class GestionRutasTests(APITestCase):
    def setUp(self):
        self.colegio_a = Colegio.objects.create(
            nombre='Colegio A', direccion='Colegio A 100',
            latitud='-33.448000', longitud='-70.668000', plan=Colegio.PLAN_AVANZADO,
        )
        self.colegio_b = Colegio.objects.create(nombre='Colegio B', plan=Colegio.PLAN_AVANZADO)
        self.sede_a = Sede.objects.create(
            colegio=self.colegio_a, nombre='Sede A', direccion='A 100',
            latitud='-33.448900', longitud='-70.669300',
        )
        self.sede_b = Sede.objects.create(
            colegio=self.colegio_b, nombre='Sede B', direccion='B 100',
            latitud='-33.500000', longitud='-70.700000',
        )

        self.admin_a = Usuario.objects.create_user(
            username='admin-a', email='admin-a@example.com', password='test1234',
            rol='admin_colegio', colegio=self.colegio_a,
        )
        self.apoderado_user = Usuario.objects.create_user(
            username='apoderado-a', email='apoderado-a@example.com', password='test1234',
            rol='apoderado', colegio=self.colegio_a,
        )
        self.apoderado = PerfilApoderado.objects.create(
            usuario=self.apoderado_user, colegio=self.colegio_a, rut='11.111.111-1'
        )
        self.conductor_user = Usuario.objects.create_user(
            username='conductor-a', email='conductor-a@example.com', password='test1234',
            first_name='Ana', last_name='Conductora', rol='conductor', colegio=self.colegio_a,
        )
        self.conductor = PerfilConductor.objects.create(
            usuario=self.conductor_user, colegio=self.colegio_a, rut='22.222.222-2'
        )
        self.conductor_b_user = Usuario.objects.create_user(
            username='conductor-b', email='conductor-b@example.com', password='test1234',
            rol='conductor', colegio=self.colegio_b,
        )
        self.conductor_b = PerfilConductor.objects.create(
            usuario=self.conductor_b_user, colegio=self.colegio_b, rut='33.333.333-3'
        )
        self.furgon = Furgon.objects.create(
            colegio=self.colegio_a, sede=self.sede_a, patente='TEST-01',
            marca_modelo='Test Van', capacidad=1,
        )
        self.estudiante = self.crear_estudiante('44.444.444-4', 'Estudiante Uno')
        self.estudiante_dos = self.crear_estudiante('55.555.555-5', 'Estudiante Dos')
        self.client.force_authenticate(self.admin_a)

    def crear_estudiante(self, rut, nombre):
        return Estudiante.objects.create(
            apoderado=self.apoderado, colegio=self.colegio_a, sede=self.sede_a,
            nombre=nombre, apellido='Prueba', rut=rut,
            fecha_nacimiento=date(2015, 1, 1), curso='5A',
            direccion_principal='Calle 123',
            latitud='-33.450000', longitud='-70.660000',
            ubicacion_confirmada=True,
        )

    def payload(self, **overrides):
        data = {
            'nombre': 'Ruta de prueba',
            'colegio': self.colegio_a.id,
            'sede': self.sede_a.id,
            'conductor_id': self.conductor.id,
            'furgon': self.furgon.id,
            'estudiantes': [self.estudiante.id],
            'sentido': 'hacia_colegio',
            'origen_direccion': 'Origen 123',
            'destino_direccion': 'Destino 456',
            'origen_latitud': '-33.450000',
            'origen_longitud': '-70.660000',
            'destino_latitud': '-33.440000',
            'destino_longitud': '-70.650000',
            'estado': 'activa',
            'hora_programada': '07:30',
        }
        data.update(overrides)
        return data

    def test_la_ruta_solo_acepta_estudiantes_de_su_sede(self):
        sede_a2 = Sede.objects.create(
            colegio=self.colegio_a, nombre='Sede Norte', direccion='N 100',
            latitud='-33.440000', longitud='-70.660000',
        )
        otro = self.crear_estudiante('19.999.999-K', 'Otro')
        otro.sede = sede_a2
        otro.save(update_fields=['sede'])

        response = self.client.post(
            reverse('rutas-admin-list-create'),
            self.payload(estudiantes=[self.estudiante.id, otro.id]),
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
        self.assertIn('Otro Prueba', str(response.data))

    def test_no_se_edita_una_ruta_en_curso(self):
        response = self.client.post(reverse('rutas-admin-list-create'), self.payload(), format='json')
        ruta = Ruta.objects.get(pk=response.data['id'])
        Ruta.objects.filter(pk=ruta.pk).update(estado='en_ruta')

        edicion = self.client.patch(
            reverse('rutas-admin-detail', args=[ruta.id]), {'nombre': 'Otro nombre'}, format='json',
        )

        self.assertEqual(edicion.status_code, status.HTTP_409_CONFLICT)
        ruta.refresh_from_db()
        self.assertEqual(ruta.nombre, 'Ruta de prueba')

    def test_crud_ruta_y_asignacion_de_estudiante(self):
        response = self.client.post(reverse('rutas-admin-list-create'), self.payload(), format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        ruta = Ruta.objects.get(pk=response.data['id'])
        self.assertEqual(ruta.conductor_perfil, self.conductor)
        self.assertEqual(ruta.furgon, self.furgon)
        self.assertEqual(list(ruta.estudiantes.all()), [self.estudiante])
        self.estudiante.refresh_from_db()
        self.assertEqual(self.estudiante.conductor, self.conductor)

        response = self.client.patch(
            reverse('rutas-admin-detail', args=[ruta.id]), {'nombre': 'Ruta editada'}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        # No se borra: queda desactivada en la papelera y el estudiante sin conductor.
        response = self.client.delete(reverse('rutas-admin-detail', args=[ruta.id]))
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertTrue(Ruta.todos.filter(pk=ruta.pk, activo=False).exists())
        self.estudiante.refresh_from_db()
        self.assertIsNone(self.estudiante.conductor)

    def test_rechaza_asociaciones_de_otro_colegio(self):
        response = self.client.post(
            reverse('rutas-admin-list-create'),
            self.payload(sede=self.sede_b.id, conductor_id=self.conductor_b.id),
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('sede', response.data)
        self.assertIn('conductor_id', response.data)

    def test_rechaza_capacidad_excedida(self):
        response = self.client.post(
            reverse('rutas-admin-list-create'),
            self.payload(estudiantes=[self.estudiante.id, self.estudiante_dos.id]),
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('capacidad', str(response.data['estudiantes']).lower())

    def test_rechaza_estudiante_sin_ubicacion_confirmada(self):
        self.estudiante.ubicacion_confirmada = False
        self.estudiante.save(update_fields=['ubicacion_confirmada'])
        response = self.client.post(
            reverse('rutas-admin-list-create'),
            self.payload(),
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('ubicación', str(response.data['estudiantes']).lower())

    def test_la_ruta_exige_sede_y_hora_programada(self):
        # Toda ruta tiene sede, y sin hora programada Reportes no puede medir la puntualidad.
        response = self.client.post(
            reverse('rutas-admin-list-create'), self.payload(sede=None, hora_programada=None), format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('sede', response.data)
        self.assertIn('hora_programada', response.data)

    def test_usa_sede_como_destino_hacia_colegio(self):
        response = self.client.post(
            reverse('rutas-admin-list-create'),
            self.payload(
                destino_direccion='Valor manipulado',
                destino_latitud='0',
                destino_longitud='0',
            ),
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        ruta = Ruta.objects.get(pk=response.data['id'])
        self.assertEqual(ruta.destino_direccion, self.sede_a.direccion)
        self.assertEqual(str(ruta.destino_latitud), str(self.sede_a.latitud))
        self.assertEqual(str(ruta.destino_longitud), str(self.sede_a.longitud))

    def test_usa_sede_como_origen_desde_colegio(self):
        response = self.client.post(
            reverse('rutas-admin-list-create'),
            self.payload(
                sentido='desde_colegio',
                origen_direccion='Valor manipulado',
                origen_latitud='0',
                origen_longitud='0',
            ),
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        ruta = Ruta.objects.get(pk=response.data['id'])
        self.assertEqual(ruta.origen_direccion, self.sede_a.direccion)
        self.assertEqual(str(ruta.origen_latitud), str(self.sede_a.latitud))
        self.assertEqual(str(ruta.origen_longitud), str(self.sede_a.longitud))
        self.assertEqual(response.data['paradas'][0]['direccion'], self.estudiante.direccion_principal)

    def test_rechaza_sede_sin_coordenadas_y_oculta_sedes_ajenas(self):
        sede_sin_ubicacion = Sede.objects.create(
            colegio=self.colegio_a, nombre='Sin ubicación', direccion='Calle 1'
        )
        response = self.client.post(
            reverse('rutas-admin-list-create'),
            self.payload(sede=sede_sin_ubicacion.id),
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('latitud', str(response.data['sede']).lower())

        response = self.client.get(reverse('sedes-list-create', args=[self.colegio_b.id]))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_plataforma_registra_y_edita_ubicacion_de_sede(self):
        admin_plataforma = Usuario.objects.create_user(
            username='admin-plataforma', email='plataforma@example.com',
            password='test1234', rol='admin_plataforma',
        )
        self.client.force_authenticate(admin_plataforma)
        response = self.client.post(
            reverse('sedes-list-create', args=[self.colegio_a.id]),
            {
                'nombre': 'Anexo Norte',
                'direccion': 'Norte 200',
                'comuna': 'Santiago',
                'region': 'Región Metropolitana de Santiago',
                'telefono': '+56222222222',
                'latitud': '-33.410000',
                'longitud': '-70.610000',
                'activa': True,
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        sede_id = response.data['id']

        response = self.client.patch(
            reverse('sede-detail', args=[sede_id]),
            {'latitud': '-33.420000', 'longitud': '-70.620000'},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['latitud'], '-33.420000')
        self.assertEqual(response.data['longitud'], '-70.620000')

    def test_aislamiento_por_colegio_y_permisos(self):
        Ruta.objects.create(nombre='Ruta B', colegio=self.colegio_b, sede=self.sede_b)
        response = self.client.get(reverse('rutas-admin-list-create'))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, [])

        self.client.force_authenticate(self.apoderado_user)
        response = self.client.get(reverse('rutas-admin-list-create'))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def iniciar_ruta_de_ida(self, *estudiantes, sentido='hacia_colegio'):
        self.furgon.capacidad = 10
        self.furgon.save(update_fields=['capacidad'])
        ruta = Ruta.objects.create(
            nombre='Ruta aviso inicio', colegio=self.colegio_a, sede=self.sede_a,
            conductor_perfil=self.conductor, furgon=self.furgon, sentido=sentido,
            origen_direccion='Origen', destino_direccion='Destino',
            origen_latitud=-33.45, origen_longitud=-70.66,
            destino_latitud=-33.44, destino_longitud=-70.65,
            estado='activa',
        )
        ruta.estudiantes.add(*estudiantes)
        self.client.force_authenticate(self.conductor_user)
        response = self.client.post(reverse('rutas-iniciar'), {'ruta_id': ruta.id}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        return response

    def test_al_iniciar_la_ida_se_avisa_a_todos_los_apoderados_de_la_ruta(self):
        # Nadie va a bordo al partir: igual se avisa que el furgón va a buscarlos.
        otro_usuario = Usuario.objects.create_user(
            username='apoderado-dos', email='apoderado-dos@example.com', password='test1234',
            rol='apoderado', colegio=self.colegio_a,
        )
        otro_apoderado = PerfilApoderado.objects.create(
            usuario=otro_usuario, colegio=self.colegio_a, rut='88.888.888-8'
        )
        otro_estudiante = self.estudiante_dos
        otro_estudiante.apoderado = otro_apoderado
        otro_estudiante.save(update_fields=['apoderado'])

        response = self.iniciar_ruta_de_ida(self.estudiante, otro_estudiante)

        self.assertEqual(response.data['notificados'], 2)
        avisos = Notificacion.objects.filter(tipo='ruta_iniciada')
        self.assertEqual(set(avisos.values_list('apoderado_id', flat=True)), {self.apoderado.id, otro_apoderado.id})
        self.assertIn('va a buscar a Estudiante Uno Prueba', avisos.get(apoderado=self.apoderado).mensaje)

    def test_al_iniciar_la_vuelta_se_avisa_aunque_nadie_haya_subido(self):
        response = self.iniciar_ruta_de_ida(self.estudiante, sentido='desde_colegio')

        self.assertEqual(response.data['notificados'], 1)
        aviso = Notificacion.objects.get(tipo='ruta_iniciada', apoderado=self.apoderado)
        self.assertIn('comenzó la vuelta', aviso.mensaje)

    def test_al_iniciar_la_vuelta_no_se_avisa_por_un_hijo_que_no_asiste(self):
        from usuarios.inasistencias import hoy_chile
        InasistenciaEstudiante.objects.create(estudiante=self.estudiante, fecha=hoy_chile(), vuelta=True)

        response = self.iniciar_ruta_de_ida(self.estudiante, sentido='desde_colegio')

        self.assertEqual(response.data['notificados'], 0)

    def test_apoderado_con_dos_hijos_en_la_ruta_recibe_un_solo_aviso_de_inicio(self):
        self.iniciar_ruta_de_ida(self.estudiante, self.estudiante_dos)

        avisos = Notificacion.objects.filter(tipo='ruta_iniciada', apoderado=self.apoderado)
        self.assertEqual(avisos.count(), 1)
        self.assertIn('Estudiante Uno Prueba y Estudiante Dos Prueba', avisos.get().mensaje)

    def test_no_se_avisa_el_inicio_por_un_hijo_que_no_asiste_hoy(self):
        from usuarios.inasistencias import hoy_chile
        InasistenciaEstudiante.objects.create(estudiante=self.estudiante, fecha=hoy_chile(), ida=True)

        response = self.iniciar_ruta_de_ida(self.estudiante)

        self.assertEqual(response.data['notificados'], 0)
        self.assertFalse(Notificacion.objects.filter(tipo='ruta_iniciada').exists())

    def test_inicio_finalizacion_y_notificaciones_limitadas_a_la_ruta(self):
        ruta = Ruta.objects.create(
            nombre='Ruta operativa', colegio=self.colegio_a, sede=self.sede_a,
            conductor_perfil=self.conductor, furgon=self.furgon,
            origen_direccion='Origen', destino_direccion='Destino',
            origen_latitud=-33.45, origen_longitud=-70.66,
            destino_latitud=-33.44, destino_longitud=-70.65,
            estado='activa',
        )
        ruta.estudiantes.add(self.estudiante)
        sincronizar_conductor_de_estudiantes([self.estudiante.id])
        self.estudiante.refresh_from_db()
        self.assertEqual(self.estudiante.conductor_id, self.conductor.id)
        ruta.estudiantes_abordados.add(self.estudiante)

        self.client.force_authenticate(self.conductor_user)
        response = self.client.post(reverse('rutas-iniciar'), {'ruta_id': ruta.id}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        ruta.refresh_from_db()
        self.assertEqual(ruta.estado, 'en_ruta')
        self.assertEqual(Notificacion.objects.filter(tipo='ruta_iniciada').count(), 1)

        response = self.client.get(reverse('rutas-mi-ruta'))
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['id'], ruta.id)

        ruta.paradas_completadas.add(self.estudiante)

        response = self.client.get(reverse('rutas-mi-ruta'))
        self.assertTrue(response.data['paradas'][0]['completada'])

        ruta.estudiantes_entregados.add(self.estudiante)
        response = self.client.post(reverse('rutas-finalizar'), {'ruta_id': ruta.id}, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        ruta.refresh_from_db()
        self.furgon.refresh_from_db()
        self.assertEqual(ruta.estado, 'finalizada')
        self.assertEqual(self.furgon.estado, 'disponible')
        self.estudiante.refresh_from_db()
        # Finalizada = terminó el recorrido de hoy: el estudiante conserva su conductor.
        self.assertEqual(self.estudiante.conductor_id, ruta.conductor_perfil_id)
        self.assertEqual(Notificacion.objects.filter(tipo='ruta_finalizada').count(), 1)

        self.client.force_authenticate(self.apoderado_user)
        response = self.client.get(reverse('notificaciones-list'))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data['notificaciones']), 2)

    def test_conductor_publica_gps_y_apoderado_recibe_ruta_real(self):
        ruta = Ruta.objects.create(
            nombre='Ruta GPS', colegio=self.colegio_a, sede=self.sede_a,
            conductor_perfil=self.conductor, furgon=self.furgon,
            estado='en_ruta',
        )
        ruta.estudiantes.add(self.estudiante)

        self.client.force_authenticate(self.conductor_user)
        response = self.client.post(
            reverse('rutas-actualizar-ubicacion'),
            {
                'ruta_id': ruta.id,
                'latitud': -33.451234,
                'longitud': -70.661234,
                'precision_metros': 8.5,
            },
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)

        ruta.refresh_from_db()
        self.assertEqual(float(ruta.ultima_latitud), -33.451234)
        self.assertEqual(float(ruta.ultima_longitud), -70.661234)
        self.assertIsNotNone(ruta.ubicacion_actualizada_en)

        self.client.force_authenticate(self.apoderado_user)
        response = self.client.get(
            reverse('seguimiento'), {'estudiante_id': self.estudiante.id}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['ruta']['id'], ruta.id)
        self.assertEqual(response.data['ruta']['estado'], 'en_camino')
        self.assertEqual(response.data['ubicacion']['latitud'], -33.451234)
        self.assertEqual(response.data['ubicacion']['longitud'], -70.661234)
        self.assertGreaterEqual(len(response.data['ruta']['puntos_recorrido']), 2)

    def test_apoderado_selecciona_cada_hijo_y_obtiene_su_ruta(self):
        ruta_uno = Ruta.objects.create(
            nombre='Ruta hijo uno', colegio=self.colegio_a, sede=self.sede_a,
            conductor_perfil=self.conductor, estado='en_ruta',
        )
        ruta_uno.estudiantes.add(self.estudiante)
        ruta_dos = Ruta.objects.create(
            nombre='Ruta hijo dos', colegio=self.colegio_a, sede=self.sede_a,
            conductor_perfil=self.conductor, estado='activa',
        )
        ruta_dos.estudiantes.add(self.estudiante_dos)
        self.client.force_authenticate(self.apoderado_user)

        response = self.client.get(
            reverse('seguimiento'), {'estudiante_id': self.estudiante.id}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['estudiante']['id'], self.estudiante.id)
        self.assertEqual(response.data['ruta']['id'], ruta_uno.id)

        response = self.client.get(
            reverse('seguimiento'), {'estudiante_id': self.estudiante_dos.id}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['estudiante']['id'], self.estudiante_dos.id)
        self.assertEqual(response.data['ruta']['id'], ruta_dos.id)

    def test_apoderado_no_puede_consultar_estudiante_ajeno(self):
        otro_usuario = Usuario.objects.create_user(
            username='otro-apoderado', email='otro@example.com', password='test1234',
            rol='apoderado', colegio=self.colegio_a,
        )
        otro_apoderado = PerfilApoderado.objects.create(
            usuario=otro_usuario, colegio=self.colegio_a, rut='66.666.666-6'
        )
        estudiante_ajeno = Estudiante.objects.create(
            apoderado=otro_apoderado, colegio=self.colegio_a, sede=self.sede_a,
            nombre='Estudiante Ajeno', apellido='Prueba', rut='77.777.777-7',
            fecha_nacimiento=date(2015, 1, 1), curso='5A',
            direccion_principal='Calle ajena 123',
        )
        self.client.force_authenticate(self.apoderado_user)

        response = self.client.get(
            reverse('seguimiento'), {'estudiante_id': estudiante_ajeno.id}
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_apoderado_con_un_hijo_conserva_seguimiento_automatico(self):
        self.estudiante_dos.delete()
        ruta = Ruta.objects.create(
            nombre='Ruta hijo unico', colegio=self.colegio_a, sede=self.sede_a,
            conductor_perfil=self.conductor, estado='en_ruta',
        )
        ruta.estudiantes.add(self.estudiante)
        self.client.force_authenticate(self.apoderado_user)

        response = self.client.get(reverse('seguimiento'))

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['estudiante']['id'], self.estudiante.id)
        self.assertEqual(response.data['ruta']['id'], ruta.id)

    def test_seguimiento_rechaza_estudiante_inexistente(self):
        self.client.force_authenticate(self.apoderado_user)

        response = self.client.get(
            reverse('seguimiento'), {'estudiante_id': 999999}
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_no_se_puede_publicar_gps_en_ruta_ajena_o_no_iniciada(self):
        ruta = Ruta.objects.create(
            nombre='Ruta sin iniciar', colegio=self.colegio_a, sede=self.sede_a,
            conductor_perfil=self.conductor, furgon=self.furgon,
            estado='activa',
        )
        ruta.estudiantes.add(self.estudiante)

        self.client.force_authenticate(self.conductor_user)
        response = self.client.post(
            reverse('rutas-actualizar-ubicacion'),
            {'ruta_id': ruta.id, 'latitud': -33.45, 'longitud': -70.66},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def crear_ruta_con_estudiantes(self, *estudiantes):
        self.furgon.capacidad = 5
        self.furgon.save(update_fields=['capacidad'])
        response = self.client.post(
            reverse('rutas-admin-list-create'),
            self.payload(estudiantes=[estudiante.id for estudiante in estudiantes]),
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        return Ruta.objects.get(pk=response.data['id'])

    def estudiantes_del_conductor_api(self):
        response = self.client.get(
            reverse('conductor-estudiantes-list', args=[self.conductor_user.id])
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        return {estudiante['id'] for estudiante in response.data}

    def test_quitar_estudiante_de_la_ruta_libera_al_conductor(self):
        ruta = self.crear_ruta_con_estudiantes(self.estudiante, self.estudiante_dos)
        self.assertEqual(self.estudiantes_del_conductor_api(), {self.estudiante.id, self.estudiante_dos.id})

        response = self.client.patch(
            reverse('rutas-admin-detail', args=[ruta.id]),
            {'estudiantes': [self.estudiante.id]},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)

        self.estudiante_dos.refresh_from_db()
        self.assertIsNone(self.estudiante_dos.conductor)
        self.assertEqual(self.estudiantes_del_conductor_api(), {self.estudiante.id})

    def test_desasignar_desde_conductor_actualiza_la_ruta(self):
        ruta = self.crear_ruta_con_estudiantes(self.estudiante, self.estudiante_dos)

        response = self.client.post(
            reverse('conductor-desasignar-estudiante', args=[self.conductor_user.id]),
            {'estudiante_id': self.estudiante_dos.id},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)

        self.assertEqual(list(ruta.estudiantes.values_list('id', flat=True)), [self.estudiante.id])
        detalle = self.client.get(reverse('rutas-admin-detail', args=[ruta.id])).data
        self.assertEqual(detalle['estudiantes'], [self.estudiante.id])
        self.assertEqual(detalle['estudiantes_count'], 1)

    def test_asignar_desde_conductor_agrega_a_su_ruta(self):
        ruta = self.crear_ruta_con_estudiantes(self.estudiante)

        response = self.client.post(
            reverse('conductor-asignar-estudiantes', args=[self.conductor_user.id]),
            {'estudiante_ids': [self.estudiante_dos.id]},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(
            set(ruta.estudiantes.values_list('id', flat=True)),
            {self.estudiante.id, self.estudiante_dos.id},
        )

    def test_asignar_sin_ruta_explica_que_debe_crearse_una(self):
        response = self.client.post(
            reverse('conductor-asignar-estudiantes', args=[self.conductor_user.id]),
            {'estudiante_ids': [self.estudiante.id]},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.estudiante.refresh_from_db()
        self.assertIsNone(self.estudiante.conductor)

    def test_mi_ruta_entrega_solo_los_estudiantes_de_la_ruta(self):
        self.crear_ruta_con_estudiantes(self.estudiante)
        # Un conductor asignado directamente, sin ruta, ya no cuenta como "a cargo".
        Estudiante.objects.filter(pk=self.estudiante_dos.pk).update(conductor=self.conductor)

        self.client.force_authenticate(self.conductor_user)
        response = self.client.get(reverse('rutas-mi-ruta'))
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual([p['estudiante_id'] for p in response.data['paradas']], [self.estudiante.id])
        self.assertEqual(self.estudiantes_del_conductor_api(), {self.estudiante.id})
