import { HttpErrorResponse } from '@angular/common/http';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { ToastController } from '@ionic/angular/standalone';
import { of, throwError } from 'rxjs';
import { jsPDF } from 'jspdf';

import { Contrato, ContratoService } from '../../../services/contrato.service';
import { ContratoPage } from './contrato.page';

describe('ContratoPage', () => {
  let component: ContratoPage;
  let fixture: ComponentFixture<ContratoPage>;
  let contratoService: jasmine.SpyObj<ContratoService>;

  const contrato: Contrato = {
    id: 9,
    numero_contrato: 'CTR-REAL-009',
    fecha_firma: '2026-08-23',
    estado: 'vigente',
    estado_display: 'Vigente',
    apoderado: {
      id: 4,
      nombre: 'Elena Apoderada',
      rut: '11.111.111-1',
      telefono: '+56911111111',
      email: 'elena@example.com'
    },
    colegio: {
      id: 2,
      nombre: 'Colegio Seguro',
      rbd: '12345',
      direccion: 'Calle Colegio 10',
      comuna: 'Santiago',
      region: 'Metropolitana'
    },
    estudiantes: [
      { id: 20, nombre: 'Ana', apellido: 'Perez', rut: '22.222.222-2', curso: '5A' },
      { id: 21, nombre: 'Luis', apellido: 'Perez', rut: '33.333.333-3', curso: '2B' }
    ],
    created_at: '2026-08-23T10:00:00Z',
    updated_at: '2026-08-23T10:00:00Z'
  };

  beforeEach(async () => {
    contratoService = jasmine.createSpyObj<ContratoService>('ContratoService', [
      'obtenerContratosVigentes'
    ]);
    contratoService.obtenerContratosVigentes.and.returnValue(of([contrato]));
    const toast = { present: jasmine.createSpy('present').and.resolveTo() };
    const toastController = {
      create: jasmine.createSpy('create').and.resolveTo(toast)
    };

    await TestBed.configureTestingModule({
      imports: [ContratoPage],
      providers: [
        provideRouter([]),
        { provide: ContratoService, useValue: contratoService },
        { provide: ToastController, useValue: toastController }
      ]
    }).compileComponents();
  });

  function crearComponente(): void {
    fixture = TestBed.createComponent(ContratoPage);
    component = fixture.componentInstance;
    fixture.detectChanges();
  }

  it('carga y renderiza los datos reales del contrato', () => {
    crearComponente();

    expect(contratoService.obtenerContratosVigentes).toHaveBeenCalledTimes(1);
    expect(component.numeroContrato).toBe('CTR-REAL-009');
    expect(component.titularNombre).toBe('Elena Apoderada');
    expect(component.estadoContrato).toBe('Vigente');
    expect(component.cargando).toBeFalse();

    const contenido = fixture.nativeElement.textContent;
    expect(contenido).toContain('CTR-REAL-009');
    expect(contenido).toContain('Elena Apoderada');
    expect(contenido).toContain('Vigente');
  });

  it('renderiza los beneficiarios entregados por el contrato', () => {
    crearComponente();

    const contenido = fixture.nativeElement.textContent;
    expect(component.estudiantes.length).toBe(2);
    expect(contenido).toContain('Ana Perez');
    expect(contenido).toContain('Luis Perez');
    expect(contenido).toContain('Colegio Seguro');
  });

  it('permite seleccionar otro contrato vigente por colegio', () => {
    const segundo: Contrato = {
      ...contrato,
      id: 10,
      numero_contrato: 'CTR-REAL-010',
      colegio: { ...contrato.colegio, id: 8, nombre: 'Colegio Norte' },
      estudiantes: []
    };
    contratoService.obtenerContratosVigentes.and.returnValue(of([contrato, segundo]));
    crearComponente();

    const selector: HTMLSelectElement = fixture.nativeElement.querySelector('.contract-selector select');
    selector.value = '10';
    selector.dispatchEvent(new Event('change'));
    fixture.detectChanges();

    expect(component.contrato?.id).toBe(10);
    expect(component.numeroContrato).toBe('CTR-REAL-010');
    expect(component.colegioNombre).toBe('Colegio Norte');
  });

  it('muestra estado sin contrato ante una respuesta 404', () => {
    contratoService.obtenerContratosVigentes.and.returnValue(throwError(() =>
      new HttpErrorResponse({ status: 404 })
    ));

    crearComponente();

    expect(component.sinContrato).toBeTrue();
    expect(component.errorCarga).toBeFalse();
    expect(fixture.nativeElement.textContent).toContain('Sin contrato vigente');
  });

  it('muestra error de conexion sin inventar datos ante un fallo de API', () => {
    contratoService.obtenerContratosVigentes.and.returnValue(throwError(() =>
      new HttpErrorResponse({ status: 0, statusText: 'Unknown Error' })
    ));

    crearComponente();

    expect(component.errorCarga).toBeTrue();
    expect(component.sinContrato).toBeFalse();
    expect(component.contrato).toBeNull();
    expect(component.numeroContrato).toBe('');
    expect(fixture.nativeElement.textContent).toContain('No pudimos cargar tu contrato');
  });

  it('genera el PDF usando los datos obtenidos del backend', async () => {
    crearComponente();
    const documento = new jsPDF();
    const textSpy = spyOn(documento, 'text').and.callThrough();
    const saveSpy = spyOn(documento, 'save').and.stub();
    spyOn(component as any, 'crearDocumentoPDF').and.returnValue(documento);

    await component.descargarPDF();

    const textos = textSpy.calls.allArgs().map(args => String(args[0])).join(' ');
    expect(textos).toContain('CTR-REAL-009');
    expect(textos).toContain('23 de agosto de 2026');
    expect(textos).toContain('Elena Apoderada');
    expect(textos).toContain('Vigente');
    expect(textos).toContain('Ana Perez');
    expect(textos).toContain('Luis Perez');
    expect(saveSpy).toHaveBeenCalledWith('Contrato_Rutas_Seguras_CTRREAL009.pdf');
  });
});
