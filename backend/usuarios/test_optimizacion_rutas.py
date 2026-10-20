import random
from itertools import permutations

from django.test import SimpleTestCase

from .optimizacion_rutas import _largo, distancia_km, ordenar_paradas

# Coordenadas aproximadas del caso real: conductor en Conchalí, colegio en Quilicura.
CONDUCTOR_CONCHALI = (-33.3830, -70.6750)
COLEGIO_QUILICURA = (-33.3650, -70.7450)
JAIMEMA_QUILICURA = ('Jaimema', (-33.3600, -70.7350))
WARIPOLO_CONCHALI = ('Waripolo', (-33.3780, -70.6680))
SEBA_QUILICURA = ('Seba', (-33.3500, -70.7200))


class OrdenarParadasTests(SimpleTestCase):
    def test_parte_por_el_nino_mas_cercano_al_conductor(self):
        orden = ordenar_paradas(
            [JAIMEMA_QUILICURA, WARIPOLO_CONCHALI, SEBA_QUILICURA],
            origen=CONDUCTOR_CONCHALI,
            destino=COLEGIO_QUILICURA,
        )
        # Primero el de Conchalí (al lado del furgón) y al final el más cercano al colegio.
        self.assertEqual(orden, ['Waripolo', 'Seba', 'Jaimema'])

    def test_orden_exacto_coincide_con_fuerza_bruta(self):
        generador = random.Random(7)
        for _ in range(20):
            puntos = [
                (i, (-33.45 + generador.uniform(-0.1, 0.1), -70.65 + generador.uniform(-0.1, 0.1)))
                for i in range(generador.randint(2, 7))
            ]
            origen = (-33.45, -70.65)
            destino = (-33.40, -70.70)
            coordenadas = [p[1] for p in puntos]
            mejor = min(
                _largo(list(orden), coordenadas, origen, destino)
                for orden in permutations(range(len(puntos)))
            )
            obtenido = ordenar_paradas(puntos, origen=origen, destino=destino)
            self.assertAlmostEqual(_largo(obtenido, coordenadas, origen, destino), mejor, places=6)

    def test_muchas_paradas_usa_aproximacion_y_visita_todas(self):
        generador = random.Random(3)
        puntos = [
            (i, (-33.45 + generador.uniform(-0.1, 0.1), -70.65 + generador.uniform(-0.1, 0.1)))
            for i in range(15)
        ]
        orden = ordenar_paradas(puntos, origen=(-33.45, -70.65), destino=(-33.40, -70.70))
        self.assertEqual(sorted(orden), list(range(15)))

    def test_distancia_haversine_razonable(self):
        # Conchalí - Quilicura en línea recta: unos 7 km.
        self.assertTrue(5 < distancia_km(CONDUCTOR_CONCHALI, COLEGIO_QUILICURA) < 9)
