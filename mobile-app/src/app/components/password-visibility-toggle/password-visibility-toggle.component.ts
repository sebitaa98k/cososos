import { Component, EventEmitter, Input, Output } from '@angular/core';
import { IonIcon } from '@ionic/angular/standalone';
import { addIcons } from 'ionicons';
import { eyeOffOutline, eyeOutline } from 'ionicons/icons';

addIcons({ eyeOutline, eyeOffOutline });

@Component({
  selector: 'app-password-visibility-toggle',
  standalone: true,
  imports: [IonIcon],
  template: `
    <button
      class="password-visibility-button"
      type="button"
      [attr.aria-label]="visible ? 'Ocultar contraseña' : 'Mostrar contraseña'"
      (click)="visibleChange.emit(!visible)">
      <ion-icon
        [name]="visible ? 'eye-off-outline' : 'eye-outline'"
        aria-hidden="true">
      </ion-icon>
    </button>
  `,
  styles: `
    :host {
      width: 44px;
      height: 44px;
      display: flex;
      align-items: center;
      justify-content: center;
      align-self: center;
      flex: 0 0 44px;
    }

    .password-visibility-button {
      width: 44px;
      height: 44px;
      display: flex;
      align-items: center;
      justify-content: center;
      margin: 0;
      padding: 0;
      border: 0;
      border-radius: var(--rs-radius-md);
      background: transparent;
      color: var(--rs-color-primary);
      cursor: pointer;
    }

    .password-visibility-button:active {
      background: var(--rs-color-primary-soft);
    }

    .password-visibility-button:focus-visible {
      outline: none;
      box-shadow: var(--rs-focus-ring);
    }

    ion-icon {
      width: 21px;
      height: 21px;
      margin: 0;
      font-size: 21px;
      pointer-events: none;
    }
  `
})
export class PasswordVisibilityToggleComponent {
  @Input() visible = false;
  @Output() readonly visibleChange = new EventEmitter<boolean>();
}
