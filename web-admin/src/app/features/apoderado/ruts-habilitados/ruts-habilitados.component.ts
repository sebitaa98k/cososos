import { ChangeDetectorRef, Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ApoderadoService, RutHabilitado } from '../../../core/services/apoderado.service';
import { alCambiarColegio } from '../../../core/utils/al-cambiar-colegio';

@Component({
  selector: 'app-ruts-habilitados',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink],
  templateUrl: './ruts-habilitados.component.html',
  styleUrl: './ruts-habilitados.component.scss'
})
export class RutsHabilitadosComponent implements OnInit {
  ruts: RutHabilitado[] = [];
  limite = 500;
  buscar = '';
  estado = '';
  textoCarga = '';
  resultadoCarga = '';
  cargando = false;
  guardando = false;
  error = '';

  constructor(
    private apoderadoService: ApoderadoService,
    private cdr: ChangeDetectorRef
  ) {
    alCambiarColegio(() => this.cargar());
  }

  ngOnInit(): void {
    this.cargar();
  }

  private mensajeDe(err: any, respaldo: string): string {
    return err?.error?.message || err?.error?.colegio_id || respaldo;
  }

  cargar(): void {
    this.cargando = true;
    this.error = '';
    this.apoderadoService.getRutsHabilitados(this.buscar, this.estado).subscribe({
      next: (respuesta) => {
        this.ruts = respuesta.ruts;
        this.limite = respuesta.limite;
        this.cargando = false;
        this.cdr.markForCheck();
      },
      error: (err) => {
        this.ruts = [];
        this.error = this.mensajeDe(err, 'No se pudieron cargar los RUT.');
        this.cargando = false;
        this.cdr.markForCheck();
      }
    });
  }

  agregar(): void {
    if (!this.textoCarga.trim() || this.guardando) return;
    this.guardando = true;
    this.resultadoCarga = '';
    this.error = '';
    this.apoderadoService.agregarRutsHabilitados(this.textoCarga).subscribe({
      next: (respuesta) => {
        const partes = [`Agregados: ${respuesta.agregados}.`];
        if (respuesta.cuentas_vinculadas) {
          partes.push(`Cuentas existentes vinculadas a este colegio: ${respuesta.cuentas_vinculadas}.`);
        }
        if (respuesta.repetidos.length) {
          partes.push(`Ya estaban cargados: ${respuesta.repetidos.join(', ')}.`);
        }
        if (respuesta.formato_invalido.length) {
          partes.push(`No son RUT válidos (revisa el dígito verificador): ${respuesta.formato_invalido.join(', ')}.`);
        }
        this.resultadoCarga = partes.join(' ');
        // Lo que tuvo mal formato queda escrito para poder corregirlo.
        this.textoCarga = respuesta.formato_invalido.join('\n');
        this.guardando = false;
        this.cargar();
      },
      error: (err) => {
        this.error = this.mensajeDe(err, 'No se pudieron agregar los RUT.');
        this.guardando = false;
        this.cdr.markForCheck();
      }
    });
  }

  eliminar(entrada: RutHabilitado): void {
    if (!confirm(`¿Quitar el RUT ${entrada.rut} de la lista? Ya no servirá para registrarse. Quedará en la papelera y podrás reactivarlo.`)) return;
    this.apoderadoService.eliminarRutHabilitado(entrada.id).subscribe({
      next: () => this.cargar(),
      error: (err) => alert(this.mensajeDe(err, 'No se pudo quitar el RUT.'))
    });
  }

  liberar(entrada: RutHabilitado): void {
    const cuenta = entrada.cuenta ? `${entrada.cuenta.nombre} (${entrada.cuenta.email})` : 'la cuenta asociada';
    if (!confirm(`Se desactivará ${cuenta} y el RUT ${entrada.rut} quedará disponible. ¿Continuar?`)) return;
    this.apoderadoService.liberarRutHabilitado(entrada.id).subscribe({
      next: () => this.cargar(),
      error: (err) => alert(this.mensajeDe(err, 'No se pudo liberar el RUT.'))
    });
  }

  get variosColegios(): boolean {
    return new Set(this.ruts.map((item) => item.colegio_id)).size > 1;
  }
}
