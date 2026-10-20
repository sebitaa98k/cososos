import { Component, OnInit, OnDestroy, signal, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { RouterLink, ActivatedRoute } from '@angular/router';
import { FormsModule } from '@angular/forms';
import { EstudianteService, Estudiante } from '../../../core/services/estudiante.service';
import { EstudianteDetalleModalComponent } from '../estudiante-detalle-modal/estudiante-detalle-modal.component';

@Component({
  selector: 'app-estudiantes-lista',
  standalone: true,
  imports: [CommonModule, RouterLink, FormsModule, EstudianteDetalleModalComponent],
  templateUrl: './estudiantes-lista.component.html',
  styleUrl: './estudiantes-lista.component.scss'
})
export class EstudiantesListaComponent implements OnInit, OnDestroy {
  protected estudianteService = inject(EstudianteService);
  private route = inject(ActivatedRoute);

  estudiantes = signal<Estudiante[]>([]);
  cargando = signal(true);
  busqueda = signal('');
  filtroEstado = signal<'todos' | 'con_biometria' | 'sin_biometria' | 'sin_conductor' | 'datos_incompletos'>('todos');
  estudianteParaModal = signal<Estudiante | null>(null);

  private onColegioChangedListener = () => this.cargarEstudiantes();

  ngOnInit(): void {
    window.addEventListener('colegio-changed', this.onColegioChangedListener);
    this.route.queryParams.subscribe(params => {
      const f = params['filtro'];
      if (['sin_biometria', 'sin_conductor', 'datos_incompletos'].includes(f)) {
        this.filtroEstado.set(f);
      }
    });
    this.cargarEstudiantes();
  }

  ngOnDestroy(): void {
    window.removeEventListener('colegio-changed', this.onColegioChangedListener);
  }

  async cargarEstudiantes(): Promise<void> {
    this.cargando.set(true);
    const data = await this.estudianteService.getEstudiantes();
    this.estudiantes.set(data || []);
    this.cargando.set(false);
  }

  estudiantesFiltrados(): Estudiante[] {
    const query = this.busqueda().toLowerCase().trim();
    const filtro = this.filtroEstado();

    return this.estudiantes().filter(e => {
      if (filtro === 'sin_biometria' && e.tiene_foto) return false;
      if (filtro === 'con_biometria' && !e.tiene_foto) return false;
      if (filtro === 'sin_conductor' && (e.conductor_nombre || e.conductor || e.conductor_id)) return false;
      if (filtro === 'datos_incompletos' && (e.persona_autorizada && e.rut_persona_autorizada && e.direccion_principal)) return false;

      if (!query) return true;

      return (
        e.nombre.toLowerCase().includes(query) ||
        e.apellido.toLowerCase().includes(query) ||
        e.rut.toLowerCase().includes(query) ||
        (e.curso && e.curso.toLowerCase().includes(query)) ||
        (e.apoderado_nombre && e.apoderado_nombre.toLowerCase().includes(query)) ||
        (e.colegio_nombre && e.colegio_nombre.toLowerCase().includes(query))
      );
    });
  }

  abrirFicha(est: Estudiante): void {
    this.estudianteParaModal.set(est);
  }

  cerrarFicha(): void {
    this.estudianteParaModal.set(null);
  }

  async eliminarEstudiante(est: Estudiante): Promise<void> {
    const confirmacion = confirm(
      `¿Estás seguro de que deseas eliminar permanentemente al estudiante:\n\n` +
      `📌 Nombre: ${est.nombre} ${est.apellido}\n` +
      `📌 RUT: ${est.rut}\n\n` +
      `Esta acción no se puede deshacer.`
    );

    if (confirmacion) {
      this.estudianteService.deleteEstudiante(est.id).subscribe({
        next: () => {
          alert(`Estudiante ${est.nombre} ${est.apellido} (RUT: ${est.rut}) eliminado correctamente.`);
          this.cargarEstudiantes();
        },
        error: (err) => {
          console.error('Error al eliminar estudiante:', err);
          alert(err?.error?.message || 'Error al eliminar el estudiante.');
        }
      });
    }
  }
}
