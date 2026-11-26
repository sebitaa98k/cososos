import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';

import { EstudianteService } from '../../../core/services/estudiante.service';
import { EstudiantesListaComponent } from './estudiantes-lista.component';

describe('EstudiantesListaComponent alert filters', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [EstudiantesListaComponent],
      providers: [
        provideRouter([]),
        {
          provide: EstudianteService,
          useValue: {
            getEstudiantes: async () => [],
            deleteEstudiante: () => { throw new Error('No usado'); }
          }
        }
      ]
    }).compileComponents();
  });

  it('filtra biometría con el flag derivado del embedding y no con la foto', () => {
    const component = TestBed.createComponent(EstudiantesListaComponent).componentInstance;
    component.estudiantes.set([
      { id: 1, nombre: 'Sin', apellido: 'Biometría', rut: '1', tiene_foto: true, tiene_biometria: false },
      { id: 2, nombre: 'Con', apellido: 'Biometría', rut: '2', tiene_foto: false, tiene_biometria: true }
    ]);
    component.filtroEstado.set('sin_biometria');

    expect(component.estudiantesFiltrados().map(item => item.id)).toEqual([1]);
  });

  it('sin autorización del apoderado no es pendiente: va en "Solo QR"', () => {
    const component = TestBed.createComponent(EstudiantesListaComponent).componentInstance;
    component.estudiantes.set([
      { id: 1, nombre: 'Pendiente', apellido: 'A', rut: '1', tiene_biometria: false, biometria_autorizada: true },
      { id: 2, nombre: 'Qr', apellido: 'B', rut: '2', tiene_biometria: false, biometria_autorizada: false }
    ]);

    component.filtroEstado.set('sin_biometria');
    expect(component.estudiantesFiltrados().map(item => item.id)).toEqual([1]);

    component.filtroEstado.set('solo_qr');
    expect(component.estudiantesFiltrados().map(item => item.id)).toEqual([2]);
  });

  it('filtra datos incompletos con el flag backend y no con campos legacy', () => {
    const component = TestBed.createComponent(EstudiantesListaComponent).componentInstance;
    component.estudiantes.set([
      {
        id: 1, nombre: 'Incompleto', apellido: 'Actual', rut: '1',
        persona_autorizada: 'Texto legacy', rut_persona_autorizada: '11-1',
        direccion_principal: 'Dirección legacy', datos_entrega_completos: false
      },
      {
        id: 2, nombre: 'Completo', apellido: 'Actual', rut: '2',
        datos_entrega_completos: true
      }
    ]);
    component.filtroEstado.set('datos_incompletos');

    expect(component.estudiantesFiltrados().map(item => item.id)).toEqual([1]);
  });
});
