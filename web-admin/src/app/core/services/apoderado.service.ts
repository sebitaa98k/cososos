import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { environment } from '../../../environments/environment';

export interface Estudiante {
  id?: number;
  apoderado_id?: number;
  rut: string;
  nombre_completo: string;
  fecha_nacimiento?: string;
  curso?: string;
  colegio?: string;
  direccion_retiro?: string;
  comuna?: string;
  region?: string;
  latitud?: number;
  longitud?: number;
  foto_referencial?: string;
  dato_biometrico_huella?: string;
  estado_matricula?: 'pendiente' | 'aprobado' | 'rechazado';
  activo?: boolean;
  tiene_biometria?: boolean;
}

export interface Apoderado {
  id: number;
  perfil_id?: number;
  usuario: string;
  email?: string;
  first_name?: string;
  last_name?: string;
  rut: string;
  nombre_completo: string;
  telefono: string;
  password?: string;
  estudiantes?: Estudiante[];
}

export interface ContratoActivado {
  id: number;
  numero_contrato: string;
  estado: string;
  fecha_firma: string;
}

@Injectable({
  providedIn: 'root'
})
export class ApoderadoService {
  private readonly apiUrl = `${environment.apiBaseUrl}/apoderados/`;
  private readonly baseUrl = `${environment.apiBaseUrl}/`;

  constructor(private http: HttpClient) {}

  getApoderados(): Observable<Apoderado[]> {
    return this.http.get<Apoderado[]>(this.apiUrl);
  }

  getApoderadoById(id: number): Observable<Apoderado> {
    return this.http.get<Apoderado>(`${this.apiUrl}${id}/`);
  }

  crearApoderado(apoderadoData: {
    nombre: string;
    apellido: string;
    first_name?: string;
    last_name?: string;
    rut: string;
    usuario: string;
    telefono: string;
    password?: string;
    estudiantes?: Estudiante[];
  }): Observable<any> {
    return this.http.post<any>(this.apiUrl, apoderadoData);
  }

  actualizarApoderado(id: number, apoderadoData: Partial<Apoderado>): Observable<any> {
    return this.http.patch<any>(`${this.apiUrl}${id}/`, apoderadoData);
  }

  deleteApoderado(id: number): Observable<{ message: string }> {
    return this.http.delete<{ message: string }>(`${this.apiUrl}${id}/`);
  }

  activarContrato(id: number): Observable<ContratoActivado> {
    return this.http.post<ContratoActivado>(`${this.apiUrl}${id}/activar-contrato/`, {});
  }

  registrarBiometriaEstudiante(estudianteId: number, file: File): Observable<any> {
    const formData = new FormData();
    formData.append('foto', file);
    return this.http.post<any>(`${this.baseUrl}estudiantes/${estudianteId}/registrar-rostro/`, formData);
  }
}
