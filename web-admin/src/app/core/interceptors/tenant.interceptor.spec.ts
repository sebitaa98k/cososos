import { TestBed } from '@angular/core/testing';
import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';

import { AuthService } from '../services/auth.service';
import { ColegioService } from '../services/colegio.service';
import { tenantInterceptor } from './tenant.interceptor';

describe('tenantInterceptor', () => {
  let http: HttpClient;
  let httpMock: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([tenantInterceptor])),
        provideHttpClientTesting(),
        {
          provide: AuthService,
          useValue: {
            getToken: () => 'token-invalido-almacenado',
            currentUser: () => null
          }
        },
        {
          provide: ColegioService,
          useValue: { selectedColegioId: () => null }
        }
      ]
    });
    http = TestBed.inject(HttpClient);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => httpMock.verify());

  it('no envía Authorization al login administrativo público', () => {
    const url = 'http://127.0.0.1:8000/api/auth/login-admin/';
    http.post(url, {}).subscribe();

    const request = httpMock.expectOne(url);
    expect(request.request.headers.has('Authorization')).toBe(false);
    request.flush({});
  });

  it('continúa enviando Authorization a endpoints protegidos', () => {
    const url = 'http://127.0.0.1:8000/api/dashboard/stats/';
    http.get(url).subscribe();

    const request = httpMock.expectOne(url);
    expect(request.request.headers.get('Authorization')).toBe(
      'Token token-invalido-almacenado'
    );
    request.flush({});
  });
});
