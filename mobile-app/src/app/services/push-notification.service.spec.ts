import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Router } from '@angular/router';

import { AuthService } from './auth.service';
import { PushNotificationService } from './push-notification.service';

describe('PushNotificationService', () => {
  let service: PushNotificationService;
  let httpMock: HttpTestingController;
  let callbacks: Record<string, (value: any) => void>;
  let orden: string[];
  let pushMock: any;

  beforeEach(() => {
    callbacks = {};
    orden = [];
    localStorage.clear();
    pushMock = {
      checkPermissions: jasmine.createSpy('checkPermissions').and.resolveTo({ receive: 'prompt' }),
      requestPermissions: jasmine.createSpy('requestPermissions').and.resolveTo({ receive: 'granted' }),
      createChannel: jasmine.createSpy('createChannel').and.callFake(async () => { orden.push('createChannel'); }),
      register: jasmine.createSpy('register').and.callFake(async () => { orden.push('register'); }),
      addListener: jasmine.createSpy('addListener').and.callFake(
        async (evento: string, callback: (value: any) => void) => {
        orden.push(`listener:${evento}`);
        callbacks[evento] = callback;
        return { remove: jasmine.createSpy('remove').and.resolveTo() };
        }
      )
    };

    TestBed.configureTestingModule({
      providers: [
        PushNotificationService,
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: { getToken: () => 'token-sesion' } },
        { provide: Router, useValue: { navigate: jasmine.createSpy('navigate') } }
      ]
    });
    service = TestBed.inject(PushNotificationService);
    (service as any).capacitor = {
      isNativePlatform: () => true,
      getPlatform: () => 'android'
    };
    (service as any).pushNotifications = pushMock;
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => httpMock.verify());

  it('solicita permiso y configura listeners antes de register', async () => {
    await service.inicializarPushNotifications();

    expect(pushMock.requestPermissions).toHaveBeenCalled();
    expect(orden.filter(item => item.startsWith('listener:')).length).toBe(4);
    expect(orden.indexOf('listener:registration')).toBeLessThan(orden.indexOf('register'));
  });

  it('crea el canal de avisos de importancia alta antes de register (aviso flotante)', async () => {
    await service.inicializarPushNotifications();

    expect(pushMock.createChannel).toHaveBeenCalledWith(jasmine.objectContaining({ id: 'avisos_rutas', importance: 5 }));
    expect(orden.indexOf('createChannel')).toBeLessThan(orden.indexOf('register'));
  });

  it('es idempotente y no duplica listeners ni registros', async () => {
    await service.inicializarPushNotifications();
    await service.inicializarPushNotifications();

    expect(pushMock.addListener).toHaveBeenCalledTimes(4);
    expect(pushMock.register).toHaveBeenCalledTimes(1);
  });

  it('envia a Django el token entregado por FCM', async () => {
    await service.inicializarPushNotifications();
    callbacks['registration']({ value: 'fcm-dispositivo' });

    const request = httpMock.expectOne(req => req.url.endsWith('/notificaciones/fcm-token/'));
    expect(request.request.method).toBe('POST');
    expect(request.request.body.token).toBe('fcm-dispositivo');
    expect(localStorage.getItem('fcm_token')).toBe('fcm-dispositivo');
    request.flush({});
  });

  it('desactiva el token antes de limpiar el estado local', async () => {
    localStorage.setItem('fcm_token', 'fcm-logout');

    const cierre = service.cerrarSesionPush();
    const request = httpMock.expectOne(req => req.url.endsWith('/notificaciones/fcm-token/'));
    expect(request.request.method).toBe('DELETE');
    expect(request.request.body.token).toBe('fcm-logout');
    request.flush({});
    await cierre;

    expect(localStorage.getItem('fcm_token')).toBeNull();
    expect(service.getTokenActual()).toBeNull();
  });
});
