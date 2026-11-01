import { Injectable } from '@angular/core';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { Observable } from 'rxjs';

import { environment } from '../../environments/environment';
import { AuthService } from './auth.service';

export interface ContratoApoderado {
  id: number;
  nombre: string;
  rut: string | null;
  telefono: string | null;
  email: string;
}

export interface ContratoColegio {
  id: number;
  nombre: string;
  rbd: string | null;
  direccion: string | null;
  comuna: string;
  region: string;
}

export interface ContratoEstudiante {
  id: number;
  nombre: string;
  apellido: string;
  rut: string;
  curso: string;
}

export interface Contrato {
  id: number;
  numero_contrato: string;
  apoderado: ContratoApoderado;
  colegio: ContratoColegio;
  fecha_firma: string;
  estado: 'vigente' | 'finalizado' | 'cancelado';
  estado_display: string;
  estudiantes: ContratoEstudiante[];
  created_at: string;
  updated_at: string;
}

@Injectable({ providedIn: 'root' })
export class ContratoService {
  private apiUrl = environment.apiUrl;

  constructor(
    private http: HttpClient,
    private authService: AuthService
  ) {}

  obtenerContratoVigente(): Observable<Contrato> {
    const token = this.authService.getToken();
    const headers = new HttpHeaders({
      Authorization: token ? `Token ${token}` : ''
    });
    return this.http.get<Contrato>(
      `${this.apiUrl}/apoderados/contrato-vigente/`,
      { headers }
    );
  }

  obtenerContratosVigentes(): Observable<Contrato[]> {
    const token = this.authService.getToken();
    const headers = new HttpHeaders({
      Authorization: token ? `Token ${token}` : ''
    });
    return this.http.get<Contrato[]>(
      `${this.apiUrl}/apoderados/contrato-vigente/`,
      { headers, params: { todos: 'true' } }
    );
  }
}
