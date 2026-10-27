import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';

import { AuthService } from './auth.service';
import { ContratoService } from './contrato.service';

describe('ContratoService', () => {
  let service: ContratoService;
  let httpMock: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        ContratoService,
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { getToken: () => 'token-contrato' } }
      ]
    });
    service = TestBed.inject(ContratoService);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => httpMock.verify());

  it('consulta el contrato vigente autenticado sin enviar apoderado_id', () => {
    service.obtenerContratoVigente().subscribe();

    const request = httpMock.expectOne(req =>
      req.url.endsWith('/apoderados/contrato-vigente/')
    );
    expect(request.request.method).toBe('GET');
    expect(request.request.headers.get('Authorization')).toBe('Token token-contrato');
    expect(request.request.params.has('apoderado_id')).toBeFalse();
    request.flush({});
  });
});
