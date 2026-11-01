import { of } from 'rxjs';

import { LoginPage } from './login.page';

describe('LoginPage', () => {
  it('inicializa Push Notifications despues de un login exitoso', async () => {
    const authService = {
      login: jasmine.createSpy('login').and.returnValue(of({
        token: 'token-sesion',
        message: 'OK',
        usuario: {
          id: 1, email: 'apoderado@example.com', first_name: 'Ana',
          last_name: 'Prueba', rol: 'apoderado'
        }
      })),
      logout: jasmine.createSpy('logout')
    };
    const pushService = {
      inicializarPushNotifications: jasmine.createSpy('inicializar').and.resolveTo()
    };
    const router = { navigate: jasmine.createSpy('navigate') };
    const notificationService = {
      iniciarPolling: jasmine.createSpy('iniciarPolling')
    };
    const feedback = {
      show: jasmine.createSpy('show').and.resolveTo()
    };
    const page = new LoginPage(
      { queryParams: of({ rol: 'apoderado' }) } as any,
      router as any,
      authService as any,
      pushService as any,
      notificationService as any,
      feedback as any,
      { back: jasmine.createSpy('back') } as any
    );
    page.email = 'apoderado@example.com';
    page.password = 'Password123!';

    await page.onSubmit();
    await Promise.resolve();

    expect(pushService.inicializarPushNotifications).toHaveBeenCalled();
    expect(notificationService.iniciarPolling).toHaveBeenCalled();
  });
});
