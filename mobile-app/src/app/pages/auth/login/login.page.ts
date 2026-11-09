import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';

import {
  IonContent,
  IonInput,
  IonInputPasswordToggle,
  IonItem,
  IonButton,
  IonSpinner,
  IonIcon,
  NavController
} from '@ionic/angular/standalone';

import { addIcons } from 'ionicons';
import {
  personOutline,
  lockClosedOutline,
  arrowBackOutline
} from 'ionicons/icons';

import { AuthService } from '../../../services/auth.service';
import { PushNotificationService } from '../../../services/push-notification.service';
import { NotificationService } from '../../../services/notification.service';
import { FeedbackService, FeedbackType } from '../../../services/feedback.service';
import { rutaInicioDe } from '../../../guards/auth.guard';

addIcons({
  personOutline,
  lockClosedOutline,
  arrowBackOutline
});

@Component({
  selector: 'app-login',
  templateUrl: './login.page.html',
  styleUrls: ['./login.page.scss'],
  standalone: true,
  imports: [
    CommonModule,
    FormsModule,
    RouterLink,
    IonContent,
    IonInput,
    IonInputPasswordToggle,
    IonItem,
    IonButton,
    IonSpinner,
    IonIcon
  ]
})
export class LoginPage implements OnInit {

  rol: string = 'apoderado';

  email: string = '';
  password: string = '';

  cargando: boolean = false;
  errorMensaje: string = '';

  constructor(
    private route: ActivatedRoute,
    private authService: AuthService,
    private pushNotificationService: PushNotificationService,
    private notificationService: NotificationService,
    private feedback: FeedbackService,
    private navController: NavController
  ) {
      addIcons({arrowBackOutline,personOutline,lockClosedOutline});}

  ngOnInit() {

    this.route.queryParams.subscribe(params => {

      if (params['rol']) {
        this.rol = params['rol'];
      }

    });

  }

  // Ionic puede reutilizar la página: nunca debe mostrar datos de la sesión anterior.
  ionViewWillEnter() {
    this.limpiarCredenciales();
  }

  private limpiarCredenciales() {
    this.email = '';
    this.password = '';
    this.errorMensaje = '';
  }

  async onSubmit() {

    this.errorMensaje = '';

    if (!this.email.trim() || !this.password) {

      this.errorMensaje =
        'Por favor ingresa tu correo y contraseña.';

      await this.mostrarToast(
        this.errorMensaje,
        'warning'
      );

      return;
    }

    this.cargando = true;

    this.authService.login(
      this.email,
      this.password
    ).subscribe({

      next: async (res) => {

        this.cargando = false;

        if (this.rol && res.usuario.rol !== this.rol) {
          this.authService.logout();

          const mensajeError = 'Correo electrónico o contraseña incorrectos.';

          this.errorMensaje = mensajeError;
          await this.mostrarToast(mensajeError, 'danger');
          return;
        }

        await this.pushNotificationService.inicializarPushNotifications();
        // Alertas dentro de la app (no requieren Firebase): deben partir al iniciar sesión,
        // no solo al recargar la página.
        this.notificationService.iniciarPolling();

        await this.mostrarToast(
          `¡Bienvenido/a ${res.usuario.first_name}!`,
          'success'
        );

        // Como raíz: el login no queda en el historial de "volver".
        await this.navController.navigateRoot(rutaInicioDe(res.usuario.rol));
        this.limpiarCredenciales();

      },

      error: async (err) => {

        this.cargando = false;

        let mensaje =
          'Correo electrónico o contraseña incorrectos.';

        if (
          err.error &&
          err.error.errors
        ) {

          const keys =
            Object.keys(err.error.errors);

          if (keys.length > 0) {

            const primerError =
              err.error.errors[keys[0]];

            mensaje =
              Array.isArray(primerError)
                ? primerError[0]
                : primerError;
          }
        }

        this.errorMensaje = mensaje;

        await this.mostrarToast(
          mensaje,
          'danger'
        );

      }

    });

  }

  private async mostrarToast(
    mensaje: string,
    color: 'success' | 'danger' | 'warning'
  ) {

    await this.feedback.show(mensaje, color as FeedbackType);

  }

  // Va directo a elegir usuario: el historial puede estar vacío tras cerrar sesión o reabrir la app.
  volver() {
    void this.navController.navigateRoot('/home', { animationDirection: 'back' });
  }

}
