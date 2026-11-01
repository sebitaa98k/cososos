import { TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter, RouterLink } from '@angular/router';
import { vi } from 'vitest';

import { AuthService } from '../../../core/services/auth.service';
import { ColegioService } from '../../../core/services/colegio.service';
import { DashboardHomeComponent, DashboardStatsResponse } from './dashboard-home.component';

describe('DashboardHomeComponent', () => {
  const apiUrl = 'http://127.0.0.1:8000/api/dashboard/stats/';
  let httpMock: HttpTestingController;
  let colegioSeleccionado: number | null;

  const respuesta = (alertas: DashboardStatsResponse['alertas'], nombre = 'Colegio A'): DashboardStatsResponse => ({
    colegio_nombre: nombre,
    estudiantes: 2,
    conductores: 1,
    apoderados: 1,
    furgones: 1,
    rutas: 1,
    alertas
  });

  beforeEach(async () => {
    colegioSeleccionado = 1;
    await TestBed.configureTestingModule({
      imports: [DashboardHomeComponent],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideRouter([]),
        {
          provide: AuthService,
          useValue: {
            currentUser: () => ({ role: 'ADMIN_COLEGIO', colegioNombre: 'Colegio A' })
          }
        },
        {
          provide: ColegioService,
          useValue: { selectedColegioId: () => colegioSeleccionado }
        }
      ]
    }).compileComponents();
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    httpMock.verify();
    vi.useRealTimers();
  });

  it('muestra estado resuelto cuando existen cero alertas', async () => {
    vi.useFakeTimers();
    const fixture = TestBed.createComponent(DashboardHomeComponent);
    fixture.detectChanges();
    await vi.advanceTimersByTimeAsync(0);
    httpMock.expectOne(apiUrl).flush(respuesta({
      estudiantes_sin_biometria: 0,
      estudiantes_sin_conductor: 0,
      estudiantes_datos_incompletos: 0,
      furgones_sin_conductor: 0,
      rutas_sin_conductor: 0
    }));
    fixture.detectChanges();

    expect(fixture.nativeElement.textContent).toContain('Todo listo para operar');
    fixture.destroy();
  });

  it('renderiza una o varias alertas con sus destinos de revisión', async () => {
    vi.useFakeTimers();
    const fixture = TestBed.createComponent(DashboardHomeComponent);
    fixture.detectChanges();
    await vi.advanceTimersByTimeAsync(0);
    httpMock.expectOne(apiUrl).flush(respuesta({
      estudiantes_sin_biometria: 1,
      estudiantes_sin_conductor: 2,
      estudiantes_datos_incompletos: 1,
      furgones_sin_conductor: 1,
      rutas_sin_conductor: 1
    }));
    fixture.detectChanges();

    const texto = fixture.nativeElement.textContent;
    expect(texto).toContain('Biometría pendiente');
    expect(texto).toContain('Furgones sin conductor');
    expect(texto).toContain('Rutas sin conductor');
    const furgonesLink = fixture.debugElement.query(
      By.css('[title="Crear una asignación operacional de ruta, conductor y furgón"]')
    ).injector.get(RouterLink);
    const rutasLink = fixture.debugElement.query(
      By.css('[title="Asignar conductor a rutas"]')
    ).injector.get(RouterLink);
    expect(furgonesLink.urlTree!.toString()).toBe('/rutas/nuevo');
    expect(rutasLink.urlTree!.toString()).toBe('/rutas?filtro=sin_conductor');
    fixture.destroy();
  });

  it('continúa consultando después de un error HTTP', async () => {
    vi.useFakeTimers();
    const fixture = TestBed.createComponent(DashboardHomeComponent);
    fixture.detectChanges();
    await vi.advanceTimersByTimeAsync(0);
    httpMock.expectOne(apiUrl).flush('Error temporal', { status: 503, statusText: 'Unavailable' });
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('No fue posible cargar el Dashboard');
    expect(fixture.debugElement.query(By.css('.stats-grid'))).toBeNull();

    await vi.advanceTimersByTimeAsync(5000);
    httpMock.expectOne(apiUrl).flush(respuesta({
      estudiantes_sin_biometria: 0,
      estudiantes_sin_conductor: 0,
      estudiantes_datos_incompletos: 0,
      furgones_sin_conductor: 0,
      rutas_sin_conductor: 0
    }));
    fixture.detectChanges();

    expect(fixture.nativeElement.textContent).toContain('Todo listo para operar');
    fixture.destroy();
  });

  it('muestra carga inicial y los conteos principales al recibir datos', async () => {
    vi.useFakeTimers();
    const fixture = TestBed.createComponent(DashboardHomeComponent);
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Cargando Dashboard');

    await vi.advanceTimersByTimeAsync(0);
    httpMock.expectOne(apiUrl).flush({
      ...respuesta(undefined),
      estudiantes: 7,
      conductores: 3,
      apoderados: 5,
      furgones: 4,
      rutas: 2,
      delegados: 1
    });
    fixture.detectChanges();

    const texto = fixture.nativeElement.textContent;
    for (const valor of ['7', '3', '5', '4', '2', '1']) {
      expect(texto).toContain(valor);
    }
    expect(texto).not.toContain('Cargando Dashboard');
    fixture.destroy();
  });

  it('mantiene los datos y avisa cuando una actualización falla', async () => {
    vi.useFakeTimers();
    const fixture = TestBed.createComponent(DashboardHomeComponent);
    fixture.detectChanges();
    await vi.advanceTimersByTimeAsync(0);
    httpMock.expectOne(apiUrl).flush(respuesta(undefined));
    fixture.detectChanges();

    await vi.advanceTimersByTimeAsync(5000);
    httpMock.expectOne(apiUrl).flush('Error temporal', { status: 503, statusText: 'Unavailable' });
    fixture.detectChanges();

    expect(fixture.nativeElement.textContent).toContain('Mostrando la última información disponible');
    expect(fixture.nativeElement.textContent).toContain('Estudiantes');
    fixture.destroy();
  });

  it('limpia el nombre del colegio al volver al contexto global', async () => {
    vi.useFakeTimers();
    const fixture = TestBed.createComponent(DashboardHomeComponent);
    fixture.detectChanges();
    await vi.advanceTimersByTimeAsync(0);
    httpMock.expectOne(apiUrl).flush(respuesta(undefined, 'Colegio A'));
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Registros del colegio');

    colegioSeleccionado = null;
    window.dispatchEvent(new Event('colegio-changed'));
    await vi.advanceTimersByTimeAsync(0);
    httpMock.expectOne(apiUrl).flush({
      colegios: 2,
      estudiantes: 3,
      conductores: 2,
      apoderados: 2,
      furgones: 1,
      rutas: 1
    });
    fixture.detectChanges();

    expect(fixture.nativeElement.textContent).toContain('Registros generales');
    expect(fixture.nativeElement.textContent).not.toContain('Registros del colegio');
    fixture.destroy();
  });

  it('cancela la respuesta anterior al cambiar rápidamente de colegio', async () => {
    vi.useFakeTimers();
    const fixture = TestBed.createComponent(DashboardHomeComponent);
    fixture.detectChanges();
    await vi.advanceTimersByTimeAsync(0);
    const solicitudAnterior = httpMock.expectOne(apiUrl);

    colegioSeleccionado = 2;
    window.dispatchEvent(new Event('colegio-changed'));
    await vi.advanceTimersByTimeAsync(0);
    expect(solicitudAnterior.cancelled).toBe(true);

    httpMock.expectOne(apiUrl).flush(respuesta({
      estudiantes_sin_biometria: 0,
      estudiantes_sin_conductor: 0,
      estudiantes_datos_incompletos: 0,
      furgones_sin_conductor: 0,
      rutas_sin_conductor: 0
    }, 'Colegio B'));
    fixture.detectChanges();

    expect(fixture.nativeElement.textContent).toContain('Colegio B');
    fixture.destroy();
  });
});
