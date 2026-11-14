import { Coordenada, distanciaHastaParada, ubicarConRespaldo, ubicarEnTrazado } from './trazado.util';

/** Un grado de latitud son ~111 km: 0.0001° ≈ 11 m. */
const M = 0.0001 / 11.132;

describe('trazado.util', () => {
  // Avenida doble: el furgón va 300 m al norte por un lado, hace la vuelta en U
  // y vuelve 300 m al sur por el otro lado, separado 20 m.
  const ida: Coordenada[] = [[0, 0], [300 * M, 0]];
  const vuelta: Coordenada[] = [[300 * M, 20 * M], [0, 20 * M]];
  const trazado: Coordenada[] = [...ida, ...vuelta];
  // La parada (el colegio) está al otro lado de la avenida, a la altura de los 100 m.
  const colegio: Coordenada = [100 * M, 20 * M];

  it('mide la llegada por el camino: pasar enfrente no es llegar', () => {
    const enfrente = ubicarEnTrazado(trazado, [100 * M, 0], 0)!;
    const llegada = distanciaHastaParada(trazado, enfrente, colegio)!;
    // Le faltan 200 m de ida, la vuelta en U de 20 m y 200 m de vuelta.
    expect(llegada.metros).toBeGreaterThan(400);
  });

  it('en plena vuelta en U todavía no llega', () => {
    const enLaU = ubicarEnTrazado(trazado, [300 * M, 10 * M], 0)!;
    expect(distanciaHastaParada(trazado, enLaU, colegio)!.metros).toBeGreaterThan(190);
  });

  it('al pasar por la parada del lado correcto, la distancia es casi cero', () => {
    const encima = ubicarEnTrazado(trazado, [101 * M, 20 * M], 2)!;
    expect(distanciaHastaParada(trazado, encima, colegio)!.metros).toBeLessThan(2);
  });

  it('encuentra al furgón aunque haya avanzado más que la búsqueda normal', () => {
    const largo: Coordenada[] = Array.from({ length: 21 }, (_, i) => [i * 100 * M, 0] as Coordenada);
    // 1.500 m adelante: fuera de los 500 m que se revisan normalmente.
    const lejos = ubicarConRespaldo(largo, [1500 * M, 0], 0, 50)!;
    expect(lejos.distancia).toBeLessThan(1);
    expect(lejos.indice).toBeGreaterThanOrEqual(14);
  });
});
