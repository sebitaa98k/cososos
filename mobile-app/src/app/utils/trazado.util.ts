export type Coordenada = [number, number];

export interface PosicionEnTrazado {
  /** Tramo del trazado (entre el punto `indice` y el siguiente) donde está el furgón. */
  indice: number;
  /** Punto del tramo más cercano al furgón. */
  punto: Coordenada;
  /** Distancia en metros entre el furgón y el trazado. */
  distancia: number;
}

const METROS_POR_GRADO = 111_320;
/** Hasta dónde se busca hacia adelante: evita saltar a un tramo posterior que pasa por la misma calle. */
const BUSQUEDA_ADELANTE_METROS = 500;

/** Proyección plana alrededor de `referencia`: precisa para distancias de pocos kilómetros. */
function enMetros(punto: Coordenada, referencia: Coordenada): [number, number] {
  const factor = Math.cos((referencia[0] * Math.PI) / 180);
  return [
    (punto[1] - referencia[1]) * METROS_POR_GRADO * factor,
    (punto[0] - referencia[0]) * METROS_POR_GRADO
  ];
}

/**
 * Ubica al furgón sobre el trazado, buscando solo desde el tramo en que ya iba hacia adelante,
 * para que la línea recorrida no vuelva a aparecer.
 */
export function ubicarEnTrazado(trazado: Coordenada[], posicion: Coordenada, desde: number): PosicionEnTrazado | null {
  let mejor: PosicionEnTrazado | null = null;
  let recorrido = 0;

  for (let i = Math.max(0, desde); i < trazado.length - 1; i++) {
    const inicio = trazado[i];
    const fin = trazado[i + 1];
    const [fx, fy] = enMetros(fin, inicio);
    const [px, py] = enMetros(posicion, inicio);
    const largo2 = fx * fx + fy * fy;
    const t = largo2 === 0 ? 0 : Math.min(1, Math.max(0, (px * fx + py * fy) / largo2));
    const distancia = Math.hypot(px - t * fx, py - t * fy);

    if (!mejor || distancia < mejor.distancia) {
      mejor = {
        indice: i,
        punto: [inicio[0] + t * (fin[0] - inicio[0]), inicio[1] + t * (fin[1] - inicio[1])],
        distancia
      };
    }

    recorrido += Math.sqrt(largo2);
    if (recorrido > BUSQUEDA_ADELANTE_METROS) break;
  }
  return mejor;
}

/** La línea que queda por recorrer, empezando en la posición del furgón. */
export function trazadoRestante(trazado: Coordenada[], posicion: PosicionEnTrazado): Coordenada[] {
  return [posicion.punto, ...trazado.slice(posicion.indice + 1)];
}

/** Distancia aproximada en metros entre dos puntos cercanos. */
export function distanciaMetros(a: Coordenada, b: Coordenada): number {
  const [x, y] = enMetros(b, a);
  return Math.hypot(x, y);
}

export interface Avance {
  punto: Coordenada;
  indice: number;
  /** Se llegó al final del trazado. */
  alFinal: boolean;
}

/** Avanza `metros` por el trazado desde `punto`, que está en el tramo `indice`. Lo usa el simulador de ruta. */
export function avanzarSobreTrazado(trazado: Coordenada[], indice: number, punto: Coordenada, metros: number): Avance {
  let actual = punto;
  let restante = metros;
  for (let i = Math.max(0, indice); i < trazado.length - 1; i++) {
    const fin = trazado[i + 1];
    const largo = distanciaMetros(actual, fin);
    if (largo >= restante) {
      const t = largo === 0 ? 0 : restante / largo;
      return {
        punto: [actual[0] + t * (fin[0] - actual[0]), actual[1] + t * (fin[1] - actual[1])],
        indice: i,
        alFinal: false
      };
    }
    restante -= largo;
    actual = fin;
  }
  return { punto: trazado[trazado.length - 1], indice: Math.max(0, trazado.length - 2), alFinal: true };
}
