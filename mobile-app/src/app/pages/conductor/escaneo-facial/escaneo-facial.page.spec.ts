import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { ActivatedRoute, convertToParamMap, Router } from '@angular/router';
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
        {
          provide: ActivatedRoute,
          useValue: {
            snapshot: {
              queryParamMap: convertToParamMap({
                ruta_id: '12', estudiante_id: '34', estudiante_nombre: 'Ana Prueba'
              })
            }
          }
        },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(EscaneoFacialPage);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('ofrece validacion institucional cuando falla el rostro seleccionado', () => {
    component.resultadoBackend = {
      coincidencia: false,
      mensaje: 'Rostro no identificado.',
      requiere_verificacion_alternativa: true,
    };
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('No pudimos confirmar la identidad');
    expect(fixture.nativeElement.textContent).toContain('Validación institucional');
  });

  it('conserva ruta y estudiante al abrir el scanner institucional', () => {
    component.usarCodigoQR();
    expect(router.navigate).toHaveBeenCalledOnceWith(['/conductor/escanear-qr'], {
      queryParams: { validacion_institucional: 1, ruta_id: 12, estudiante_id: 34 }
    });
  });
});
