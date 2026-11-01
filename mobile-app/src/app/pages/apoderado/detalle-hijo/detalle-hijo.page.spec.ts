import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { DetalleHijoPage } from './detalle-hijo.page';

describe('DetalleHijoPage', () => {
  let component: DetalleHijoPage;
  let fixture: ComponentFixture<DetalleHijoPage>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [DetalleHijoPage],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()]
    }).compileComponents();

    fixture = TestBed.createComponent(DetalleHijoPage);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
