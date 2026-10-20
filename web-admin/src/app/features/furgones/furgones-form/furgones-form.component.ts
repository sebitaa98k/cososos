import { Component, OnInit, signal } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ReactiveFormsModule, FormBuilder, FormGroup, Validators } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { FurgonesService, Furgon } from '../../../core/services/furgones.service';
import { Conductor, ConductorService } from '../../../core/services/conductor.service';

@Component({
  selector: 'app-furgones-form',
  standalone: true,
  imports: [CommonModule, ReactiveFormsModule],
  templateUrl: './furgones-form.component.html',
  styleUrl: './furgones-form.component.scss'
})
export class FurgonesFormComponent implements OnInit {
  furgonForm: FormGroup;
  isEditMode = signal(false);
  furgonId = signal<string | null>(null);
  colegioFurgon = signal<number | undefined>(undefined);
  guardando = signal(false);
  cargandoConductores = signal(true);
  conductores = signal<Conductor[]>([]);
  errorMensaje = signal('');

  constructor(
    private fb: FormBuilder,
    private route: ActivatedRoute,
    private router: Router,
    private furgonesService: FurgonesService,
    private conductorService: ConductorService
  ) {
    this.furgonForm = this.fb.group({
      patente: ['', [Validators.required, Validators.pattern(/^[A-Z0-9-]{6,8}$/i)]],
      marcaModelo: ['', Validators.required],
      capacidad: ['', [Validators.required, Validators.min(1)]],
      conductorAsignado: ['', Validators.required],
      estado: ['disponible', Validators.required]
    });
  }

  ngOnInit(): void {
    this.cargarConductores();
    const id = this.route.snapshot.paramMap.get('id');
    if (id) {
      this.isEditMode.set(true);
      this.furgonId.set(id);
      this.cargarFurgon(id);
    }
  }

  cargarConductores(): void {
    this.cargandoConductores.set(true);
    this.conductorService.getConductores().subscribe({
      next: conductores => {
        this.conductores.set(conductores || []);
        this.cargandoConductores.set(false);
      },
      error: error => {
        console.error('Error al cargar conductores:', error);
        this.conductores.set([]);
        this.cargandoConductores.set(false);
        this.errorMensaje.set('No fue posible cargar los conductores disponibles.');
      }
    });
  }

  nombreConductor(conductor: Conductor): string {
    const nombre = conductor.nombre_completo
      || `${conductor.first_name || conductor.nombre || ''} ${conductor.last_name || conductor.apellido || ''}`.trim();
    return nombre || conductor.email;
  }

  cargarFurgon(id: string): void {
    this.furgonesService.getFurgon(id).subscribe({
      next: (furgon) => {
        if (furgon) {
          this.colegioFurgon.set(furgon.colegio);
          this.furgonForm.patchValue({
            patente: furgon.patente,
            marcaModelo: furgon.marcaModelo || furgon.marca_modelo || '',
            capacidad: furgon.capacidad,
            conductorAsignado: furgon.conductorAsignado || furgon.conductor_asignado || '',
            estado: furgon.estado
          });
        }
      },
      error: error => {
        console.error('Error al cargar furgón:', error);
        this.errorMensaje.set('No fue posible cargar el furgón solicitado.');
      }
    });
  }

  onSubmit(): void {
    if (this.furgonForm.invalid) {
      this.furgonForm.markAllAsTouched();
      return;
    }

    this.guardando.set(true);
    this.errorMensaje.set('');
    const formVal = this.furgonForm.value;
    const conductor = this.conductores().find(item => this.nombreConductor(item) === formVal.conductorAsignado);
    const furgonData: Furgon = {
      patente: formVal.patente,
      marcaModelo: formVal.marcaModelo,
      capacidad: Number(formVal.capacidad),
      conductorAsignado: formVal.conductorAsignado,
      estado: formVal.estado,
      colegio: conductor?.colegio_id ?? this.colegioFurgon()
    };

    if (this.isEditMode() && this.furgonId()) {
      this.furgonesService.actualizarFurgon(this.furgonId()!, furgonData).subscribe({
        next: () => {
          this.guardando.set(false);
          this.router.navigate(['/furgones']);
        },
        error: (error) => {
          this.guardando.set(false);
          this.errorMensaje.set(this.extraerError(error));
        }
      });
    } else {
      this.furgonesService.crearFurgon(furgonData).subscribe({
        next: () => {
          this.guardando.set(false);
          this.router.navigate(['/furgones']);
        },
        error: (error) => {
          this.guardando.set(false);
          this.errorMensaje.set(this.extraerError(error));
        }
      });
    }
  }

  private extraerError(error: any): string {
    const detalle = error?.error;
    if (detalle?.message || detalle?.detail) {
      return detalle.message || detalle.detail;
    }
    if (detalle && typeof detalle === 'object') {
      const campo = Object.keys(detalle)[0];
      if (campo) {
        const valor = detalle[campo];
        return Array.isArray(valor) ? `${campo}: ${valor[0]}` : `${campo}: ${valor}`;
      }
    }
    return 'No fue posible guardar el furgón.';
  }

  cancelar(): void {
    this.router.navigate(['/furgones']);
  }
}
