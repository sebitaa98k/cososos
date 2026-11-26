import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { of } from 'rxjs';

import { AuthService } from '../../../core/services/auth.service';
import { Colegio, ColegioService, Sede } from '../../../core/services/colegio.service';
import { MiColegioComponent } from './mi-colegio.component';

const SEDES: Sede[] = [
  { id: 1, colegio: 7, nombre: 'Sede Principal', activa: true, es_principal: true },
  { id: 2, colegio: 7, nombre: 'Sede Norte', activa: true, es_principal: false, telefono: '111' },
];

function crear(colegio: Colegio) {
  TestBed.configureTestingModule({
    imports: [MiColegioComponent],
    providers: [
      provideRouter([]),
      { provide: AuthService, useValue: { currentUser: () => ({ colegioId: 7 }) } },
      {
        provide: ColegioService,
        useValue: { getColegio: () => of(colegio), getSedes: () => of(SEDES), updateSede: () => of(SEDES[1]) }
      }
    ]
  });
  const fixture = TestBed.createComponent(MiColegioComponent);
  fixture.detectChanges();
  return fixture.nativeElement as HTMLElement;
}

describe('MiColegioComponent', () => {
  it('en Básico muestra el colegio y el botón de contacto, sin sedes', () => {
    const pagina = crear({ id: 7, nombre: 'Colegio Uno', activo: true, plan_nombre: 'Básico', es_multisede: false });

    expect(pagina.textContent).toContain('Colegio Uno');
    expect(pagina.textContent).toContain('Editar datos de contacto');
    expect(pagina.querySelector('.sedes')).toBeNull();
  });

  it('en Avanzado muestra las sedes; solo se edita la que no es principal y no se crean ni desactivan', () => {
    const pagina = crear({ id: 7, nombre: 'Colegio Multi', activo: true, plan_nombre: 'Avanzado', es_multisede: true });

    const tarjetas = Array.from(pagina.querySelectorAll('.sede-card'));
    expect(tarjetas.length).toBe(2);
    expect(tarjetas[0].textContent).toContain('Principal');
    expect(tarjetas[0].querySelector('button')).toBeNull();
    expect(tarjetas[1].querySelector('button')?.textContent).toContain('Editar');
    expect(pagina.textContent).not.toContain('Agregar sede');
    expect(pagina.textContent).not.toContain('Desactivar');
  });
});
