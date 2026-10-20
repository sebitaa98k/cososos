# Rutas Seguras

Sistema de gestión y seguimiento de transporte escolar desarrollado como proyecto Capstone.

Rutas Seguras permite administrar colegios, sedes, estudiantes, conductores, vehículos y rutas. También incluye una aplicación móvil para apoderados, conductores e inspectores/delegados.

## Aplicaciones

El repositorio contiene tres componentes:

- `backend/`: API REST desarrollada con Django.
- `mobile-app/`: aplicación móvil Ionic y Angular.
- `web-admin/`: panel administrativo Angular.

## Roles

### Apoderado

- Registrar y consultar hijos.
- Consultar información del transporte.
- Seguir la ruta escolar.
- Recibir notificaciones.
- Generar códigos QR.
- Gestionar datos personales.

### Conductor

- Consultar estudiantes asignados.
- Registrar abordajes mediante QR o reconocimiento facial.
- Iniciar y finalizar rutas.
- Compartir el seguimiento del recorrido.
- Registrar emergencias.

### Inspector o delegado

- Consultar alumnos del colegio o sede asignada.
- Consultar rutas.
- Comunicarse con apoderados y conductores.
- Generar códigos QR de validación.

### Administrador

- Administrar colegios y sedes.
- Administrar estudiantes, apoderados y conductores.
- Asignar vehículos, rutas e inspectores.
- Consultar el seguimiento de rutas.

## Tecnologías

### Backend

- Python
- Django 5.2
- Django REST Framework
- SQLite
- OpenCV
- NumPy
- Resend

### Aplicación móvil

- Ionic 8
- Angular 20
- Capacitor 8
- TypeScript

### Panel administrativo

- Angular 21
- Leaflet

## Requisitos

- Python 3.12 o superior.
- Node.js 22.6.
- npm.
- Git.
- Android Studio, solamente para generar o ejecutar la aplicación Android.

## Instalación

### 1. Clonar el repositorio

```powershell
git clone https://github.com/ConiJReyes/RutasCapstone.git
cd RutasCapstone

### 2. Configurar Backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1

Instalar las dependencias:
pip install -r requirements.txt

Crear el archivo de variables de entorno:
Copy-Item backend\.env.example backend\.env

Aplicar las migraciones:
cd backend
python manage.py migrate

Ejecutar Django:
python manage.py runserver


### 3- EJECUTAR APLICACION
En otra terminal:
cd mobile-app
npm install
npm start

Para sincronizar con Android:
npm run cap:build
npm run cap:open

###4. EJECUTAR PANEL ADMINISTRATIVO
En otra terminal:
cd web-admin
npm install
npm start


### BASE DE DATOS
python manage.py migrate


Autores
Proyecto Capstone desarrollado por:
Constanza Reyes-Sebastian Delso-Chris Bugman

###También agregaría dos o tres capturas de la app y del panel web. Eso hace que el repositorio se vea mucho más completo sin llenar el README de explicación técnica innecesaria.