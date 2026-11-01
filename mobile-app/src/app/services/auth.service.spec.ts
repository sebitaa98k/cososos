import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';

import { environment } from '../../environments/environment';
import { AuthService } from './auth.service';

describe('AuthService integration contracts', () => {
  let service: AuthService;
  let httpMock: HttpTestingController;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()]
    });
    service = TestBed.inject(AuthService);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    httpMock.verify();
    localStorage.clear();
  });

  it('actualiza el perfil propio del apoderado y guarda la respuesta autenticada', () => {
    service.actualizarPerfilApoderado({ first_name: 'Elena', telefono: '+56912345678' }).subscribe();

    const request = httpMock.expectOne(`${environment.apiUrl}/apoderados/perfil/`);
    expect(request.request.method).toBe('PATCH');
    expect(request.request.body).toEqual({ first_name: 'Elena', telefono: '+56912345678' });
    request.flush({
      message: 'Perfil actualizado correctamente.',
      usuario: { id: 7, email: 'elena@example.com', first_name: 'Elena', last_name: '', rol: 'apoderado' }
    });

    expect(JSON.parse(localStorage.getItem('user') || '{}').first_name).toBe('Elena');
  });
});
