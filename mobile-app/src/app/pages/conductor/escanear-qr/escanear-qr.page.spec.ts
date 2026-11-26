import { ComponentFixture, TestBed } from '@angular/core/testing';
import { EscanearQrPage } from './escanear-qr.page';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';

describe('EscanearQrPage', () => {
  let component: EscanearQrPage;
  let fixture: ComponentFixture<EscanearQrPage>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [EscanearQrPage],
      providers: [
        provideRouter([]),
        provideHttpClient(),
        provideHttpClientTesting()
      ]
    }).compileComponents();

    fixture = TestBed.createComponent(EscanearQrPage);
    component = fixture.componentInstance;
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  describe('¿Seguro que son estos niños?', () => {
    let enviar: jasmine.Spy;

    beforeEach(() => {
      component.qrEscaneado = { tipo: 'RUTAS_SEGURAS_ENTREGA', token: 'x' };
      component.qrEsValido = true;
      component.modoEntregaMultiple = true;
      component.abordajeAutorizado = true;
      component.personaEntrega = { rut: '1-9', nombre: 'Camila Soto', tipo: 'APODERADO' };
      component.estudiantesEntrega = [
        { id: 1, nombre: 'Benjamín Soto', rut: '2-7', curso: '3° Básico', seleccionado: true },
        { id: 2, nombre: 'Sofía Soto', rut: '3-5', seleccionado: false }
      ];
      enviar = spyOn(component, 'confirmarEntregaMultiple');
    });

    it('al confirmar muestra la ventana con los niños marcados y no registra todavía', () => {
      component.confirmarRecepcion();
      fixture.detectChanges();

      expect(component.confirmandoSeleccion).toBeTrue();
      expect(enviar).not.toHaveBeenCalled();
      const ventana: HTMLElement = fixture.nativeElement.querySelector('.confirmar-ninos');
      expect(ventana.textContent).toContain('¿Seguro que es este niño?');
      expect(ventana.textContent).toContain('Benjamín Soto');
      expect(ventana.textContent).toContain('Camila Soto');
      expect(ventana.querySelector('.confirmar-ninos__nota')?.textContent).toContain('Sofía Soto');
    });

    it('"Revisar" cierra sin registrar y "Sí, confirmar" registra', () => {
      component.confirmarRecepcion();
      component.revisarSeleccion();
      expect(component.confirmandoSeleccion).toBeFalse();
      expect(enviar).not.toHaveBeenCalled();

      component.confirmarRecepcion();
      component.aceptarSeleccion();
      expect(component.confirmandoSeleccion).toBeFalse();
      expect(enviar).toHaveBeenCalledTimes(1);
    });

    it('la recepción del inspector en el colegio no pide la ventana', () => {
      component.entregaInstitucional = true;
      component.confirmarRecepcion();

      expect(component.confirmandoSeleccion).toBeFalse();
      expect(enviar).toHaveBeenCalledTimes(1);
    });
  });
});
