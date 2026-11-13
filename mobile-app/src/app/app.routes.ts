import { Routes } from '@angular/router';
import { authGuard, cambioPasswordGuard, invitadoGuard, terminosGuard } from './guards/auth.guard';
import { accionFacialGuard } from './guards/accion-facial.guard';

export const routes: Routes = [
  // =========================
  // PANTALLA INICIAL
  // =========================
  {
    path: '',
    redirectTo: 'home',
    pathMatch: 'full',
  },

  // =========================
  // HOME
  // =========================
  {
    path: 'home',
    canActivate: [invitadoGuard],
    loadComponent: () =>
      import('./home/home.page')
        .then((m) => m.HomePage),
  },

  // =========================
  // AUTENTICACIÓN
  // =========================
  {
    path: 'login',
    canActivate: [invitadoGuard],
    loadComponent: () =>
      import('./pages/auth/login/login.page')
        .then((m) => m.LoginPage),
  },

  {
    path: 'registro',
    loadComponent: () =>
      import('./pages/auth/registro/registro.page')
        .then((m) => m.RegistroPage),
  },

  {
    path: 'cambiar-password',
    canActivate: [cambioPasswordGuard],
    loadComponent: () =>
      import('./pages/auth/cambiar-password/cambiar-password.page')
        .then((m) => m.CambiarPasswordPage),
  },

  {
    path: 'terminos',
    canActivate: [terminosGuard],
    loadComponent: () =>
      import('./pages/auth/terminos/terminos.page')
        .then((m) => m.TerminosPage),
  },

  {
    path: 'recuperar-password',
    loadComponent: () =>
      import('./pages/auth/recuperar-password/recuperar-password.page')
        .then((m) => m.RecuperarPasswordPage),
  },

  // =========================
  // APODERADO
  // =========================
  {
    path: 'apoderado/inicio',
    canActivate: [authGuard],
    data: { rol: 'apoderado' },
    loadComponent: () =>
      import('./pages/apoderado/inicio/inicio.page')
        .then((m) => m.InicioPage),
  },

  {
    path: 'apoderado/perfil',
    canActivate: [authGuard],
    data: { rol: 'apoderado' },
    loadComponent: () =>
      import('./pages/apoderado/perfil/perfil.page')
        .then((m) => m.PerfilPage),
  },

  {
    path: 'apoderado/notificaciones',
    canActivate: [authGuard],
    data: { rol: 'apoderado' },
    loadComponent: () =>
      import('./pages/apoderado/notificaciones/notificaciones.page')
        .then((m) => m.NotificacionesPage),
  },

  {
    path: 'apoderado/mis-hijos',
    canActivate: [authGuard],
    data: { rol: 'apoderado' },
    loadComponent: () =>
      import('./pages/apoderado/mis-hijos/mis-hijos.page')
        .then((m) => m.MisHijosPage),
  },

  {
    path: 'apoderado/detalle-hijo',
    canActivate: [authGuard],
    data: { rol: 'apoderado' },
    loadComponent: () =>
      import('./pages/apoderado/detalle-hijo/detalle-hijo.page')
        .then((m) => m.DetalleHijoPage),
  },

  {
    path: 'apoderado/seguimiento',
    canActivate: [authGuard],
    data: { rol: 'apoderado' },
    loadComponent: () =>
      import('./pages/apoderado/seguimiento/seguimiento.page')
        .then((m) => m.SeguimientoPage),
  },
  {
    path: 'apoderado/mi-qr',
    canActivate: [authGuard],
    data: { rol: 'apoderado' },
    loadComponent: () =>
      import('./pages/apoderado/mi-qr/mi-qr.page')
        .then(m => m.MiQrPage)
  },
  {
    path: 'apoderado/contrato',
    canActivate: [authGuard],
    data: { rol: 'apoderado' },
    loadComponent: () =>
      import('./pages/apoderado/contrato/contrato.page')
        .then((m) => m.ContratoPage),
  },

  {
    path: 'agregar-hijo',
    canActivate: [authGuard],
    data: { rol: 'apoderado' },
    loadComponent: () =>
      import('./pages/apoderado/agregar-hijo/agregar-hijo.page')
        .then(m => m.AgregarHijoPage)
  },

  // =========================
  // CONDUCTOR
  // =========================
  {
    path: 'conductor/inicio',
    canActivate: [authGuard],
    data: { rol: 'conductor' },
    loadComponent: () =>
      import('./pages/conductor/inicio/inicio.page')
        .then((m) => m.InicioPage),
  },

  {
    path: 'conductor/ruta-activa',
    canActivate: [authGuard],
    data: { rol: 'conductor' },
    loadComponent: () =>
      import('./pages/conductor/ruta-activa/ruta-activa.page')
        .then((m) => m.RutaActivaPage),
  },

  {
    path: 'conductor/emergencia',
    canActivate: [authGuard],
    data: { rol: 'conductor' },
    loadComponent: () =>
      import('./pages/conductor/emergencia/emergencia.page')
        .then((m) => m.EmergenciaPage),
  },

  {
    path: 'conductor/escanear-qr',
    canActivate: [authGuard],
    data: { rol: 'conductor' },
    loadComponent: () =>
      import('./pages/conductor/escanear-qr/escanear-qr.page')
        .then((m) => m.EscanearQrPage),
  },

  {
    path: 'conductor/escaneo-facial',
    canActivate: [authGuard, accionFacialGuard],
    data: { rol: 'conductor' },
    loadComponent: () =>
      import('./pages/conductor/escaneo-facial/escaneo-facial.page')
        .then((m) => m.EscaneoFacialPage),
  },

  {
    path: 'conductor/perfil',
    canActivate: [authGuard],
    data: { rol: 'conductor' },
    loadComponent: () =>
      import('./pages/conductor/perfil/perfil.page')
        .then((m) => m.PerfilPage),
  },

  // =========================
  // DELEGADO AUTORIZADO
  // =========================
  {
    path: 'delegado/registro',
    loadComponent: () =>
      import('./pages/delegado/registro/registro.page')
        .then((m) => m.RegistroDelegadoPage),
  },
  {
    path: 'delegado/inicio',
    canActivate: [authGuard],
    data: { rol: 'delegado' },
    loadComponent: () =>
      import('./pages/delegado/inicio/inicio.page')
        .then((m) => m.InicioDelegadoPage),
  },
  {
    path: 'delegado/mi-qr',
    canActivate: [authGuard],
    data: { rol: 'delegado' },
    loadComponent: () =>
      import('./pages/delegado/mi-qr/mi-qr.page')
        .then((m) => m.MiQrDelegadoPage),
  },
  {
    path: 'delegado/seguimiento',
    canActivate: [authGuard],
    data: { rol: 'delegado' },
    loadComponent: () =>
      import('./pages/delegado/seguimiento/seguimiento.page')
        .then((m) => m.SeguimientoDelegadoPage),
  },
  {
    // Misma bandeja que el apoderado: el backend entrega a cada rol solo sus avisos.
    path: 'delegado/notificaciones',
    canActivate: [authGuard],
    data: { rol: 'delegado' },
    loadComponent: () =>
      import('./pages/apoderado/notificaciones/notificaciones.page')
        .then((m) => m.NotificacionesPage),
  },
  {
    path: 'delegado/perfil',
    canActivate: [authGuard],
    data: { rol: 'delegado' },
    loadComponent: () =>
      import('./pages/delegado/perfil/perfil.page')
        .then((m) => m.PerfilDelegadoPage),
  },
];