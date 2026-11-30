# Rutas Seguras

Sistema de gestión y seguimiento de transporte escolar desarrollado como proyecto Capstone.

Rutas Seguras permite administrar colegios, sedes, estudiantes, apoderados, conductores, inspectores o delegados, vehículos y rutas. El proyecto incluye una API REST, una aplicación móvil para Android, un panel administrativo web y un servicio auxiliar para trazar recorridos con OSRM.

## Estructura del proyecto

- `backend/`: API REST desarrollada con Django y servicio de mapas `api.js`.
- `mobile-app/`: aplicación móvil desarrollada con Ionic, Angular y Capacitor.
- `web-admin/`: panel administrativo desarrollado con Angular.

## Funcionalidades por rol

### Apoderado

- Registrar y consultar estudiantes asociados.
- Consultar y actualizar la información permitida de sus hijos.
- Gestionar personas autorizadas para recibir al estudiante.
- Autorizar opcionalmente el reconocimiento facial por cada hijo.
- Consultar la asistencia y el estado del recorrido.
- Seguir la ruta escolar en el mapa.
- Recibir y consultar notificaciones.
- Mostrar su código QR para los procesos de subida y entrega.

### Conductor

- Consultar los estudiantes y recorridos asignados.
- Iniciar y finalizar rutas.
- Compartir la ubicación durante un recorrido activo.
- Registrar subidas y entregas mediante código QR o reconocimiento facial autorizado.
- Registrar ausencias y emergencias.
- Consultar los avisos relacionados con la ruta activa.

### Inspector o delegado

- Consultar estudiantes del colegio o sede asignada.
- Consultar rutas y su seguimiento.
- Generar códigos QR de validación institucional.
- Participar en los procesos autorizados de recepción y entrega.
- Consultar notificaciones asociadas a su rol.

### Administrador de colegio

- Administrar sedes, estudiantes, apoderados, conductores e inspectores.
- Administrar vehículos y rutas.
- Asignar estudiantes, conductores y vehículos.
- Consultar seguimiento, reportes y auditoría.
- Gestionar registros habilitados y elementos enviados a la papelera.

### Administrador de plataforma

- Administrar colegios y sus planes.
- Administrar cuentas con alcance de plataforma.
- Consultar la auditoría general.
- Revisar, restaurar, mover o eliminar definitivamente elementos de la papelera, según corresponda.

## Tecnologías y versiones

### Backend

- Python 3.12.
- Django 6.1.
- Django REST Framework 3.18.
- SQLite.
- OpenCV y NumPy para reconocimiento facial.
- Firebase Admin para notificaciones push.
- Gmail SMTP para recuperación de contraseña.
- Node.js para el servicio de mapas con OSRM.

### Aplicación móvil

- Ionic 8.
- Angular 20.
- Capacitor 8.
- TypeScript.
- Leaflet.

### Panel administrativo

- Angular 21.
- Leaflet.

## Requisitos

- Python 3.12 o superior.
- Node.js 22.
- npm.
- Git.
- Android Studio y Android SDK para ejecutar o generar la aplicación Android.
- Java 21 para la compilación Android de Capacitor 8.
- Un proyecto Firebase, solamente si se utilizarán notificaciones push.

## Instalación desde un clon nuevo

### 1. Clonar el repositorio

```powershell
git clone https://github.com/ConiJReyes/RutasCapstone.git
cd RutasCapstone
```

### 2. Configurar el backend

Crear y activar un entorno virtual, instalar las dependencias y copiar el archivo de configuración de ejemplo:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item backend\.env.example backend\.env
```

Generar una clave Fernet para cifrar los datos biométricos:

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Copiar el resultado en `backend/.env`:

```env
BIOMETRIA_CLAVE_CIFRADO=CLAVE_FERNET_GENERADA
```

Configuración mínima recomendada para desarrollo local:

```env
EMAIL_HOST_USER=
EMAIL_HOST_PASSWORD=
DJANGO_SECRET_KEY=REEMPLAZAR_POR_UNA_CLAVE_LOCAL_SEGURA
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost
GOOGLE_APPLICATION_CREDENTIALS=
BIOMETRIA_CLAVE_CIFRADO=CLAVE_FERNET_GENERADA
MODO_DEMOSTRACION=False
DEPURACION_VUELTA_SIN_DISTANCIA=False
```

Crear la base de datos y, si se necesitan datos de demostración, cargar las cuentas de prueba:

```powershell
cd backend
python manage.py migrate
python manage.py cargar_datos_prueba --si
python manage.py createsuperuser
python manage.py shell -c "from usuarios.models import Usuario; Usuario.objects.filter(email='TU_CORREO').update(rol='admin_plataforma', colegio=None)"
```

`cargar_datos_prueba` crea colegios, sedes, rutas y cuentas de ejemplo. Las cuentas nuevas generadas por ese comando utilizan la contraseña `Prueba1234`. El comando posterior a `createsuperuser` asigna el rol de administrador de plataforma; se debe reemplazar `TU_CORREO` por el correo registrado.

Iniciar Django para uso exclusivo desde el mismo computador:

```powershell
python manage.py runserver
```

Para permitir conexiones desde un teléfono físico en la misma red, consultar la sección [Ejecución desde un dispositivo físico](#ejecución-desde-un-dispositivo-físico).

### 3. Configurar Firebase Admin en el backend

Esta configuración es necesaria únicamente para enviar notificaciones push. Las notificaciones internas permanecen almacenadas aunque Firebase no esté disponible.

1. Crear o seleccionar el proyecto en Firebase Console.
2. Generar una clave privada para una cuenta de servicio desde la configuración del proyecto.
3. Guardar el JSON fuera del repositorio, por ejemplo en una carpeta privada del equipo.
4. Indicar su ruta absoluta en `backend/.env`:

```env
GOOGLE_APPLICATION_CREDENTIALS=C:\ruta\privada\firebase-service-account.json
```

El JSON de la cuenta de servicio es una credencial privada y no debe copiarse al repositorio, compartirse ni incorporarse en la APK.

### 4. Ejecutar el servicio de mapas

El servicio usa módulos nativos de Node.js y consulta OSRM para trazar recorridos por calles; no requiere instalar paquetes adicionales dentro de `backend/`.

Desde la raíz del proyecto, en otra terminal:

```powershell
node backend/api.js
```

El servicio queda disponible en el puerto `3000`. Requiere conexión a Internet para consultar el servidor público de OSRM.

### 5. Configurar y ejecutar la aplicación móvil

La aplicación móvil usa un archivo independiente de la configuración de Django. Copiar el ejemplo e instalar las dependencias:

```powershell
cd mobile-app
Copy-Item .env.example .env
npm install
```

Para desarrollo en el mismo computador, `mobile-app/.env` puede usar:

```env
API_URL=http://127.0.0.1:8000/api
GEO_API_URL=http://127.0.0.1:3000/api/geo
MOSTRAR_CAMPO_SERVIDOR=false
```

Para una APK instalada en un teléfono físico, se debe reemplazar `127.0.0.1` por una IP privada de ejemplo perteneciente al computador que ejecuta los servicios:

```env
API_URL=http://192.168.1.100:8000/api
GEO_API_URL=http://192.168.1.100:3000/api/geo
MOSTRAR_CAMPO_SERVIDOR=false
```

`npm run build` lee este archivo y genera la configuración local de Angular. Para ejecutar la aplicación en el navegador:

```powershell
npm start -- --port 8100
```

### 6. Configurar Firebase en Android

Esta configuración es necesaria para registrar el dispositivo y recibir notificaciones push:

1. En Firebase Console, registrar una aplicación Android dentro del mismo proyecto usado por el backend.
2. Utilizar exactamente el package name `cl.capstone.rutas`.
3. Descargar `google-services.json`.
4. Copiarlo en:

```text
mobile-app/android/app/google-services.json
```

5. Sincronizar el proyecto Android después de copiarlo:

```powershell
cd mobile-app
npm run build
npx cap sync android
```

El archivo `google-services.json` está excluido de Git. Cada clon nuevo debe incorporarlo localmente antes de generar la APK. Si falta o no corresponde a `cl.capstone.rutas`, Firebase no podrá registrar el token FCM.

### 7. Generar la APK Android

Desde `mobile-app/`:

```powershell
npm run build
npx cap sync android
cd android
.\gradlew.bat assembleDebug
```

La APK de depuración se genera en:

```text
mobile-app/android/app/build/outputs/apk/debug/app-debug.apk
```

Para abrir el proyecto y ejecutarlo desde Android Studio:

```powershell
cd mobile-app
npm run cap:open
```

La APK `debug` es apropiada para demostraciones y pruebas. Una distribución pública requiere configurar una firma de lanzamiento y generar una compilación `release` firmada.

### 8. Ejecutar el panel administrativo

En otra terminal, desde la raíz del repositorio:

```powershell
cd web-admin
npm install
npm start
```

El panel queda disponible normalmente en `http://localhost:4200`. Su configuración se encuentra en `web-admin/src/environments/environment.ts` y, por defecto, apunta a:

```text
API:   http://127.0.0.1:8000/api
Mapas: http://127.0.0.1:3000/api/geo
```

## Ejecución desde un dispositivo físico

El teléfono y el computador deben estar conectados a la misma red local. La IP utilizada debe ser la dirección IPv4 privada del computador, no `127.0.0.1` y no una dirección personal escrita permanentemente en el repositorio.

Consultar la IP del computador:

```powershell
ipconfig
```

Usando `192.168.1.100` solamente como ejemplo, configurar `backend/.env`:

```env
DJANGO_ALLOWED_HOSTS=127.0.0.1,localhost,192.168.1.100
```

Configurar la misma IP en `mobile-app/.env`:

```env
API_URL=http://192.168.1.100:8000/api
GEO_API_URL=http://192.168.1.100:3000/api/geo
```

Iniciar Django escuchando conexiones de la red local:

```powershell
cd backend
python manage.py runserver 0.0.0.0:8000
```

En otra terminal, iniciar el servicio de mapas:

```powershell
node backend/api.js
```

Si Windows bloquea las conexiones, abrir PowerShell como administrador y crear reglas limitadas a redes privadas:

```powershell
New-NetFirewallRule -DisplayName "Rutas Seguras - Django" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8000 -Profile Private
New-NetFirewallRule -DisplayName "Rutas Seguras - Mapas" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 3000 -Profile Private
```

Después de cambiar la IP de `mobile-app/.env`, se debe volver a ejecutar `npm run build`, `npx cap sync android` y generar o reinstalar la APK. La opción `MOSTRAR_CAMPO_SERVIDOR=true` habilita un selector de servidor en el login para demostraciones, pero no reemplaza la configuración del servicio de mapas.

## Correo de recuperación

Para enviar códigos de recuperación mediante Gmail, configurar en `backend/.env` una cuenta y una contraseña de aplicación de Google:

```env
EMAIL_HOST_USER=cuenta-ejemplo@gmail.com
EMAIL_HOST_PASSWORD=CONTRASENA_DE_APLICACION
```

No se debe utilizar ni publicar la contraseña normal de la cuenta. Sin estas variables, el sistema puede ejecutarse, pero no enviará correos reales de recuperación.

## Base de datos

El proyecto usa SQLite. El archivo `backend/db.sqlite3` se crea mediante:

```powershell
cd backend
python manage.py migrate
```

El archivo de base de datos se excluye de Git. Un clon nuevo debe ejecutar las migraciones y, opcionalmente, cargar los datos de prueba.

## Seguridad y credenciales

- No versionar `backend/.env`, `mobile-app/.env`, `google-services.json`, bases de datos ni claves privadas de Firebase Admin.
- Mantener `DJANGO_DEBUG=False` y usar una `DJANGO_SECRET_KEY` robusta fuera del entorno de desarrollo.
- Restringir `DJANGO_ALLOWED_HOSTS` a los hosts realmente utilizados en despliegues.
- Mantener `MODO_DEMOSTRACION=False` y `DEPURACION_VUELTA_SIN_DISTANCIA=False` fuera de presentaciones o depuración controlada.
- No compartir la clave `BIOMETRIA_CLAVE_CIFRADO`; perderla impide descifrar los datos biométricos existentes.
- Tratar las fotografías y datos biométricos de estudiantes como información privada. El backend los almacena fuera de los archivos públicos.
- Usar HTTPS y una base de datos adecuada al entorno para un despliegue productivo. La configuración HTTP y SQLite incluida está orientada al desarrollo y la demostración académica.
- Revocar y reemplazar inmediatamente cualquier credencial que se haya publicado accidentalmente.

## Autores

Proyecto Capstone desarrollado por Constanza Reyes, Sebastián Delso y Chris Bugman.
