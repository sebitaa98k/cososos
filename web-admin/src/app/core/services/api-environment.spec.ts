import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideRouter } from '@angular/router';

import { environment } from '../../../environments/environment';
import { ApoderadoService } from './apoderado.service';
import { AuthService } from './auth.service';
import { ColegioService } from './colegio.service';
import { ConductorService } from './conductor.service';
import { DelegadoService } from './delegado.service';
import { EstudianteService } from './estudiante.service';
import { FurgonesService } from './furgones.service';
import { RutasService } from './rutas.service';

describe('Web API environment configuration', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideRouter([])]
    });
  });

  it('centraliza los endpoints Django de los servicios Web', () => {
    expect(TestBed.inject(AuthService)['apiUrl']).toBe(environment.apiBaseUrl);
    expect(TestBed.inject(ColegioService)['apiUrl']).toBe(environment.apiBaseUrl);
    expect(TestBed.inject(EstudianteService)['apiUrl']).toBe(environment.apiBaseUrl);
    expect(TestBed.inject(ApoderadoService)['apiUrl']).toBe(`${environment.apiBaseUrl}/apoderados/`);
    expect(TestBed.inject(ConductorService)['apiUrl']).toBe(`${environment.apiBaseUrl}/conductores/`);
    expect(TestBed.inject(DelegadoService)['apiUrl']).toBe(`${environment.apiBaseUrl}/delegados/`);
    expect(TestBed.inject(FurgonesService)['apiUrl']).toBe(`${environment.apiBaseUrl}/furgones/`);
    expect(TestBed.inject(RutasService)['apiUrl']).toBe(`${environment.apiBaseUrl}/rutas-admin/`);
    expect(TestBed.inject(RutasService)['operacionesUrl']).toBe(`${environment.apiBaseUrl}/rutas/`);
  });
});
