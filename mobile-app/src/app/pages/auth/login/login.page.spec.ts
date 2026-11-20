import { of, throwError } from 'rxjs';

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
    const navController = { navigateRoot: jasmine.createSpy('navigateRoot').and.resolveTo(true) };
    const notificationService = {
      iniciarPolling: jasmine.createSpy('iniciarPolling')
    };
    const feedback = {
      show: jasmine.createSpy('show').and.resolveTo()
    };
    const page = new LoginPage(
      { queryParams: of({ rol: 'apoderado' }) } as any,
      authService as any,
      pushService as any,
      notificationService as any,
      feedback as any,
      navController as any,
      {} as any,
      {} as any
    );
    page.email = 'apoderado@example.com';
    page.password = 'Password123!';

    await page.onSubmit();
    await Promise.resolve();

    expect(pushService.inicializarPushNotifications).toHaveBeenCalled();
    expect(notificationService.iniciarPolling).toHaveBeenCalled();
  });

  function paginaConError(error: any): LoginPage {
    const authService = {
      login: jasmine.createSpy('login').and.returnValue(throwError(() => error)),
      logout: jasmine.createSpy('logout')
    };
    const page = new LoginPage(
      { queryParams: of({ rol: 'apoderado' }) } as any,
      authService as any,
      {} as any,
      {} as any,
      { show: jasmine.createSpy('show').and.resolveTo() } as any,
      {} as any,
      {} as any,
      {} as any
    );
    page.email = 'apoderado@example.com';
    page.password = 'Password123!';
    return page;
  }

  // Prueba de uso SIN-01: en modo avión la app decía "contraseña incorrecta".
  it('sin conexión con el servidor no dice que la contraseña está mal', async () => {
    const page = paginaConError({ status: 0 });
    await page.onSubmit();
    await Promise.resolve();
    expect(page.errorMensaje).toContain('No hay conexión con el servidor');
  });

  it('con credenciales incorrectas sí lo dice', async () => {
    const page = paginaConError({ status: 400, error: { message: 'Error en inicio de sesión.' } });
    await page.onSubmit();
    await Promise.resolve();
    expect(page.errorMensaje).toBe('Correo electrónico o contraseña incorrectos.');
  });
});
