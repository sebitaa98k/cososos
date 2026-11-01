import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { AgregarHijoPage } from './agregar-hijo.page';

describe('AgregarHijoPage', () => {
  let component: AgregarHijoPage;
  let fixture: ComponentFixture<AgregarHijoPage>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [AgregarHijoPage],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()]
    }).compileComponents();

    fixture = TestBed.createComponent(AgregarHijoPage);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
