"""Vigila la posición del furgón en el servidor mientras corre la prueba de GPS.

Lee cada 2 segundos la última posición guardada de la ruta de conductor1. Es la misma que muestran
el mapa del panel web y el seguimiento del apoderado. Guarda una tabla (CSV) y un resumen.
Se detiene cuando aparece el archivo "detener" en la carpeta de salida (lo crea correr.ps1).

Uso: python gps_vigilar.py <carpeta_salida>
"""
import csv
import math
import os
import sqlite3
import sys
import time
from datetime import datetime

BD = os.path.join(os.path.dirname(__file__), '..', '..', 'backend', 'db.sqlite3')
salida = sys.argv[1]
os.makedirs(salida, exist_ok=True)
detener = os.path.join(salida, 'detener')

conexion = sqlite3.connect(BD)
ruta_id, nombre = conexion.execute(
    """SELECT r.id, r.nombre FROM usuarios_ruta r
       JOIN usuarios_perfilconductor p ON p.id = r.conductor_perfil_id
       JOIN usuarios_usuario u ON u.id = p.usuario_id
       WHERE u.email = 'conductor1@prueba.cl' AND r.sentido = 'hacia_colegio'""").fetchone()


def distancia_m(a, b):
    lat = math.radians((a[0] + b[0]) / 2)
    return math.hypot((b[0] - a[0]) * 111320, (b[1] - a[1]) * 111320 * math.cos(lat))


filas, anterior = [], None
inicio = time.time()
while not os.path.exists(detener) and time.time() - inicio < 900:
    lat, lng, estado, actualizada = conexion.execute(
        'SELECT ultima_latitud, ultima_longitud, estado, ubicacion_actualizada_en FROM usuarios_ruta WHERE id = ?',
        (ruta_id,)).fetchone()
    if lat is not None and lng is not None:
        punto = (float(lat), float(lng))
        if punto != anterior:
            filas.append([datetime.now().strftime('%H:%M:%S'), punto[0], punto[1], estado, actualizada])
            anterior = punto
    time.sleep(2)

with open(os.path.join(salida, 'gps_posiciones.csv'), 'w', newline='', encoding='utf-8') as f:
    escritor = csv.writer(f)
    escritor.writerow(['hora', 'latitud', 'longitud', 'estado_ruta', 'actualizada_en_servidor'])
    escritor.writerows(filas)

recorrido = sum(distancia_m((filas[i][1], filas[i][2]), (filas[i + 1][1], filas[i + 1][2])) for i in range(len(filas) - 1))
aprobada = len(filas) >= 5 and recorrido >= 100
resumen = [
    f'Ruta: {nombre} (id {ruta_id})',
    f'Posiciones distintas recibidas por el servidor: {len(filas)}',
    f'Distancia recorrida según esas posiciones: {recorrido:.0f} m',
    f'Primera posición: {filas[0][:3] if filas else "-"}',
    f'Última posición: {filas[-1][:3] if filas else "-"}',
    'Criterio: al menos 5 posiciones distintas y 100 m recorridos.',
    f'RESULTADO: {"APROBADA" if aprobada else "FALLÓ"}',
]
with open(os.path.join(salida, 'gps_resumen.txt'), 'w', encoding='utf-8') as f:
    f.write('\n'.join(resumen) + '\n')
print('\n'.join(resumen))
sys.exit(0 if aprobada else 1)
