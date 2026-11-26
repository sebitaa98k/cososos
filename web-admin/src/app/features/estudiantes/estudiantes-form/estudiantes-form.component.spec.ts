import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { of } from 'rxjs';
import { vi } from 'vitest';

import { ApoderadoService } from '../../../core/services/apoderado.service';
import { AuthService } from '../../../core/services/auth.service';
import { ColegioService } from '../../../core/services/colegio.service';
import { EstudianteService } from '../../../core/services/estudiante.service';
import { EstudiantesFormComponent } from './estudiantes-form.component';

@Component({ template: '' })
class PaginaVacia {}

const APODERADO = { id: 5, perfil_id: 5, nombre_completo: 'Juan Pérez', rut: '11111111-1', email: 'juan@example.com' };

function crear() {
  const createEstudiante = vi.fn(() => of({}));
  TestBed.configureTestingModule({
    imports: [EstudiantesFormComponent],
    providers: [
      provideRouter([{ path: 'estudiantes', component: PaginaVacia }]),
      { provide: AuthService, useValue: { currentUser: () => ({ role: 'ADMIN_COLEGIO', colegioId: 7 }) } },
      { provide: ApoderadoService, useValue: { getApoderados: () => of([APODERADO]) } },
      { provide: ColegioService, useValue: { getSedes: () => of([]), getColegios: async () => [] } },
      { provide: EstudianteService, useValue: { createEstudiante, updateEstudiante: vi.fn(() => of({})) } },
    ],
  });
  const fixture = TestBed.createComponent(EstudiantesFormComponent);
  const componente = fixture.componentInstance;
  componente.ngOnInit();
  componente.estudianteForm.patchValue({
    nombre: 'Ana', apellido: 'Soto', rut: '22222222-2', fecha_nacimiento: '2015-01-01', sede: 1, curso: '5A',
    direccion_principal: 'Calle 1', comuna: 'Santiago', latitud: -33.4, longitud: -70.6, apoderado: 5,
  });
  return { componente, createEstudiante };
}

describe('EstudiantesFormComponent · confirmar apoderado', () => {
  it('al crear pide confirmar el apoderado antes de guardar', () => {
    const { componente, createEstudiante } = crear();

    componente.onSubmit();

    expect(componente.confirmandoApoderado()).toBe(true);
    expect(componente.apoderadoElegido?.nombre_completo).toBe('Juan Pérez');
    expect(createEstudiante).not.toHaveBeenCalled();

    componente.confirmarApoderado();

    expect(componente.confirmandoApoderado()).toBe(false);
    expect(createEstudiante).toHaveBeenCalledTimes(1);
  });

  it('"Revisar" cierra la ventana sin guardar', () => {
    const { componente, createEstudiante } = crear();

    componente.onSubmit();
    componente.revisarApoderado();

    expect(componente.confirmandoApoderado()).toBe(false);
    expect(createEstudiante).not.toHaveBeenCalled();
  });
});
