from io import BytesIO

from django.contrib.auth import authenticate
from django.core.files.base import ContentFile
from django.db import transaction
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework import serializers

from .autorizaciones import estudiantes_autorizados_de, inspectores_de, personas_autorizadas_a_mostrar
from .inasistencias import hoy_chile, ids_no_asisten
from .optimizacion_rutas import estudiantes_en_orden
from .rut import formatear_rut, reservar_rut_habilitado, rut_tiene_formato, MENSAJE_RUT_NO_HABILITADO
from .terminos import VERSION_VIGENTE, debe_aceptar_terminos, registrar_aceptacion
from .models import Contrato, Usuario, PerfilApoderado, PerfilConductor, PerfilDelegado, PersonaAutorizada, Estudiante, FCMToken, Notificacion, Furgon, Ruta, Colegio, RutHabilitado, Sede


class ColegioSerializer(serializers.ModelSerializer):
    total_estudiantes = serializers.SerializerMethodField()
    total_conductores = serializers.SerializerMethodField()
    total_sedes = serializers.SerializerMethodField()

    class Meta:
        model = Colegio
        fields = [
            'id', 'nombre', 'rbd', 'direccion', 'comuna', 'region', 'latitud', 'longitud', 'telefono',
            'email_contacto', 'activo', 'total_estudiantes',
            'total_conductores', 'total_sedes', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def validate(self, attrs):
        instance = self.instance
        lat = attrs.get('latitud', getattr(instance, 'latitud', None))
        lon = attrs.get('longitud', getattr(instance, 'longitud', None))
        direccion = attrs.get('direccion', getattr(instance, 'direccion', None))
        errors = {}
        if (lat is None) != (lon is None):
            errors['ubicacion'] = 'La latitud y la longitud del colegio deben registrarse juntas.'
        if lat is not None and not -90 <= lat <= 90:
            errors['latitud'] = 'La latitud debe estar entre -90 y 90.'
        if lon is not None and not -180 <= lon <= 180:
            errors['longitud'] = 'La longitud debe estar entre -180 y 180.'
        if lat is not None and not (direccion or '').strip():
            errors['direccion'] = 'Se requiere dirección cuando el colegio tiene coordenadas.'
        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    def get_total_estudiantes(self, obj):
        return obj.estudiantes.count()

    def get_total_conductores(self, obj):
        return obj.conductores.count()

    def get_total_sedes(self, obj):
        return obj.sedes.count()


class ContratoApoderadoSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(source='usuario_id', read_only=True)
    nombre = serializers.SerializerMethodField()
    email = serializers.EmailField(source='usuario.email', read_only=True)

    class Meta:
        model = PerfilApoderado
        fields = ['id', 'nombre', 'rut', 'telefono', 'email']

    def get_nombre(self, obj):
        return obj.usuario.get_full_name()


class ContratoColegioSerializer(serializers.ModelSerializer):
    class Meta:
        model = Colegio
        fields = ['id', 'nombre', 'rbd', 'direccion', 'comuna', 'region']


class ContratoEstudianteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Estudiante
        fields = ['id', 'nombre', 'apellido', 'rut', 'curso']


class ContratoSerializer(serializers.ModelSerializer):
    apoderado = ContratoApoderadoSerializer(read_only=True)
    colegio = ContratoColegioSerializer(read_only=True)
    estudiantes = serializers.SerializerMethodField()
    estado_display = serializers.CharField(source='get_estado_display', read_only=True)

    class Meta:
        model = Contrato
        fields = [
            'id', 'numero_contrato', 'apoderado', 'colegio', 'fecha_firma',
            'estado', 'estado_display', 'estudiantes', 'created_at', 'updated_at',
        ]

    def get_estudiantes(self, obj):
        estudiantes = obj.estudiantes.filter(
            apoderado=obj.apoderado,
            colegio=obj.colegio,
        ).order_by('id')
        return ContratoEstudianteSerializer(estudiantes, many=True).data


class SedeSerializer(serializers.ModelSerializer):
    colegio_nombre = serializers.ReadOnlyField(source='colegio.nombre')
    delegado_responsable = serializers.SerializerMethodField()

    def validate_colegio(self, value):
        if value and not value.activo:
            raise serializers.ValidationError('El colegio seleccionado se encuentra desactivado y no admite nuevas asignaciones.')
        return value

    class Meta:
        model = Sede
        fields = [
            'id', 'colegio', 'colegio_nombre', 'nombre',
            'direccion', 'comuna', 'region', 'latitud', 'longitud', 'telefono',
            'activa', 'delegado_responsable', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_delegado_responsable(self, obj):
        relacion = getattr(obj, 'delegado_responsable', None)
        if not relacion or not relacion.activo:
            return None
        usuario = relacion.delegado.usuario
        return {
            'id': usuario.id,
            'nombre': usuario.get_full_name() or usuario.email,
            'rut': relacion.delegado.rut,
        }

    def validate(self, attrs):
        instance = self.instance
        latitud = attrs.get('latitud', getattr(instance, 'latitud', None))
        longitud = attrs.get('longitud', getattr(instance, 'longitud', None))
        direccion = attrs.get('direccion', getattr(instance, 'direccion', None))
        errors = {}
        if (latitud is None) != (longitud is None):
            errors['ubicacion'] = 'La latitud y longitud deben registrarse juntas.'
        if latitud is not None and not -90 <= latitud <= 90:
            errors['latitud'] = 'La latitud debe estar entre -90 y 90.'
        if longitud is not None and not -180 <= longitud <= 180:
            errors['longitud'] = 'La longitud debe estar entre -180 y 180.'
        if (latitud is not None or longitud is not None) and not (direccion or '').strip():
            errors['direccion'] = 'La dirección es obligatoria cuando la sede tiene coordenadas.'
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class FurgonSerializer(serializers.ModelSerializer):
    colegio_nombre = serializers.ReadOnlyField(source='colegio.nombre')
    sede_nombre = serializers.ReadOnlyField(source='sede.nombre')

    class Meta:
        model = Furgon
        fields = [
            'id', 'patente', 'marca_modelo', 'capacidad',
            'conductor_asignado', 'estado', 'colegio', 'colegio_nombre',
            'sede', 'sede_nombre', 'created_at'
        ]
        read_only_fields = ['id', 'created_at']


    def validate_colegio(self, value):
        if value and not value.activo:
            raise serializers.ValidationError('El colegio seleccionado se encuentra desactivado y no admite nuevas asignaciones.')
        return value

    def validate(self, attrs):
        instance = self.instance
        colegio = attrs.get('colegio', getattr(instance, 'colegio', None))
        sede = attrs.get('sede', getattr(instance, 'sede', None))
        if sede and colegio and sede.colegio_id != colegio.id:
            raise serializers.ValidationError({
                'sede': 'La sede debe pertenecer al mismo colegio del furgon.'
            })
        return attrs


class RutaSerializer(serializers.ModelSerializer):
    colegio_nombre = serializers.SerializerMethodField()
    sede_nombre = serializers.ReadOnlyField(source='sede.nombre')
    sede_direccion = serializers.ReadOnlyField(source='sede.direccion')
    sede_latitud = serializers.ReadOnlyField(source='sede.latitud')
    sede_longitud = serializers.ReadOnlyField(source='sede.longitud')
    conductor = serializers.SerializerMethodField()
    conductor_id = serializers.PrimaryKeyRelatedField(
        source='conductor_perfil',
        queryset=PerfilConductor.objects.select_related('usuario', 'colegio').all(),
    )
    conductor_nombre = serializers.SerializerMethodField()
    furgon_patente = serializers.ReadOnlyField(source='furgon.patente')
    estudiantes_count = serializers.SerializerMethodField()
    paradas = serializers.SerializerMethodField()
    puntos_recorrido = serializers.SerializerMethodField()
    puntos_trazado = serializers.SerializerMethodField()
    estudiantes = serializers.PrimaryKeyRelatedField(
        queryset=Estudiante.objects.select_related('colegio', 'sede').all(),
        many=True,
        required=False,
    )

    class Meta:
        model = Ruta
        fields = [
            'id', 'nombre', 'conductor', 'conductor_id', 'conductor_nombre',
            'colegio', 'colegio_nombre', 'sede', 'sede_nombre',
            'sede_direccion', 'sede_latitud', 'sede_longitud',
            'furgon', 'furgon_patente', 'estudiantes', 'estudiantes_count',
            'paradas', 'puntos_recorrido', 'puntos_trazado', 'sentido',
            'origen_direccion', 'destino_direccion',
            'origen_latitud', 'origen_longitud',
            'destino_latitud', 'destino_longitud',
            'estado', 'hora_programada', 'reparto_iniciado_en',
            'origen_recalculo_latitud', 'origen_recalculo_longitud', 'iniciada_en', 'finalizada_en',
            'ultima_latitud', 'ultima_longitud', 'precision_gps_metros',
            'ubicacion_actualizada_en', 'created_at'
        ]
        read_only_fields = [
            'id', 'iniciada_en', 'finalizada_en', 'created_at',
            'ultima_latitud', 'ultima_longitud', 'precision_gps_metros',
            'ubicacion_actualizada_en',
            'origen_direccion', 'destino_direccion',
            'origen_latitud', 'origen_longitud',
            'destino_latitud', 'destino_longitud',
        ]

    def get_conductor(self, obj):
        return self.get_conductor_nombre(obj) or obj.conductor

    def get_conductor_nombre(self, obj):
        if obj.conductor_perfil and obj.conductor_perfil.usuario:
            usuario = obj.conductor_perfil.usuario
            return usuario.get_full_name() or usuario.email
        return obj.conductor or ''

    def get_estudiantes_count(self, obj):
        return obj.estudiantes.count() if obj.pk else 0

    def _estudiantes_ordenados(self, obj):
        # Pendientes en orden óptimo desde la posición actual del conductor.
        return estudiantes_en_orden(obj)

    def get_paradas(self, obj):
        completadas = {estudiante.id for estudiante in obj.paradas_completadas.all()}
        ausentes = {estudiante.id for estudiante in obj.estudiantes_ausentes.all()} if obj.pk else set()
        abordados = {estudiante.id for estudiante in obj.estudiantes_abordados.all()} if obj.pk else set()
        entregados = {estudiante.id for estudiante in obj.estudiantes_entregados.all()} if obj.pk else set()
        no_recibidos = {estudiante.id for estudiante in obj.estudiantes_no_recibidos.all()} if obj.pk else set()
        llamados = {estudiante.id for estudiante in obj.estudiantes_llamados.all()} if obj.pk else set()
        no_asisten = ids_no_asisten(obj)

        def estado_parada(estudiante_id):
            if estudiante_id in entregados:
                return 'entregado'
            if estudiante_id in ausentes:
                return 'ausente'
            if estudiante_id in completadas:
                return 'completada'
            # Aviso del apoderado: hoy no usa el furgón en este tramo.
            return 'no_asiste' if estudiante_id in no_asisten else 'pendiente'

        return [
            {
                'estudiante_id': estudiante.id,
                'estudiante_nombre': f'{estudiante.nombre} {estudiante.apellido}'.strip(),
                'direccion': estudiante.direccion_completa,
                'comuna': estudiante.comuna,
                'region': estudiante.region,
                'latitud': estudiante.latitud,
                'longitud': estudiante.longitud,
                'ubicacion_confirmada': estudiante.ubicacion_confirmada,
                'completada': estudiante.id in completadas,
                'estado': estado_parada(estudiante.id),
                'abordo': estudiante.id in abordados,
                'entregado': estudiante.id in entregados,
                'no_recibido': estudiante.id in no_recibidos and estudiante.id not in entregados,
                'llamado': estudiante.id in llamados,
                'no_asiste': estudiante.id in no_asisten and estudiante.id not in completadas,
                'curso': estudiante.curso,
                'persona_autorizada': estudiante.persona_autorizada,
                'rut_persona_autorizada': estudiante.rut_persona_autorizada,
                'personas_autorizadas': personas_autorizadas_a_mostrar(estudiante),
                'inspectores': inspectores_de(estudiante),
                'apoderado_nombre': (
                    estudiante.apoderado.usuario.get_full_name()
                    if estudiante.apoderado and estudiante.apoderado.usuario
                    else ''
                ),
            }
            for estudiante in self._estudiantes_ordenados(obj)
        ]

    @staticmethod
    def _punto_establecimiento(colegio, sede):
        # Una sede explícita tiene prioridad sobre la ubicación del colegio.
        if sede is not None:
            if sede.latitud is None or sede.longitud is None:
                return None
            return {
                'tipo': 'sede', 'id': sede.id,
                'nombre': sede.nombre, 'direccion': sede.direccion_completa,
                'latitud': sede.latitud, 'longitud': sede.longitud,
            }
        if colegio is not None and colegio.latitud is not None and colegio.longitud is not None:
            return {
                'tipo': 'colegio', 'id': colegio.id,
                'nombre': colegio.nombre, 'direccion': colegio.direccion_completa,
                'latitud': colegio.latitud, 'longitud': colegio.longitud,
            }
        return None

    def get_puntos_recorrido(self, obj):
        estudiantes = self._estudiantes_ordenados(obj)
        no_asisten = ids_no_asisten(obj)
        alumnos = [
            {
                'tipo': 'estudiante',
                'id': estudiante.id,
                'nombre': f'{estudiante.nombre} {estudiante.apellido}'.strip(),
                'direccion': estudiante.direccion_completa,
                'latitud': estudiante.latitud,
                'longitud': estudiante.longitud,
            }
            for estudiante in estudiantes
            if estudiante.ubicacion_confirmada
            and estudiante.latitud is not None
            and estudiante.longitud is not None
            and estudiante.id not in no_asisten
        ]
        destino = self._punto_establecimiento(obj.colegio, obj.sede)
        if obj.sentido == 'desde_colegio':
            return ([destino] if destino else []) + alumnos
        return alumnos + ([destino] if destino else [])

    def get_puntos_trazado(self, obj):
        """
        Lo que le falta recorrer al furgón, en orden. Los mapas dibujan la línea desde su posición.
        Ida: casas por buscar y al final el colegio. Vuelta: casas por entregar y, si alguien no fue
        recibido, el colegio al final.
        """
        if not obj.pk or obj.estado != 'en_ruta':
            return []
        completadas = set(obj.paradas_completadas.values_list('id', flat=True))
        vuelven = set(
            obj.estudiantes_no_recibidos.exclude(pk__in=obj.estudiantes_entregados.values('pk'))
            .values_list('id', flat=True)
        )
        puntos = self.get_puntos_recorrido(obj)
        alumnos = [
            punto for punto in puntos
            if punto['tipo'] == 'estudiante' and punto['id'] not in completadas and punto['id'] not in vuelven
        ]
        destino = next((punto for punto in puntos if punto['tipo'] != 'estudiante'), None)
        if obj.sentido == 'desde_colegio' and not vuelven:
            destino = None
        return alumnos + ([destino] if destino else [])

    def get_colegio_nombre(self, obj):
        if obj.colegio:
            return obj.colegio.nombre
        return obj.colegio_texto_legacy or ''

    def validate(self, attrs):
        instance = self.instance
        colegio = attrs.get('colegio', getattr(instance, 'colegio', None))
        sede = attrs.get('sede', getattr(instance, 'sede', None))
        conductor = attrs.get('conductor_perfil', getattr(instance, 'conductor_perfil', None))
        furgon = attrs.get('furgon', getattr(instance, 'furgon', None))
        sentido = attrs.get('sentido', getattr(instance, 'sentido', 'hacia_colegio'))
        estudiantes = attrs.get('estudiantes')
        if estudiantes is None and instance:
            estudiantes = list(instance.estudiantes.all().order_by('id'))
        estudiantes = estudiantes or []

        errors = {}
        if not colegio:
            errors['colegio'] = 'Debes seleccionar un colegio.'
        elif not colegio.activo:
            errors['colegio'] = 'El colegio seleccionado está desactivado.'

        if sede:
            if colegio and sede.colegio_id != colegio.id:
                errors['sede'] = 'La sede debe pertenecer al mismo colegio de la ruta.'
            elif not sede.activa:
                errors['sede'] = 'La sede seleccionada está desactivada.'
            elif sede.latitud is None or sede.longitud is None:
                errors['sede'] = 'La sede debe tener latitud y longitud válidas antes de utilizarla en una ruta.'
            elif not (sede.direccion or '').strip():
                errors['sede'] = 'La sede debe tener una dirección antes de utilizarla en una ruta.'
        elif colegio:
            if colegio.latitud is None or colegio.longitud is None:
                errors['colegio'] = 'El colegio debe tener latitud y longitud para rutas sin sede.'
            elif not (colegio.direccion or '').strip():
                errors['colegio'] = 'El colegio debe tener una dirección para rutas sin sede.'

        if not conductor:
            errors['conductor_id'] = 'Debes seleccionar un conductor.'
        elif colegio and conductor.colegio_id != colegio.id:
            errors['conductor_id'] = 'El conductor debe pertenecer al mismo colegio de la ruta.'

        if not furgon:
            errors['furgon'] = 'Debes seleccionar un furgón.'
        elif colegio and furgon.colegio_id != colegio.id:
            errors['furgon'] = 'El furgón debe pertenecer al mismo colegio de la ruta.'
        elif sede and furgon.sede_id and furgon.sede_id != sede.id:
            errors['furgon'] = 'El furgón debe pertenecer a la sede seleccionada.'
        elif furgon.estado == 'mantenimiento':
            errors['furgon'] = 'No se puede asignar un furgón en mantenimiento.'

        invalid_students = [
            student.id for student in estudiantes
            if colegio and student.colegio_id != colegio.id
        ]
        students_without_location = [
            student.id for student in estudiantes
            if not student.ubicacion_confirmada
            or student.latitud is None
            or student.longitud is None
            or not (student.direccion_principal or '').strip()
        ]

        if not estudiantes:
            errors['estudiantes'] = 'Debes asignar al menos un estudiante a la ruta.'
        elif invalid_students:
            errors['estudiantes'] = 'Todos los estudiantes deben pertenecer al mismo colegio de la ruta.'
        elif students_without_location:
            errors['estudiantes'] = (
                'Todos los estudiantes deben tener su dirección y ubicación confirmadas por el apoderado.'
            )
        elif furgon and len(estudiantes) > furgon.capacidad:
            errors['estudiantes'] = f'La cantidad de estudiantes supera la capacidad del furgón ({furgon.capacidad}).'

        if not errors and estudiantes:
            establecimiento = sede if sede else colegio
            first_student = estudiantes[0]
            last_student = estudiantes[-1]
            if sentido == 'hacia_colegio':
                attrs['origen_direccion'] = first_student.direccion_completa[:255]
                attrs['origen_latitud'] = first_student.latitud
                attrs['origen_longitud'] = first_student.longitud
                attrs['destino_direccion'] = establecimiento.direccion_completa[:255]
                attrs['destino_latitud'] = establecimiento.latitud
                attrs['destino_longitud'] = establecimiento.longitud
            else:
                attrs['origen_direccion'] = establecimiento.direccion_completa[:255]
                attrs['origen_latitud'] = establecimiento.latitud
                attrs['origen_longitud'] = establecimiento.longitud
                attrs['destino_direccion'] = last_student.direccion_completa[:255]
                attrs['destino_latitud'] = last_student.latitud
                attrs['destino_longitud'] = last_student.longitud

        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    def _sync_relations(self, ruta, estudiantes, anteriores_ids=()):
        from .asignaciones import sincronizar_conductor_de_estudiantes

        ruta.estudiantes.set(estudiantes)
        ruta.estudiantes_count = len(estudiantes)
        if ruta.conductor_perfil:
            usuario = ruta.conductor_perfil.usuario
            ruta.conductor = usuario.get_full_name() or usuario.email
        ruta.save(update_fields=['conductor', 'estudiantes_count', 'updated_at'])
        # Incluye a los estudiantes quitados para liberar su conductor anterior.
        sincronizar_conductor_de_estudiantes({e.id for e in estudiantes} | set(anteriores_ids))

    def create(self, validated_data):
        estudiantes = validated_data.pop('estudiantes', [])
        ruta = super().create(validated_data)
        self._sync_relations(ruta, estudiantes)
        return ruta

    def update(self, instance, validated_data):
        estudiantes = validated_data.pop('estudiantes', None)
        anteriores_ids = list(instance.estudiantes.values_list('id', flat=True))
        ruta = super().update(instance, validated_data)
        if estudiantes is None:
            estudiantes = list(ruta.estudiantes.all().order_by('id'))
        self._sync_relations(ruta, estudiantes, anteriores_ids)
        return ruta


class RegistroApoderadoSerializer(serializers.Serializer):
    nombre = serializers.CharField(max_length=150)
    apellido = serializers.CharField(max_length=150)
    rut = serializers.CharField(max_length=12)
    email = serializers.EmailField()
    telefono = serializers.CharField(max_length=20, required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, min_length=6)
    colegio_id = serializers.IntegerField(required=False, allow_null=True)
    acepta_terminos = serializers.BooleanField(required=False, default=False)
    acepta_biometria = serializers.BooleanField(required=False, default=False)
    version_terminos = serializers.CharField(required=False, allow_blank=True, default='')

    # Datos para contactar al colegio cuando rechaza un RUT.
    contacto_colegio = None

    @property
    def es_registro_publico(self):
        return 'request_registro' in self.context

    def validate_colegio_id(self, value):
        if value:
            colegio = Colegio.objects.filter(id=value).first()
            if not colegio:
                raise serializers.ValidationError('El colegio seleccionado no existe.')
            if not colegio.activo:
                raise serializers.ValidationError('El colegio seleccionado se encuentra desactivado y no admite nuevas asignaciones.')
        return value

    def validate_email(self, value):
        normalized_email = value.lower().strip()
        if Usuario.objects.filter(email=normalized_email).exists():
            raise serializers.ValidationError('Este correo electrónico ya está registrado.')
        return normalized_email

    def validate_rut(self, value):
        rut = formatear_rut(value)
        if not rut_tiene_formato(rut):
            raise serializers.ValidationError('Ingresa el RUT con el formato 12345678-9.')
        if PerfilApoderado.objects.filter(rut=rut).exists():
            raise serializers.ValidationError('Este RUT ya está registrado.')
        return rut

    def validate(self, attrs):
        if not self.es_registro_publico:
            return attrs

        colegio_id = attrs.get('colegio_id')
        if not colegio_id:
            raise serializers.ValidationError({'colegio_id': 'Selecciona el colegio de tu hijo o hija.'})

        habilitado = RutHabilitado.objects.filter(
            colegio_id=colegio_id, rut=attrs['rut'], apoderado__isnull=True,
        ).exists()
        if not habilitado:
            colegio = Colegio.objects.get(id=colegio_id)
            self.contacto_colegio = {
                'nombre': colegio.nombre,
                'telefono': colegio.telefono or '',
                'email': colegio.email_contacto or '',
            }
            raise serializers.ValidationError({'rut': MENSAJE_RUT_NO_HABILITADO})

        if not (attrs['acepta_terminos'] and attrs['acepta_biometria']):
            raise serializers.ValidationError({
                'terminos': 'Debes aceptar los términos y condiciones para crear tu cuenta.',
            })
        if attrs['version_terminos'] != VERSION_VIGENTE:
            raise serializers.ValidationError({
                'terminos': 'Los términos cambiaron. Vuelve a leerlos y acéptalos.',
            })
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        colegio_id = validated_data.pop('colegio_id', None)
        colegio_obj = Colegio.objects.filter(id=colegio_id).first() if colegio_id else None

        usuario = Usuario.objects.create_user(
            username=validated_data['email'], email=validated_data['email'],
            password=validated_data['password'], first_name=validated_data['nombre'],
            last_name=validated_data['apellido'], rol='apoderado',
            colegio=colegio_obj
        )
        perfil = PerfilApoderado.objects.create(
            usuario=usuario,
            rut=validated_data['rut'],
            telefono=validated_data.get('telefono', ''),
            colegio=colegio_obj
        )
        reservar_rut_habilitado(
            perfil, colegio_obj,
            exigir_disponible=self.es_registro_publico,
            creado_por=self.context.get('creado_por'),
        )
        if self.es_registro_publico:
            registrar_aceptacion(usuario, 'registro', self.context['request_registro'])
        return usuario


class RegistroConductorSerializer(serializers.Serializer):
    nombre = serializers.CharField(max_length=150)
    apellido = serializers.CharField(max_length=150, required=False, allow_blank=True, default='')
    rut = serializers.CharField(max_length=12)
    email = serializers.EmailField()
    telefono = serializers.CharField(max_length=20, required=False, allow_blank=True, default='')
    licencia_conducir = serializers.CharField(max_length=50, required=False, allow_blank=True, default='')
    password = serializers.CharField(write_only=True, min_length=6)
    colegio_id = serializers.IntegerField(required=False, allow_null=True)

    def validate_colegio_id(self, value):
        if value:
            colegio = Colegio.objects.filter(id=value).first()
            if not colegio:
                raise serializers.ValidationError('El colegio seleccionado no existe.')
            if not colegio.activo:
                raise serializers.ValidationError('El colegio seleccionado se encuentra desactivado y no admite nuevas asignaciones.')
        return value

    def validate_email(self, value):
        normalized_email = value.lower().strip()
        if Usuario.objects.filter(email=normalized_email).exists():
            raise serializers.ValidationError('Este correo electrónico ya está registrado.')
        return normalized_email

    def validate_rut(self, value):
        cleaned_rut = value.strip()
        if PerfilConductor.objects.filter(rut=cleaned_rut).exists():
            raise serializers.ValidationError('Este RUT ya está registrado como conductor.')
        return cleaned_rut

    def create(self, validated_data):
        colegio_id = validated_data.pop('colegio_id', None)
        colegio_obj = Colegio.objects.filter(id=colegio_id).first() if colegio_id else None

        usuario = Usuario.objects.create_user(
            username=validated_data['email'],
            email=validated_data['email'],
            password=validated_data['password'],
            first_name=validated_data['nombre'],
            last_name=validated_data.get('apellido', ''),
            rol='conductor',
            colegio=colegio_obj
        )
        PerfilConductor.objects.create(
            usuario=usuario,
            rut=validated_data['rut'],
            telefono=validated_data.get('telefono', ''),
            licencia_conducir=validated_data.get('licencia_conducir', ''),
            colegio=colegio_obj
        )
        return usuario


class RegistroDelegadoSerializer(serializers.Serializer):
    nombre = serializers.CharField(max_length=150)
    apellido = serializers.CharField(max_length=150, required=False, allow_blank=True, default='')
    rut = serializers.CharField(max_length=12)
    email = serializers.EmailField()
    telefono = serializers.CharField(max_length=20, required=False, allow_blank=True, default='')
    password = serializers.CharField(write_only=True, min_length=6)
    colegio_id = serializers.IntegerField(required=False, allow_null=True)

    def validate_colegio_id(self, value):
        if value:
            colegio = Colegio.objects.filter(id=value).first()
            if not colegio:
                raise serializers.ValidationError('El colegio seleccionado no existe.')
            if not colegio.activo:
                raise serializers.ValidationError('El colegio seleccionado se encuentra desactivado y no admite nuevas asignaciones.')
        return value

    def validate_email(self, value):
        normalized_email = value.lower().strip()
        if Usuario.objects.filter(email=normalized_email).exists():
            raise serializers.ValidationError('Este correo electrónico ya está registrado.')
        return normalized_email

    def validate_rut(self, value):
        cleaned_rut = value.strip()
        if PerfilDelegado.objects.filter(rut=cleaned_rut).exists():
            raise serializers.ValidationError('Este RUT ya está registrado como delegado.')

        # Un inspector es autorizado directamente por el administrador del colegio.
        if self.context.get('autorizar_por_colegio'):
            return cleaned_rut

        rut_clean_compare = cleaned_rut.replace('.', '').replace('-', '').upper()

        encontrado = any(
            item.rut.replace('.', '').replace('-', '').upper().strip() == rut_clean_compare
            for item in PersonaAutorizada.objects.filter(activa=True)
        )
        if not encontrado:
            encontrado = any(
                (est.rut_persona_autorizada or '').replace('.', '').replace('-', '').upper().strip() == rut_clean_compare
                for est in Estudiante.objects.exclude(rut_persona_autorizada__isnull=True)
            )

        if not encontrado:
            raise serializers.ValidationError(
                f'El RUT {cleaned_rut} no ha sido previamente autorizado por ningún apoderado. '
                'Por favor, solicita al apoderado del estudiante que te agregue como persona autorizada en la app.'
            )

        return cleaned_rut

    def create(self, validated_data):
        colegio_id = validated_data.pop('colegio_id', None)
        colegio_obj = Colegio.objects.filter(id=colegio_id).first() if colegio_id else None

        usuario = Usuario.objects.create_user(
            username=validated_data['email'],
            email=validated_data['email'],
            password=validated_data['password'],
            first_name=validated_data['nombre'],
            last_name=validated_data.get('apellido', ''),
            rol='delegado',
            colegio=colegio_obj
        )
        PerfilDelegado.objects.create(
            usuario=usuario,
            rut=validated_data['rut'],
            telefono=validated_data.get('telefono', ''),
            colegio=colegio_obj,
            tipo_delegado=(
                'inspector' if self.context.get('autorizar_por_colegio') else 'autorizado'
            ),
        )
        return usuario


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)

    def validate(self, data):
        email = data.get('email', '').lower().strip()
        password = data.get('password', '')
        if not email or not password:
            raise serializers.ValidationError('Debe ingresar correo y contraseña.')
        user = authenticate(username=email, password=password)
        if not user:
            try:
                user_obj = Usuario.objects.get(email=email)
                if user_obj.check_password(password):
                    user = user_obj
            except Usuario.DoesNotExist:
                pass
        if not user:
            raise serializers.ValidationError('Correo electrónico o contraseña incorrectos.')
        if not user.is_active:
            raise serializers.ValidationError('Esta cuenta de usuario está desactivada.')
        data['user'] = user
        return data


class UsuarioResponseSerializer(serializers.ModelSerializer):
    rut = serializers.SerializerMethodField()
    telefono = serializers.SerializerMethodField()
    licencia_conducir = serializers.SerializerMethodField()
    colegio_id = serializers.ReadOnlyField(source='colegio.id')
    colegio_nombre = serializers.ReadOnlyField(source='colegio.nombre')
    tipo_delegado = serializers.SerializerMethodField()
    sedes_responsable = serializers.SerializerMethodField()
    debe_aceptar_terminos = serializers.SerializerMethodField()

    class Meta:
        model = Usuario
        fields = [
            'id', 'email', 'first_name', 'last_name', 'rol', 'colegio_id',
            'colegio_nombre', 'rut', 'telefono', 'licencia_conducir',
            'tipo_delegado', 'sedes_responsable', 'debe_cambiar_password',
            'debe_aceptar_terminos',
        ]

    def get_debe_aceptar_terminos(self, obj):
        return debe_aceptar_terminos(obj)

    def get_rut(self, obj):
        if hasattr(obj, 'perfil_apoderado'):
            return obj.perfil_apoderado.rut
        if hasattr(obj, 'perfil_conductor'):
            return obj.perfil_conductor.rut
        if hasattr(obj, 'perfil_delegado'):
            return obj.perfil_delegado.rut
        return None

    def get_telefono(self, obj):
        if hasattr(obj, 'perfil_apoderado'):
            return obj.perfil_apoderado.telefono
        if hasattr(obj, 'perfil_conductor'):
            return obj.perfil_conductor.telefono
        if hasattr(obj, 'perfil_delegado'):
            return obj.perfil_delegado.telefono
        return None

    def get_licencia_conducir(self, obj):
        if hasattr(obj, 'perfil_conductor'):
            return obj.perfil_conductor.licencia_conducir
        return None

    def get_tipo_delegado(self, obj):
        if hasattr(obj, 'perfil_delegado'):
            return obj.perfil_delegado.tipo_delegado
        return None

    def get_sedes_responsable(self, obj):
        if not hasattr(obj, 'perfil_delegado'):
            return []
        return [
            {'id': item.sede_id, 'nombre': item.sede.nombre}
            for item in obj.perfil_delegado.sedes_responsable.filter(activo=True).select_related('sede')
        ]


class DelegadoEstudianteSerializer(serializers.ModelSerializer):
    nombre_completo = serializers.SerializerMethodField()
    apoderado_nombre = serializers.SerializerMethodField()
    apoderado_telefono = serializers.SerializerMethodField()
    conductor_nombre = serializers.SerializerMethodField()
    conductor_telefono = serializers.SerializerMethodField()
    colegio_nombre = serializers.ReadOnlyField(source='colegio.nombre')
    sede_nombre = serializers.ReadOnlyField(source='sede.nombre')

    class Meta:
        model = Estudiante
        fields = [
            'id', 'rut', 'nombre', 'apellido', 'nombre_completo',
            'fecha_nacimiento', 'colegio', 'colegio_nombre', 'sede_nombre', 'curso',
            'direccion_principal', 'comuna', 'region', 'direccion_completa', 'direccion_alternativa',
            'persona_autorizada', 'rut_persona_autorizada',
            'apoderado_nombre', 'apoderado_telefono',
            'conductor_nombre', 'conductor_telefono'
        ]

    def get_nombre_completo(self, obj):
        return f"{obj.nombre} {obj.apellido}".strip()

    def get_apoderado_nombre(self, obj):
        if obj.apoderado and obj.apoderado.usuario:
            return obj.apoderado.usuario.get_full_name() or obj.apoderado.usuario.email
        return None

    def get_apoderado_telefono(self, obj):
        if obj.apoderado:
            return obj.apoderado.telefono
        return None

    def get_conductor_nombre(self, obj):
        if obj.conductor and obj.conductor.usuario:
            return obj.conductor.usuario.get_full_name() or obj.conductor.usuario.email
        return None

    def get_conductor_telefono(self, obj):
        if obj.conductor:
            return obj.conductor.telefono
        return None


class DelegadoSerializer(serializers.ModelSerializer):
    nombre_completo = serializers.SerializerMethodField()
    rut = serializers.SerializerMethodField()
    telefono = serializers.SerializerMethodField()
    usuario = serializers.CharField(source='email', read_only=True)
    estudiantes = serializers.SerializerMethodField()
    sedes_responsable = serializers.SerializerMethodField()
    colegio_id = serializers.ReadOnlyField(source='colegio.id')
    colegio_nombre = serializers.ReadOnlyField(source='colegio.nombre')
    tipo_delegado = serializers.ReadOnlyField(source='perfil_delegado.tipo_delegado')

    class Meta:
        model = Usuario
        fields = [
            'id', 'usuario', 'email', 'first_name', 'last_name',
            'nombre_completo', 'rut', 'telefono', 'rol', 'colegio_id', 'colegio_nombre',
            'tipo_delegado', 'estudiantes', 'sedes_responsable'
        ]

    def get_nombre_completo(self, obj):
        full_name = f"{obj.first_name} {obj.last_name}".strip()
        return full_name if full_name else obj.email

    def get_rut(self, obj):
        return obj.perfil_delegado.rut if hasattr(obj, 'perfil_delegado') else ''

    def get_telefono(self, obj):
        return obj.perfil_delegado.telefono if hasattr(obj, 'perfil_delegado') else ''

    def get_estudiantes(self, obj):
        if not hasattr(obj, 'perfil_delegado'):
            return []

        perfil = obj.perfil_delegado
        if perfil.tipo_delegado == 'inspector':
            sedes_ids = perfil.sedes_responsable.filter(activo=True).values_list('sede_id', flat=True)
            estudiantes_qs = Estudiante.objects.filter(sede_id__in=sedes_ids)
            if not estudiantes_qs.exists():
                colegio_id = perfil.colegio_id or obj.colegio_id or self.context.get('colegio_id')
                if colegio_id and not perfil.sedes_responsable.filter(activo=True).exists():
                    estudiantes_qs = Estudiante.objects.filter(colegio_id=colegio_id)
            return DelegadoEstudianteSerializer(estudiantes_qs.distinct(), many=True).data

        estudiantes = estudiantes_autorizados_de(perfil)
        colegio_id = self.context.get('colegio_id')
        if colegio_id:
            estudiantes = estudiantes.filter(colegio_id=colegio_id)
        return DelegadoEstudianteSerializer(estudiantes, many=True).data

    def get_sedes_responsable(self, obj):
        if not hasattr(obj, 'perfil_delegado'):
            return []
        return [
            {'id': item.sede_id, 'nombre': item.sede.nombre, 'colegio_id': item.sede.colegio_id}
            for item in obj.perfil_delegado.sedes_responsable.filter(activo=True).select_related('sede')
        ]


class ConductorSerializer(serializers.ModelSerializer):
    perfil_id = serializers.ReadOnlyField(source='perfil_conductor.id')
    nombre_completo = serializers.SerializerMethodField()
    rut = serializers.SerializerMethodField()
    telefono = serializers.SerializerMethodField()
    licencia_conducir = serializers.SerializerMethodField()
    usuario = serializers.CharField(source='email', read_only=True)
    total_estudiantes = serializers.SerializerMethodField()
    colegio_id = serializers.ReadOnlyField(source='colegio.id')
    colegio_nombre = serializers.ReadOnlyField(source='colegio.nombre')

    class Meta:
        model = Usuario
        fields = [
            'id', 'perfil_id', 'usuario', 'email', 'first_name', 'last_name',
            'nombre_completo', 'rut', 'telefono', 'licencia_conducir', 'rol',
            'colegio_id', 'colegio_nombre', 'total_estudiantes'
        ]

    def get_nombre_completo(self, obj):
        full_name = f"{obj.first_name} {obj.last_name}".strip()
        return full_name if full_name else obj.email

    def get_rut(self, obj):
        return obj.perfil_conductor.rut if hasattr(obj, 'perfil_conductor') else ''

    def get_telefono(self, obj):
        return obj.perfil_conductor.telefono if hasattr(obj, 'perfil_conductor') else ''

    def get_licencia_conducir(self, obj):
        return obj.perfil_conductor.licencia_conducir if hasattr(obj, 'perfil_conductor') else ''

    def get_total_estudiantes(self, obj):
        if hasattr(obj, 'perfil_conductor'):
            from .asignaciones import estudiantes_del_conductor
            return estudiantes_del_conductor(obj.perfil_conductor).count()
        return 0


class ApoderadoEstudianteSerializer(serializers.ModelSerializer):
    nombre_completo = serializers.SerializerMethodField()
    direccion_retiro = serializers.CharField(source='direccion_completa', read_only=True)
    estado_matricula = serializers.SerializerMethodField()
    conductor_nombre = serializers.SerializerMethodField()
    tiene_biometria = serializers.SerializerMethodField()
    colegio_nombre = serializers.SerializerMethodField()

    class Meta:
        model = Estudiante
        fields = [
            'id', 'rut', 'nombre', 'apellido', 'nombre_completo',
            'fecha_nacimiento', 'curso', 'colegio', 'colegio_nombre', 'direccion_retiro',
            'estado_matricula', 'conductor', 'conductor_nombre', 'tiene_biometria'
        ]

    def get_nombre_completo(self, obj):
        return f"{obj.nombre} {obj.apellido}".strip()

    def get_estado_matricula(self, obj):
        return 'aprobado'

    def get_conductor_nombre(self, obj):
        if obj.conductor:
            return obj.conductor.usuario.get_full_name() or obj.conductor.usuario.email
        return None

    def get_tiene_biometria(self, obj):
        return bool(obj.embedding_facial and len(obj.embedding_facial) == 128)

    def get_colegio_nombre(self, obj):
        if obj.colegio:
            return obj.colegio.nombre
        return obj.colegio_texto_legacy or ''


class ApoderadoSerializer(serializers.ModelSerializer):
    perfil_id = serializers.ReadOnlyField(source='perfil_apoderado.id')
    nombre_completo = serializers.SerializerMethodField()
    rut = serializers.SerializerMethodField()
    telefono = serializers.SerializerMethodField()
    usuario = serializers.CharField(source='email', read_only=True)
    estudiantes = serializers.SerializerMethodField()
    colegio_id = serializers.ReadOnlyField(source='colegio.id')
    colegio_nombre = serializers.ReadOnlyField(source='colegio.nombre')

    class Meta:
        model = Usuario
        fields = [
            'id', 'perfil_id', 'usuario', 'email', 'first_name', 'last_name',
            'nombre_completo', 'rut', 'telefono', 'rol', 'colegio_id', 'colegio_nombre', 'estudiantes'
        ]

    def get_nombre_completo(self, obj):
        full_name = f"{obj.first_name} {obj.last_name}".strip()
        return full_name if full_name else obj.email

    def get_rut(self, obj):
        return obj.perfil_apoderado.rut if hasattr(obj, 'perfil_apoderado') else ''

    def get_telefono(self, obj):
        return obj.perfil_apoderado.telefono if hasattr(obj, 'perfil_apoderado') else ''

    def get_estudiantes(self, obj):
        if hasattr(obj, 'perfil_apoderado'):
            estudiantes = obj.perfil_apoderado.estudiantes.all()
            colegio_id = self.context.get('colegio_id')
            if colegio_id:
                estudiantes = estudiantes.filter(colegio_id=colegio_id)
            return ApoderadoEstudianteSerializer(estudiantes, many=True).data
        return []


class EstudianteSerializer(serializers.ModelSerializer):
    tiene_foto = serializers.SerializerMethodField(read_only=True)
    asistencia_hoy = serializers.SerializerMethodField(read_only=True)
    nombre_completo = serializers.SerializerMethodField(read_only=True)
    apoderado_nombre = serializers.SerializerMethodField(read_only=True)
    apoderado_telefono = serializers.SerializerMethodField(read_only=True)
    conductor_id = serializers.SerializerMethodField(read_only=True)
    conductor_nombre = serializers.SerializerMethodField(read_only=True)
    tiene_biometria = serializers.SerializerMethodField(read_only=True)
    datos_entrega_completos = serializers.SerializerMethodField(read_only=True)
    personas_autorizadas = serializers.SerializerMethodField(read_only=True)
    inspectores = serializers.SerializerMethodField(read_only=True)
    tiene_conductor_operacional = serializers.SerializerMethodField(read_only=True)
    colegio_nombre = serializers.SerializerMethodField(read_only=True)
    sede_nombre = serializers.ReadOnlyField(source='sede.nombre')

    MAX_FOTO_BYTES = 5 * 1024 * 1024
    MAX_FOTO_PIXELS = 20_000_000
    FORMATOS_PERMITIDOS = {'JPEG', 'PNG', 'WEBP'}

    class Meta:
        model = Estudiante
        fields = [
            'id', 'nombre', 'apellido', 'nombre_completo', 'rut', 'fecha_nacimiento',
            'colegio', 'colegio_nombre', 'sede', 'sede_nombre', 'curso',
            'direccion_principal', 'comuna', 'region', 'direccion_completa',
            'latitud', 'longitud', 'ubicacion_confirmada',
            'direccion_alternativa', 'persona_autorizada',
            'rut_persona_autorizada', 'foto', 'tiene_foto',
            'apoderado', 'apoderado_nombre', 'apoderado_telefono',
            'conductor', 'conductor_id', 'conductor_nombre',
            'tiene_biometria', 'datos_entrega_completos', 'tiene_conductor_operacional',
            'personas_autorizadas', 'inspectores',
            'asistencia_hoy',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'tiene_foto', 'direccion_completa', 'asistencia_hoy', 'created_at', 'updated_at']
        extra_kwargs = {
            'foto': {'write_only': True, 'required': False, 'allow_null': True},
            'apoderado': {'required': False, 'allow_null': True}
        }

    def validate_colegio(self, value):
        if value and not value.activo:
            raise serializers.ValidationError('El colegio seleccionado se encuentra desactivado y no admite nuevas asignaciones.')
        return value

    def validate(self, attrs):
        instance = self.instance
        colegio = attrs.get('colegio', getattr(instance, 'colegio', None))
        sede = attrs.get('sede', getattr(instance, 'sede', None))
        conductor = attrs.get('conductor', getattr(instance, 'conductor', None))
        latitud = attrs.get('latitud', getattr(instance, 'latitud', None))
        longitud = attrs.get('longitud', getattr(instance, 'longitud', None))
        direccion = attrs.get('direccion_principal', getattr(instance, 'direccion_principal', ''))
        ubicacion_confirmada = attrs.get(
            'ubicacion_confirmada',
            getattr(instance, 'ubicacion_confirmada', False),
        )

        errors = {}
        if sede and colegio and sede.colegio_id != colegio.id:
            errors['sede'] = 'La sede debe pertenecer al mismo colegio del estudiante.'
        if conductor and colegio and conductor.colegio_id != colegio.id:
            errors['conductor'] = 'El conductor debe pertenecer al mismo colegio del estudiante.'

        if (latitud is None) != (longitud is None):
            errors['ubicacion'] = 'La latitud y longitud deben registrarse juntas.'
        if latitud is not None and not -90 <= latitud <= 90:
            errors['latitud'] = 'La latitud debe estar entre -90 y 90.'
        if longitud is not None and not -180 <= longitud <= 180:
            errors['longitud'] = 'La longitud debe estar entre -180 y 180.'

        if instance and 'direccion_principal' in attrs:
            nueva = (attrs.get('direccion_principal') or '').strip()
            anterior = (instance.direccion_principal or '').strip()
            if nueva != anterior and 'latitud' not in attrs and 'longitud' not in attrs:
                attrs['ubicacion_confirmada'] = False
                ubicacion_confirmada = False

        if ubicacion_confirmada and (
            not (direccion or '').strip() or latitud is None or longitud is None
        ):
            errors['ubicacion_confirmada'] = (
                'Para confirmar la ubicación debes seleccionar una dirección válida y guardar sus coordenadas.'
            )

        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    def get_colegio_nombre(self, obj):
        if obj.colegio:
            return obj.colegio.nombre
        return obj.colegio_texto_legacy or ''

    def get_tiene_foto(self, obj):
        return bool(obj.foto)

    def get_tiene_biometria(self, obj):
        from .dashboard_alerts import embedding_facial_valido
        return embedding_facial_valido(obj.embedding_facial)

    def get_personas_autorizadas(self, obj):
        return personas_autorizadas_a_mostrar(obj) if obj.pk else []

    def get_inspectores(self, obj):
        return inspectores_de(obj) if obj.pk else []

    def get_datos_entrega_completos(self, obj):
        from .dashboard_alerts import datos_entrega_completos
        return datos_entrega_completos(obj)

    def get_tiene_conductor_operacional(self, obj):
        valor = getattr(obj, 'tiene_conductor_operacional', None)
        if valor is not None:
            return bool(valor)
        from .dashboard_alerts import anotar_estado_alertas_estudiantes
        return anotar_estado_alertas_estudiantes(
            Estudiante.objects.filter(pk=obj.pk)
        ).values_list('tiene_conductor_operacional', flat=True).first() or False

    def get_asistencia_hoy(self, obj):
        """Aviso de inasistencia del apoderado para hoy (False = sí usa el furgón)."""
        if not obj.pk:
            return {'no_asiste_ida': False, 'no_asiste_vuelta': False}
        aviso = obj.inasistencias.filter(fecha=hoy_chile()).first()
        return {
            'no_asiste_ida': bool(aviso and aviso.ida),
            'no_asiste_vuelta': bool(aviso and aviso.vuelta),
        }

    def get_nombre_completo(self, obj):
        return f"{obj.nombre} {obj.apellido}".strip()

    def get_apoderado_nombre(self, obj):
        if obj.apoderado and obj.apoderado.usuario:
            return obj.apoderado.usuario.get_full_name() or obj.apoderado.usuario.email
        return None

    def get_apoderado_telefono(self, obj):
        if obj.apoderado:
            return obj.apoderado.telefono
        return None

    def get_conductor_id(self, obj):
        if obj.conductor:
            return obj.conductor.usuario.id
        return None

    def get_conductor_nombre(self, obj):
        if obj.conductor and obj.conductor.usuario:
            return obj.conductor.usuario.get_full_name() or obj.conductor.usuario.email
        return None

    def get_tiene_foto(self, obj):
        return bool(obj.foto)

    def validate_rut(self, value):
        cleaned_rut = value.strip()
        existentes = Estudiante.objects.filter(rut=cleaned_rut)
        if self.instance:
            existentes = existentes.exclude(pk=self.instance.pk)
        if existentes.exists():
            raise serializers.ValidationError('Este RUT de estudiante ya está registrado.')
        return cleaned_rut

    def validate_foto(self, foto):
        if foto.size > self.MAX_FOTO_BYTES:
            raise serializers.ValidationError('La foto no puede superar los 5 MB.')
        try:
            imagen = Image.open(foto)
            formato = imagen.format
            ancho, alto = imagen.size
            imagen.verify()
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
            raise serializers.ValidationError('El archivo no es una imagen válida.')
        finally:
            foto.seek(0)
        if formato not in self.FORMATOS_PERMITIDOS:
            raise serializers.ValidationError('Solo se permiten imágenes JPEG, PNG o WebP.')
        if ancho * alto > self.MAX_FOTO_PIXELS:
            raise serializers.ValidationError('La resolución de la foto es demasiado alta.')
        return foto

    @staticmethod
    def _normalizar_foto(foto):
        """Re-codifica la imagen y elimina EXIF, incluida posible geolocalización."""
        foto.seek(0)
        with Image.open(foto) as imagen:
            imagen = ImageOps.exif_transpose(imagen)
            imagen.load()
            if imagen.mode in ('RGBA', 'LA'):
                fondo = Image.new('RGB', imagen.size, 'white')
                fondo.paste(imagen, mask=imagen.getchannel('A'))
                imagen = fondo
            elif imagen.mode != 'RGB':
                imagen = imagen.convert('RGB')
            buffer = BytesIO()
            imagen.save(buffer, format='JPEG', quality=88, optimize=True)
            return ContentFile(buffer.getvalue(), name='foto.jpg')

    def create(self, validated_data):
        foto = validated_data.pop('foto', None)
        estudiante = Estudiante(**validated_data)
        if foto:
            estudiante.foto.save('foto.jpg', self._normalizar_foto(foto), save=False)
        estudiante.save()
        return estudiante


class EstudianteUpdateSerializer(serializers.ModelSerializer):
    """Campos que un apoderado puede actualizar; RUT y foto quedan excluidos."""
    class Meta:
        model = Estudiante
        fields = [
            'nombre', 'apellido', 'fecha_nacimiento', 'colegio', 'curso',
            'direccion_principal', 'comuna', 'region', 'latitud', 'longitud', 'ubicacion_confirmada',
            'direccion_alternativa', 'persona_autorizada', 'rut_persona_autorizada'
        ]

    def validate(self, attrs):
        if 'rut' in self.initial_data:
            raise serializers.ValidationError({
                'rut': 'El RUT del estudiante no puede modificarse.'
            })

        instance = self.instance
        latitud = attrs.get('latitud', getattr(instance, 'latitud', None))
        longitud = attrs.get('longitud', getattr(instance, 'longitud', None))
        direccion = attrs.get('direccion_principal', getattr(instance, 'direccion_principal', ''))
        ubicacion_confirmada = attrs.get(
            'ubicacion_confirmada',
            getattr(instance, 'ubicacion_confirmada', False),
        )

        errors = {}
        if (latitud is None) != (longitud is None):
            errors['ubicacion'] = 'La latitud y longitud deben registrarse juntas.'
        if latitud is not None and not -90 <= latitud <= 90:
            errors['latitud'] = 'La latitud debe estar entre -90 y 90.'
        if longitud is not None and not -180 <= longitud <= 180:
            errors['longitud'] = 'La longitud debe estar entre -180 y 180.'

        if instance and 'direccion_principal' in attrs:
            nueva = (attrs.get('direccion_principal') or '').strip()
            anterior = (instance.direccion_principal or '').strip()
            if nueva != anterior and 'latitud' not in attrs and 'longitud' not in attrs:
                attrs['ubicacion_confirmada'] = False
                ubicacion_confirmada = False

        if ubicacion_confirmada and (
            not (direccion or '').strip() or latitud is None or longitud is None
        ):
            errors['ubicacion_confirmada'] = (
                'Para confirmar la ubicación debes seleccionar una dirección válida y guardar sus coordenadas.'
            )

        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class FCMTokenSerializer(serializers.ModelSerializer):
    class Meta:
        model = FCMToken
        fields = ['id', 'token', 'device_name', 'is_active', 'created_at', 'updated_at']
        read_only_fields = ['id', 'is_active', 'created_at', 'updated_at']


class NotificacionSerializer(serializers.ModelSerializer):
    estudiante_nombre = serializers.SerializerMethodField()

    class Meta:
        model = Notificacion
        fields = [
            'id', 'titulo', 'mensaje', 'tipo', 'leido',
            'creado_en', 'estudiante', 'estudiante_nombre'
        ]
        read_only_fields = ['id', 'creado_en']

    def get_estudiante_nombre(self, obj):
        if obj.estudiante:
            return f"{obj.estudiante.nombre} {obj.estudiante.apellido}".strip()
        return None
