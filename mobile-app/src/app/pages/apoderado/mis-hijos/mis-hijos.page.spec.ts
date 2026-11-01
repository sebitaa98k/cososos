import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { MisHijosPage } from './mis-hijos.page';

describe('MisHijosPage', () => {
  let component: MisHijosPage;
  let fixture: ComponentFixture<MisHijosPage>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [MisHijosPage],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()]
    }).compileComponents();

    fixture = TestBed.createComponent(MisHijosPage);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
