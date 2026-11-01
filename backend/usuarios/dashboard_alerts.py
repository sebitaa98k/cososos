"""Reglas compartidas para las alertas operacionales del Dashboard."""
import math

from django.db.models import Exists, OuterRef

from .models import PersonaAutorizada, Ruta


ESTADOS_RUTA_OPERACIONAL = ('activa', 'en_ruta')
EMBEDDING_FACIAL_DIMENSION = 128


def embedding_facial_valido(embedding):
    """Acepta exclusivamente el vector numérico finito esperado por SFace."""
    return (
        isinstance(embedding, list)
        and len(embedding) == EMBEDDING_FACIAL_DIMENSION
        and all(
            isinstance(valor, (int, float))
            and not isinstance(valor, bool)
            and math.isfinite(valor)
            for valor in embedding
        )
    )


def anotar_estado_alertas_estudiantes(queryset):
    """Añade las relaciones que comparten Dashboard y listado de estudiantes."""
    rutas_operacionales = Ruta.objects.filter(
        estudiantes=OuterRef('pk'),
        colegio_id=OuterRef('colegio_id'),
        estado__in=ESTADOS_RUTA_OPERACIONAL,
        conductor_perfil__isnull=False,
    )
    autorizados_activos = PersonaAutorizada.objects.filter(
        estudiante=OuterRef('pk'),
        colegio_id=OuterRef('colegio_id'),
        activa=True,
    )
    return queryset.annotate(
        tiene_conductor_operacional=Exists(rutas_operacionales),
        tiene_persona_autorizada_activa=Exists(autorizados_activos),
    )


def datos_entrega_completos(estudiante):
    tiene_autorizado = getattr(estudiante, 'tiene_persona_autorizada_activa', None)
    if tiene_autorizado is None:
        tiene_autorizado = estudiante.personas_autorizadas.filter(
            activa=True,
            colegio_id=estudiante.colegio_id,
        ).exists()
    return bool(
        tiene_autorizado
        and (estudiante.direccion_principal or '').strip()
        and estudiante.ubicacion_confirmada
        and estudiante.latitud is not None
        and estudiante.longitud is not None
    )

