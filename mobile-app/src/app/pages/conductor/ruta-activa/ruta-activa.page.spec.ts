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
});
