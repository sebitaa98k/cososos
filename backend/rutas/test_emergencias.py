from datetime import date

from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from usuarios.models import (
    Colegio,
    Emergencia,
    Estudiante,
    Furgon,
    Notificacion,
    PerfilApoderado,
    PerfilConductor,
    Ruta,
    Usuario,
)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class EmergenciaOperacionalTests(APITestCase):
    url = '/api/emergencias/'

    def setUp(self):
        self.colegio = Colegio.objects.create(nombre='Colegio Emergencias')
        self.otro_colegio = Colegio.objects.create(nombre='Otro Colegio Emergencias')
        self.conductor = self.crear_conductor('conductor-emergencia', self.colegio, '11.111.111-1')
        self.otro_conductor = self.crear_conductor('otro-conductor-emergencia', self.colegio, '22.222.222-2')
        self.apoderado = self.crear_apoderado('apoderado-emergencia', self.colegio, '33.333.333-3')
        self.apoderado_ajeno = self.crear_apoderado('apoderado-ajeno-emergencia', self.otro_colegio, '44.444.444-4')
        self.estudiante = self.crear_estudiante(self.apoderado, self.colegio, '55.555.555-5')
        self.estudiante_otra_ruta = self.crear_estudiante(self.apoderado, self.colegio, '66.666.666-6')
        self.estudiante_otro_colegio = self.crear_estudiante(
            self.apoderado_ajeno, self.otro_colegio, '77.777.777-7'
        )
        self.furgon = Furgon.objects.create(
            colegio=self.colegio, patente='EMER20', marca_modelo='Furgon PB20'
        )
        self.ruta = Ruta.objects.create(
            nombre='Ruta en curso', colegio=self.colegio, conductor_perfil=self.conductor,
            furgon=self.furgon, estado='en_ruta',
        )
        self.ruta.estudiantes.add(self.estudiante)
        self.otra_ruta = Ruta.objects.create(
            nombre='Otra ruta', colegio=self.colegio, conductor_perfil=self.otro_conductor,
            estado='en_ruta',
        )
        self.otra_ruta.estudiantes.add(self.estudiante_otra_ruta)
        self.ruta_otro_colegio = Ruta.objects.create(
            nombre='Ruta otro colegio', colegio=self.otro_colegio,
            conductor_perfil=self.otro_conductor, estado='activa',
        )
        self.ruta_otro_colegio.estudiantes.add(self.estudiante_otro_colegio)
        self.client.force_authenticate(self.conductor.usuario)

    def crear_conductor(self, prefijo, colegio, rut):
        usuario = Usuario.objects.create_user(
            username=prefijo, email=f'{prefijo}@example.com', password='test1234',
            rol='conductor', colegio=colegio,
        )
        return PerfilConductor.objects.create(usuario=usuario, colegio=colegio, rut=rut)

    def crear_apoderado(self, prefijo, colegio, rut):
        usuario = Usuario.objects.create_user(
            username=prefijo, email=f'{prefijo}@example.com', password='test1234',
            rol='apoderado', colegio=colegio,
        )
        return PerfilApoderado.objects.create(usuario=usuario, colegio=colegio, rut=rut)

    def crear_estudiante(self, apoderado, colegio, rut):
        return Estudiante.objects.create(
            apoderado=apoderado, colegio=colegio, nombre='Estudiante', apellido=rut,
            rut=rut, fecha_nacimiento=date(2015, 1, 1), curso='5A',
            direccion_principal='Calle Emergencia 20',
        )

    def payload(self, estudiante=None):
        datos = {
            'categoria': 'emergencia_estudiante' if estudiante else 'emergencia_ruta',
            'tipo_emergencia': 'Emergencia medica',
            'descripcion': 'Situacion operacional de prueba',
        }
        if estudiante:
            datos['estudiante_id'] = estudiante.id
        return datos

    def test_emergencia_de_estudiante_rechaza_un_tipo_de_ruta(self):
        datos = self.payload(self.estudiante)
        datos['tipo_emergencia'] = 'Avería mecánica'

        respuesta = self.client.post(self.url, datos, format='json')

        self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Emergencia.objects.exists())

    def test_emergencia_de_ruta_rechaza_un_tipo_de_estudiante(self):
        datos = self.payload()
        datos['tipo_emergencia'] = 'Conducta o pelea a bordo'

        respuesta = self.client.post(self.url, datos, format='json')

        self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)

    def test_ruta_en_ruta_persiste_contexto_y_notifica(self):
        respuesta = self.client.post(self.url, self.payload(self.estudiante), format='json')

        self.assertEqual(respuesta.status_code, status.HTTP_200_OK)
        emergencia = Emergencia.objects.get(pk=respuesta.data['emergencia_id'])
        self.assertEqual(emergencia.conductor, self.conductor)
        self.assertEqual(emergencia.ruta, self.ruta)
        self.assertEqual(emergencia.colegio, self.colegio)
        self.assertEqual(emergencia.furgon, self.furgon)
        self.assertEqual(emergencia.estudiante, self.estudiante)
        self.assertTrue(Notificacion.objects.filter(
            apoderado=self.apoderado, estudiante=self.estudiante, tipo='emergencia'
        ).exists())

    def test_emergencia_de_ruta_notifica_solo_apoderados_de_la_ruta_en_curso(self):
        respuesta = self.client.post(self.url, self.payload(), format='json')

        self.assertEqual(respuesta.status_code, status.HTTP_200_OK)
        self.assertEqual(respuesta.data['notificados'], 1)
        self.assertEqual(Notificacion.objects.filter(tipo='emergencia').count(), 1)
        self.assertTrue(Notificacion.objects.filter(apoderado=self.apoderado).exists())

    def test_rechaza_ruta_activa_o_finalizada(self):
        for estado_ruta in ('activa', 'finalizada'):
            with self.subTest(estado=estado_ruta):
                self.ruta.estado = estado_ruta
                self.ruta.save(update_fields=['estado'])
                respuesta = self.client.post(self.url, self.payload(), format='json')
                self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertFalse(Emergencia.objects.exists())

    def test_no_utiliza_ruta_en_curso_de_otro_conductor(self):
        self.ruta.estado = 'finalizada'
        self.ruta.save(update_fields=['estado'])

        respuesta = self.client.post(self.url, self.payload(), format='json')

        self.assertEqual(respuesta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Emergencia.objects.exists())

    def test_rechaza_estudiante_de_otra_ruta_del_mismo_colegio(self):
        respuesta = self.client.post(
            self.url, self.payload(self.estudiante_otra_ruta), format='json'
        )

        self.assertEqual(respuesta.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Emergencia.objects.exists())

    def test_rechaza_estudiante_de_otro_colegio(self):
        respuesta = self.client.post(
            self.url, self.payload(self.estudiante_otro_colegio), format='json'
        )

        self.assertEqual(respuesta.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Emergencia.objects.exists())

    def test_rechaza_ruta_en_curso_de_otro_colegio(self):
        self.ruta.colegio = self.otro_colegio
        self.ruta.save(update_fields=['colegio'])

        respuesta = self.client.post(self.url, self.payload(), format='json')

        self.assertEqual(respuesta.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Emergencia.objects.exists())
