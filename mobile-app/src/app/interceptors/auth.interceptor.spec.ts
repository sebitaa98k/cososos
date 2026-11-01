import { TestBed } from '@angular/core/testing';
import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';

import { environment } from '../../environments/environment';
import { authInterceptor } from './auth.interceptor';

describe('authInterceptor', () => {
  let http: HttpClient;
  let httpMock: HttpTestingController;

  beforeEach(() => {
    localStorage.setItem('auth_token', 'token-invalido-almacenado');
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting()
      ]
    });
    http = TestBed.inject(HttpClient);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    httpMock.verify();
    localStorage.clear();
  });

  it('no envía Authorization al login público', () => {
    http.post(`${environment.apiUrl}/auth/login/`, {}).subscribe();

    const request = httpMock.expectOne(`${environment.apiUrl}/auth/login/`);
    expect(request.request.headers.has('Authorization')).toBeFalse();
    request.flush({});
  });

  it('continúa enviando Authorization a endpoints protegidos', () => {
    http.get(`${environment.apiUrl}/dashboard/stats/`).subscribe();

    const request = httpMock.expectOne(`${environment.apiUrl}/dashboard/stats/`);
    expect(request.request.headers.get('Authorization')).toBe(
      'Token token-invalido-almacenado'
    );
    request.flush({});
  });
});
