import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { environment } from '../../../environments/environment';

export interface Estudiante {
  id?: number;
  apoderado_id?: number;
  rut: string;
  nombre?: string;
  apellido?: string;
  /** Lo arma el servidor al listar; al registrar se envían nombre y apellido por separado. */
  nombre_completo?: string;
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

export interface RutHabilitado {
  id: number;
  rut: string;
  colegio_id: number;
  colegio_nombre: string;
  estado: 'disponible' | 'usado';
  cuenta: { nombre: string; email: string; telefono: string; estudiantes: number } | null;
  usado_en: string | null;
  creado_en: string;
  liberado_en: string | null;
  cuenta_liberada: string;
}

export interface ResultadoCargaRuts {
  message: string;
  agregados: number;
  cuentas_vinculadas: number;
  repetidos: string[];
  formato_invalido: string[];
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

  getRutsHabilitados(buscar: string, estado: string): Observable<{ limite: number; ruts: RutHabilitado[] }> {
    let params = new HttpParams();
    if (buscar.trim()) params = params.set('buscar', buscar.trim());
    if (estado) params = params.set('estado', estado);
    return this.http.get<{ limite: number; ruts: RutHabilitado[] }>(`${this.apiUrl}ruts-habilitados/`, { params });
  }

  agregarRutsHabilitados(ruts: string): Observable<ResultadoCargaRuts> {
    return this.http.post<ResultadoCargaRuts>(`${this.apiUrl}ruts-habilitados/`, { ruts });
  }

  eliminarRutHabilitado(id: number): Observable<{ message: string }> {
    return this.http.delete<{ message: string }>(`${this.apiUrl}ruts-habilitados/${id}/`);
  }

  liberarRutHabilitado(id: number): Observable<{ message: string }> {
    return this.http.post<{ message: string }>(`${this.apiUrl}ruts-habilitados/${id}/liberar/`, {});
  }

  registrarBiometriaEstudiante(estudianteId: number, file: File): Observable<any> {
    const formData = new FormData();
    formData.append('foto', file);
    return this.http.post<any>(`${this.baseUrl}estudiantes/${estudianteId}/registrar-rostro/`, formData);
  }
}
