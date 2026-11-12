"""Furgones."""
from rest_framework import serializers

from usuarios.models import Furgon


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
