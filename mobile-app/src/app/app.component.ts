import { Component, OnInit, OnDestroy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { Router, RouterLink, RouterLinkActive } from '@angular/router';
import { Subscription } from 'rxjs';

import {
  IonApp,
  IonRouterOutlet,
  IonMenu,
  IonContent,
  IonMenuToggle,
  IonIcon,
  ToastController,
  MenuController
} from '@ionic/angular/standalone';
import { addIcons } from 'ionicons';
import {
  documentTextOutline,
  homeOutline,
  logOutOutline,
  navigateOutline,
  notificationsOutline,
  peopleOutline,
  personAddOutline,
  personOutline,
  qrCodeOutline,
  scanOutline,
  shieldCheckmarkOutline,
  warningOutline
} from 'ionicons/icons';

import { AuthService, Usuario } from './services/auth.service';
import { PushNotificationService } from './services/push-notification.service';
import { NotificationService, NotificacionItem } from './services/notification.service';
import { FeedbackService, FeedbackType } from './services/feedback.service';

interface BottomNavItem {
  label: string;
  icon: string;
  route: string;
  exact?: boolean;
  variant?: 'featured' | 'danger' | 'notifications';
}

const BOTTOM_NAV_BY_ROLE: Record<string, BottomNavItem[]> = {
  delegado: [
    { label: 'Inicio', icon: 'home-outline', route: '/delegado/inicio', exact: true },
    { label: 'Ruta', icon: 'navigate-outline', route: '/delegado/seguimiento' },
    { label: 'Mi QR', icon: 'qr-code-outline', route: '/delegado/mi-qr' },
    { label: 'Perfil', icon: 'person-outline', route: '/delegado/perfil' }
  ],
  apoderado: [
    { label: 'Inicio', icon: 'home-outline', route: '/apoderado/inicio', exact: true },
    { label: 'Mis hijos', icon: 'people-outline', route: '/apoderado/mis-hijos' },
    { label: 'Ruta', icon: 'navigate-outline', route: '/apoderado/seguimiento' },
    { label: 'Avisos', icon: 'notifications-outline', route: '/apoderado/notificaciones', variant: 'notifications' },
    { label: 'Perfil', icon: 'person-outline', route: '/apoderado/perfil' }
  ],
  conductor: [
    { label: 'Inicio', icon: 'home-outline', route: '/conductor/inicio', exact: true },
    { label: 'Ruta', icon: 'navigate-outline', route: '/conductor/ruta-activa' },
    { label: 'Facial', icon: 'scan-outline', route: '/conductor/escaneo-facial', variant: 'featured' },
    { label: 'Emergencia', icon: 'warning-outline', route: '/conductor/emergencia', variant: 'danger' },
    { label: 'Perfil', icon: 'person-outline', route: '/conductor/perfil' }
  ]
};

@Component({
  selector: 'app-root',
  templateUrl: 'app.component.html',
  styleUrls: ['app.component.scss'],
  standalone: true,
  imports: [
    CommonModule,
    RouterLink,
    RouterLinkActive,
    IonApp,
    IonRouterOutlet,
    IonMenu,
    IonContent,
    IonMenuToggle,
    IonIcon
  ]
})
export class AppComponent implements OnInit, OnDestroy {

  private alertSub?: Subscription;

  constructor(

    private authService: AuthService,
    private pushNotificationService: PushNotificationService,
    public notificationService: NotificationService,
    private router: Router,
    private toastController: ToastController,
    private feedback: FeedbackService,
    private menuController: MenuController
  ) {
    addIcons({
      documentTextOutline,
      homeOutline,
      logOutOutline,
      navigateOutline,
      notificationsOutline,
      peopleOutline,
      personAddOutline,
      personOutline,
      qrCodeOutline,
      scanOutline,
      shieldCheckmarkOutline,
      warningOutline
    });
  }

  ngOnInit() {
    if (this.estaAutenticado) {
      this.pushNotificationService.inicializarPushNotifications();
      this.notificationService.iniciarPolling();
    }

    // Escuchar alertas de notificaciones entrantes en tiempo real
    this.alertSub = this.notificationService.nuevaNotificacionAlert$.subscribe((notif: NotificacionItem) => {
      if (notif) {
        this.mostrarToastAlert(notif);
      }
    });
  }

  ngOnDestroy() {
    if (this.alertSub) {
      this.alertSub.unsubscribe();
    }
    this.notificationService.detenerPolling();
  }

  get usuario(): Usuario | null {
    return this.authService.getUsuario();
  }

  get estaAutenticado(): boolean {
    return !!this.authService.getToken();
  }

  get mostrarNavegacionAutenticada(): boolean {
    if (!this.estaAutenticado) return false;
    const ruta = this.router.url.split('?')[0].split('#')[0];
    const rutasPublicas = new Set([
      '/',
      '/home',
      '/login',
      '/registro',
      '/recuperar-password',
      '/delegado/registro',
    ]);
    return !rutasPublicas.has(ruta);
  }

  get bottomNavItems(): BottomNavItem[] {
    return BOTTOM_NAV_BY_ROLE[this.usuario?.rol || ''] || [];
  }

  get bottomNavLabel(): string {
    const rol = this.usuario?.rol || 'usuario';
    return `Navegación principal del ${rol}`;
  }

  async cerrarSesion() {
    this.notificationService.detenerPolling();
    await this.pushNotificationService.cerrarSesionPush();
    this.authService.logout();
    await this.menuController.close('main-menu');
    await this.mostrarToast('Has cerrado sesión correctamente.', 'success');
    this.router.navigate(['/login'], { replaceUrl: true });
  }

  private async mostrarToast(mensaje: string, color: 'success' | 'danger' | 'warning') {
    await this.feedback.show(mensaje, color as FeedbackType, 3000);
  }

  private async mostrarToastAlert(notif: NotificacionItem) {
    const colorAlert = notif.tipo === 'emergencia' ? 'danger' : 'primary';
    const toast = await this.toastController.create({
      header: notif.titulo,
      message: notif.mensaje,
      duration: 4500,
      color: colorAlert,
      position: 'top',
      buttons: [
        {
          text: 'Ver',
          handler: () => {
            this.router.navigate(['/apoderado/notificaciones']);
          }
        }
      ]
    });
    await toast.present();
  }

}
