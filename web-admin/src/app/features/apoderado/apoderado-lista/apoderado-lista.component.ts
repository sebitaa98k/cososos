import { Component, OnInit, ChangeDetectorRef } from '@angular/core';
import { CommonModule } from '@angular/common';
import { Router, RouterLink } from '@angular/router';
import { ApoderadoService, Apoderado } from '../../../core/services/apoderado.service';
import { alCambiarColegio } from '../../../core/utils/al-cambiar-colegio';

@Component({
  selector: 'app-apoderado-list',
  standalone: true,
  imports: [CommonModule, RouterLink],
  templateUrl: './apoderado-lista.component.html',
  styleUrl: './apoderado-lista.component.scss'
})
export class ApoderadoListaComponent implements OnInit {
  apoderados: Apoderado[] = [];
  expandedApoderadoIds: Set<number> = new Set<number>();
  activandoContratoIds: Set<number> = new Set<number>();
  cargando = false;

  constructor(
    private apoderadoService: ApoderadoService,
    private router: Router,
    private cdr: ChangeDetectorRef
  ) {
    alCambiarColegio(() => this.cargarApoderados());
  }

ngOnInit(): void {
  console.log('🟢 APODERADO COMPONENTE INICIADO');

  this.cargarApoderados();
}

cargarApoderados(): void {
  this.cargando = true;

  this.apoderadoService.getApoderados().subscribe({
    next: (data) => {
      console.log('🔵 DATOS RECIBIDOS:', data);
      

      this.apoderados = data;
      this.cargando = false;

      this.cdr.markForCheck();
    },
    error: (err) => {
      console.error('❌ ERROR AL CARGAR APODERADOS:', err);
      this.cargando = false;

      this.cdr.markForCheck();
    }
  });
}

  toggleExpand(id: number): void {
    if (this.expandedApoderadoIds.has(id)) {
      this.expandedApoderadoIds.delete(id);
    } else {
      this.expandedApoderadoIds.add(id);
    }
  }

  isExpanded(id: number): boolean {
    return this.expandedApoderadoIds.has(id);
  }

  onEdit(id: number): void {
    this.router.navigate(['/apoderados/editar', id]);
  }

  onDelete(id: number): void {
    if (confirm('¿Estás seguro de que deseas eliminar este apoderado?')) {
      this.apoderadoService.deleteApoderado(id).subscribe({
        next: () => {
          this.cargarApoderados();
        },
        error: (err) => {
          console.error('Error al eliminar apoderado:', err);
          alert('Ocurrió un error al eliminar el apoderado.');
        }
      });
    }
  }

  activarContrato(apoderado: Apoderado): void {
    const confirmado = confirm(
      `\u00bfDeseas activar el contrato de ${apoderado.nombre_completo}?`
    );

    if (!confirmado || this.activandoContratoIds.has(apoderado.id)) return;

    this.activandoContratoIds.add(apoderado.id);
    this.apoderadoService.activarContrato(apoderado.id).subscribe({
      next: (contrato) => {
        this.activandoContratoIds.delete(apoderado.id);
        alert(`Contrato activado correctamente. N\u00famero: ${contrato.numero_contrato}`);
        this.cdr.markForCheck();
      },
      error: (err) => {
        this.activandoContratoIds.delete(apoderado.id);

        if (err.status === 409) {
          alert('El apoderado ya tiene un contrato vigente.');
        } else {
          const mensaje = err.error?.message || 'No fue posible activar el contrato. Intenta nuevamente.';
          alert(mensaje);
        }

        console.error('Error al activar contrato:', err);
        this.cdr.markForCheck();
      }
    });
  }

  estaActivandoContrato(id: number): boolean {
    return this.activandoContratoIds.has(id);
  }

  subirBiometriaEstudiante(estudianteId: number, event: Event): void {
    const input = event.target as HTMLInputElement;
    if (!input.files || input.files.length === 0) return;

    const file = input.files[0];
    const formatosPermitidos = ['image/jpeg', 'image/jpg', 'image/png'];
    if (!formatosPermitidos.includes(file.type.toLowerCase())) {
      alert('Selecciona una imagen JPG, JPEG o PNG.');
      input.value = '';
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      alert('La imagen no puede superar los 5 MB.');
      input.value = '';
      return;
    }
    this.cargando = true;

    this.apoderadoService.registrarBiometriaEstudiante(estudianteId, file).subscribe({
      next: (res) => {
        this.cargando = false;
        input.value = '';
        alert(res.message || 'Rostro procesado y biometría guardada exitosamente.');
        this.cargarApoderados();
      },
      error: (err) => {
        this.cargando = false;
        input.value = '';
        const msg = err.error?.message || 'Error al procesar la imagen biométrica.';
        alert(`❌ Error: ${msg}`);
        this.cdr.markForCheck();
      }
    });
  }
}
