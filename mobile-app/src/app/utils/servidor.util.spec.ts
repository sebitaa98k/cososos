import { environment } from '../../environments/environment';
import { aplicarServidor, normalizarServidor } from './servidor.util';

describe('servidor.util', () => {
  it('completa lo que escribe el usuario', () => {
    expect(normalizarServidor('192.168.43.20')).toBe('http://192.168.43.20:8000');
    expect(normalizarServidor(' 192.168.43.20:9000 ')).toBe('http://192.168.43.20:9000');
    expect(normalizarServidor('http://192.168.43.20:8000/api/')).toBe('http://192.168.43.20:8000');
    expect(normalizarServidor('https://demo.example.com')).toBe('https://demo.example.com');
  });

  it('rechaza lo que no es una dirección', () => {
    expect(normalizarServidor('')).toBeNull();
    expect(normalizarServidor('no es una ip')).toBeNull();
  });

  it('dirige el backend y la Geo API al servidor elegido', () => {
    const base = 'http://192.168.43.20:8000';
    expect(aplicarServidor(`${environment.apiUrl}/rutas/mi-ruta/`, base))
      .toBe('http://192.168.43.20:8000/api/rutas/mi-ruta/');
    expect(aplicarServidor(`${environment.geoApiUrl}/ruta`, base))
      .toBe('http://192.168.43.20:3000/api/geo/ruta');
  });

  it('no toca otras direcciones ni actúa sin servidor elegido', () => {
    const base = 'http://192.168.43.20:8000';
    expect(aplicarServidor('https://tile.openstreetmap.org/1/1/1.png', base))
      .toBe('https://tile.openstreetmap.org/1/1/1.png');
    expect(aplicarServidor(`${environment.apiUrl}/x/`, null)).toBe(`${environment.apiUrl}/x/`);
  });
});
