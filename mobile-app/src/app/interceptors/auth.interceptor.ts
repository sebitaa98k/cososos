import { HttpInterceptorFn } from '@angular/common/http';
import { environment } from '../../environments/environment';

const PUBLIC_AUTH_PATHS = new Set([
  '/api/auth/login/',
  '/api/auth/login-admin/',
  '/api/auth/registro/',
  '/api/auth/registro-delegado/',
  '/api/auth/password-reset/',
  '/api/auth/password-reset/confirm/'
]);

export const esEndpointPublicoAuth = (url: string): boolean => {
  try {
    return PUBLIC_AUTH_PATHS.has(new URL(url, window.location.origin).pathname);
  } catch {
    return false;
  }
};

export const authInterceptor: HttpInterceptorFn = (req, next) => {
  const token = localStorage.getItem('auth_token');
  const esPeticionBackend = req.url.startsWith(environment.apiUrl);
  if (
    token &&
    esPeticionBackend &&
    !esEndpointPublicoAuth(req.url) &&
    !req.headers.has('Authorization')
  ) {
    const authReq = req.clone({
      headers: req.headers.set('Authorization', `Token ${token}`)
    });
    return next(authReq);
  }
  return next(req);
};
