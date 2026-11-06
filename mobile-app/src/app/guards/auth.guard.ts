import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { AuthService } from '../services/auth.service';

/** Pantalla principal de cada rol. */
export function rutaInicioDe(rol?: string | null): string {
  if (rol === 'apoderado') return '/apoderado/inicio';
  if (rol === 'conductor') return '/conductor/inicio';
  if (rol === 'delegado') return '/delegado/inicio';
  return '/home';
}

/** Con sesión iniciada no se vuelve a elegir usuario ni al login: se sale cerrando sesión. */
export const invitadoGuard: CanActivateFn = () => {
  const authService = inject(AuthService);
  const usuario = authService.getUsuario();
  if (!authService.getToken() || !usuario) return true;

  const inicio = rutaInicioDe(usuario.rol);
  return inicio === '/home' ? true : inject(Router).parseUrl(inicio);
};

export const authGuard: CanActivateFn = (route, state) => {
  const authService = inject(AuthService);
  const router = inject(Router);

  const token = authService.getToken();
  const usuario = authService.getUsuario();

  if (!token || !usuario) {
    router.navigate(['/login'], { replaceUrl: true });
    return false;
  }

  const requiredRole = route.data?.['rol'];
  if (requiredRole && usuario.rol !== requiredRole) {
    if (usuario.rol === 'apoderado') {
      router.navigate(['/apoderado/inicio'], { replaceUrl: true });
    } else if (usuario.rol === 'conductor') {
      router.navigate(['/conductor/inicio'], { replaceUrl: true });
    } else if (usuario.rol === 'delegado') {
      router.navigate(['/delegado/inicio'], { replaceUrl: true });
    } else {
      router.navigate(['/login'], { replaceUrl: true });
    }
    return false;
  }

  return true;
};
