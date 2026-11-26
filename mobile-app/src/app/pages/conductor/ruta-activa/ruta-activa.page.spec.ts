import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { RutaActivaPage } from './ruta-activa.page';

describe('RutaActivaPage', () => {
  let component: RutaActivaPage;
  let fixture: ComponentFixture<RutaActivaPage>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [RutaActivaPage],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()]
    }).compileComponents();

    fixture = TestBed.createComponent(RutaActivaPage);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });

  it('el botón de QR aparece al iniciar la ruta', () => {
    expect(component.puedeUsarQR).toBeFalse();
    component.rutaIniciada = true;
    (component as any).ruta = { id: 1, nombre: 'Ruta', estado: 'en_ruta', sentido: 'hacia_colegio' };
    component.paradas = [{
      id: 7, numero: 1, estudiante: 'Tomás', colegioOCurso: '', direccion: '', contactos: [],
      estado: 'actual', llamado: false, abordo: false, soloQr: true, latitud: 0, longitud: 0
    }];
    component.paradaActualIndex = 0;
    fixture.detectChanges();

    expect(component.puedeUsarQR).toBeTrue();
    expect(fixture.nativeElement.textContent).toContain('Subir con QR');
    expect(fixture.nativeElement.textContent).toContain('Solo QR');
  });
});
