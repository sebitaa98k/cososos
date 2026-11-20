"""Deja lista la ruta de conductor1 para la prueba de GPS: sin iniciar y con el simulador activo.

Lo ejecuta correr.ps1 antes de la prueba 12 con:
  python manage.py shell -c "exec(open(r'...gps_preparar_ruta.py', encoding='utf-8').read())"
Es preparación de datos de prueba: equivale a que el administrador reinicie la ruta y active la simulación.
"""
from usuarios.models import Ruta

ruta = Ruta.objects.get(conductor_perfil__usuario__email='conductor1@prueba.cl', sentido='hacia_colegio')
ruta.estado = 'activa'
ruta.iniciada_en = None
ruta.finalizada_en = None
ruta.reparto_iniciado_en = None
ruta.simulacion_activa = True
ruta.ultima_latitud = None
ruta.ultima_longitud = None
ruta.save()
for relacion in ('paradas_completadas', 'estudiantes_ausentes', 'estudiantes_entregados', 'estudiantes_abordados',
                 'estudiantes_llamados', 'estudiantes_no_recibidos'):
    getattr(ruta, relacion).clear()
print(f'Ruta lista para la prueba de GPS: "{ruta.nombre}" (id {ruta.id}), simulador activo.')
