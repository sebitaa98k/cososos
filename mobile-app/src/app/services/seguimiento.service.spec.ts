import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';

import { AuthService } from './auth.service';
import { SeguimientoService } from './seguimiento.service';

describe('SeguimientoService', () => {
  let service: SeguimientoService;
  let httpMock: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        SeguimientoService,
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { getToken: () => 'token-prueba' } }
      ]
    });
    service = TestBed.inject(SeguimientoService);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => httpMock.verify());

  it('envia estudiante_id al solicitar el seguimiento de un hijo', () => {
    service.obtenerSeguimiento(42).subscribe();

    const request = httpMock.expectOne(req =>
      req.url.endsWith('/seguimiento/') && req.params.get('estudiante_id') === '42'
    );
    expect(request.request.method).toBe('GET');
    expect(request.request.headers.get('Authorization')).toBe('Token token-prueba');
    request.flush({});
  });

  it('mantiene la consulta sin parametro para un unico hijo', () => {
    service.obtenerSeguimiento().subscribe();

    const request = httpMock.expectOne(req =>
      req.url.endsWith('/seguimiento/') && !req.params.has('estudiante_id')
    );
    expect(request.request.method).toBe('GET');
    request.flush({});
  });
});
