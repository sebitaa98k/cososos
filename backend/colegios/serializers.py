"""Colegios y sedes."""
from rest_framework import serializers

from usuarios.models import Colegio, Sede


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
        # `activo` solo cambia con Desactivar y la Papelera, que revisan que el colegio esté vacío.
        read_only_fields = ['id', 'activo', 'created_at', 'updated_at']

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


class SedeSerializer(serializers.ModelSerializer):
    colegio_nombre = serializers.ReadOnlyField(source='colegio.nombre')
    inspectores = serializers.SerializerMethodField()

    def validate_colegio(self, value):
        if value and not value.activo:
            raise serializers.ValidationError('El colegio seleccionado se encuentra desactivado y no admite nuevas asignaciones.')
        return value

    class Meta:
        model = Sede
        fields = [
            'id', 'colegio', 'colegio_nombre', 'nombre',
            'direccion', 'comuna', 'region', 'latitud', 'longitud', 'telefono',
            'activa', 'inspectores', 'created_at', 'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def get_inspectores(self, obj):
        """Inspectores de la sede: puede haber varios, para que siempre haya quien reciba."""
        return [
            {
                'id': relacion.delegado.usuario_id,
                'nombre': relacion.delegado.usuario.get_full_name() or relacion.delegado.usuario.email,
                'rut': relacion.delegado.rut,
            }
            for relacion in obj.inspectores.filter(activo=True).select_related('delegado__usuario')
        ]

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
