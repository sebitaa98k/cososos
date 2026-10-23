import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { Router } from '@angular/router';
import { EscaneoFacialPage } from './escaneo-facial.page';

describe('EscaneoFacialPage', () => {
  let component: EscaneoFacialPage;
  let fixture: ComponentFixture<EscaneoFacialPage>;
  let router: jasmine.SpyObj<Router>;

  beforeEach(async () => {
    router = jasmine.createSpyObj<Router>('Router', ['navigate']);
    spyOn(EscaneoFacialPage.prototype, 'iniciarCamara').and.resolveTo();

    await TestBed.configureTestingModule({
      imports: [EscaneoFacialPage],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: Router, useValue: router },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(EscaneoFacialPage);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('muestra la verificación alternativa indicada por backend', () => {
    component.resultadoBackend = {
      coincidencia: false,
      mensaje: 'Rostro no identificado.',
      requiere_verificacion_alternativa: true,
    };

    fixture.detectChanges();

    expect(fixture.nativeElement.textContent).toContain('No pudimos confirmar la identidad');
    expect(fixture.nativeElement.textContent).toContain('Usar código QR');
  });

  it('reutiliza la ruta del scanner QR existente', () => {
    component.usarCodigoQR();

    expect(router.navigate).toHaveBeenCalledOnceWith(['/conductor/escanear-qr']);
  });
});
