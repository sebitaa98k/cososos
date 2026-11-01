import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';

import { environment } from '../../environments/environment';
import { NotificationService } from './notification.service';

describe('NotificationService validacion institucional', () => {
  let service: NotificationService;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    service = TestBed.inject(NotificationService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('consulta el QR institucional conservando ruta y estudiante', () => {
    service.consultarValidacionInstitucional(10, 20, 'qr-firmado').subscribe();
    const req = http.expectOne(`${environment.apiUrl}/rutas/consultar-validacion-institucional/`);
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ ruta_id: 10, estudiante_id: 20, qr_payload: 'qr-firmado' });
    req.flush({ valido: true });
  });

  it('confirma un unico abordaje institucional', () => {
    service.confirmarAbordajeInstitucional(10, 20, 'qr-firmado').subscribe();
    const req = http.expectOne(`${environment.apiUrl}/rutas/confirmar-abordaje-institucional/`);
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({ ruta_id: 10, estudiante_id: 20, qr_payload: 'qr-firmado' });
    req.flush({ metodo_validacion: 'validacion_institucional' });
  });
});
