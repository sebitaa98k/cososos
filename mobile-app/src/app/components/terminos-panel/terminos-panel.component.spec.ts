import { ComponentFixture, TestBed } from '@angular/core/testing';
import { of } from 'rxjs';

import { AuthService } from '../../services/auth.service';
import { AceptacionTerminosPanel, TerminosPanelComponent } from './terminos-panel.component';

describe('TerminosPanelComponent', () => {
  let component: TerminosPanelComponent;
  let fixture: ComponentFixture<TerminosPanelComponent>;

  beforeEach(async () => {
    const authService = jasmine.createSpyObj<AuthService>('AuthService', ['obtenerTerminos']);
    authService.obtenerTerminos.and.returnValue(of({ version: '1.2', titulo: 'Términos', contenido: '## 1. Uno\n\nTexto' }));
    await TestBed.configureTestingModule({
      imports: [TerminosPanelComponent],
      providers: [{ provide: AuthService, useValue: authService }]
    }).compileComponents();

    fixture = TestBed.createComponent(TerminosPanelComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
    component.llegoAlFinal = true;
  });

  it('exige los términos', () => {
    component.aceptaTerminos = false;
    expect(component.puedeAceptar).toBeFalse();
  });

  it('al aceptar informa solo la versión (la biometría va por hijo)', () => {
    let emitido: AceptacionTerminosPanel | undefined;
    component.aceptar.subscribe(valor => emitido = valor);
    component.aceptaTerminos = true;

    expect(component.puedeAceptar).toBeTrue();
    component.confirmar();

    expect(emitido).toEqual({ version: '1.2' });
  });

  it('no tiene casilla de biometría y explica que se autoriza por cada hijo', () => {
    fixture.detectChanges();
    const pagina: HTMLElement = fixture.nativeElement;
    expect(pagina.querySelectorAll('ion-checkbox').length).toBe(1);
    expect(pagina.textContent).toContain('por separado para cada hijo');
  });
});
