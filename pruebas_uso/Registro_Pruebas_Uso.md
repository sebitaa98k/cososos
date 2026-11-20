# Registro de pruebas de uso · Rutas Seguras

**Responsable de la ejecución:** Sebastián Delso
**Dispositivo:** teléfono Android físico, conectado por USB (`adb`), con la app instalada (APK de depuración).
**Herramientas:**
- **Maestro 2.12.1:** automatiza la app.
- **Android Debug Bridge 37.0.1:** conecta el PC con el teléfono.
- **k6 2.4.0:** pruebas de carga.

**Datos:** cuentas ficticias cargadas con `python manage.py cargar_datos_prueba --si` (contraseña `Prueba1234`).
**Evidencias:** `pruebas_uso/evidencias/<tema>/<prueba>_<fecha_hora>/`. Las capturas están arriba de cada carpeta; los registros de Maestro, en `detalle/`.
**Cómo se ejecutan:** `pruebas_uso/maestro/correr.ps1 <archivo>.yaml`.

---

## 1. Resultados

| ID | Prueba | Archivo | Fecha | Resultado | Evidencia |
|---|---|---|---|---|---|
| LOG-01 | Inicio y cierre de sesión del apoderado | `01_login_apoderado.yaml` | 18/11/2026 12:27 | ✅ Aprobada | `02_login/01_login_apoderado_*` |
| LOG-02 | Inicio y cierre de sesión del conductor | `02_login_conductor.yaml` | 18/11/2026 12:27 | ✅ Aprobada | `02_login/02_login_conductor_*` |
| LOG-03 | Inicio y cierre de sesión del delegado (inspector) | `03_login_delegado.yaml` | 18/11/2026 12:28 | ✅ Aprobada | `02_login/03_login_delegado_*` |
| LOG-04 | Login con contraseña incorrecta (no debe entrar) | `04_login_incorrecto.yaml` | 18/11/2026 12:29 | ✅ Aprobada | `02_login/04_login_incorrecto_*` |
| SIN-01 | Login sin conexión (modo avión) | `05_sin_conexion.yaml` | 18/11/2026 12:30 → 13:22 | ⚠️ Defecto D-01 a las 12:30 → ✅ **Aprobada tras corrección** (13:22) | `07_sin_conexion/05_sin_conexion_2026-11-18_1230` (defecto) y `..._1322` (corregida) |
| PERM-A | Permiso de ubicación denegado al iniciar la ruta | `06_ubicacion_denegada.yaml` | 18/11/2026 13:05 → 13:24 | ❌ Fallida (D-02) a las 13:05 → ✅ **Aprobada tras corrección** (13:24) | `03_permisos/06_ubicacion_denegada_2026-11-18_1305` (fallida) y `..._1324` (corregida) |
| PERM-B | Permiso de ubicación permitido | `07_ubicacion_permitida.yaml` | 18/11/2026 13:40 | ✅ Aprobada (el aviso desaparece y el trazado parte desde la posición real). Falta la captura del mapa en el panel web | `03_permisos/07_ubicacion_permitida_2026-11-18_1340` |
| PERM-C | Quitar el permiso con la ruta en curso | `08_quitar_permiso_en_ruta.yaml` | 18/11/2026 13:43 | ✅ Aprobada (aviso fijo y la app sigue en la ruta) | `03_permisos/08_quitar_permiso_en_ruta_2026-11-18_1343` |
| PERM-C2 | Marcar "No se presentó" sin permiso de ubicación (regla de los 100 m) | `10_ausente_sin_ubicacion.yaml` | 19/11/2026 10:56 | ✅ Aprobada. La acción se permite y en Auditoría el evento "ausente" de Tomás Morales Soto queda con la nota *"Sin ubicación verificada: el furgón no tenía una posición GPS reciente y precisa."* (verificado en la base de datos) | `03_permisos/10_ausente_sin_ubicacion_2026-11-19_1056` |
| PERM-D | GPS del teléfono apagado | `11_gps_apagado.yaml` (el GPS se apaga y enciende con `adb`) | 19/11/2026 10:57 | ✅ Aprobada (aviso fijo "No se puede obtener tu ubicación…" y la app sigue en la ruta) | `03_permisos/11_gps_apagado_2026-11-19_1057` |
| PERM-E | Permiso de cámara denegado al escanear un QR | `09_camara_denegada.yaml` | 18/11/2026 13:47 | ✅ Aprobada, con observaciones visuales (ver O-01) | `03_permisos/09_camara_denegada_2026-11-18_1347` |
| GPS | Seguimiento del furgón con el simulador de ruta (x10): llega a cada casa, se marca la ausencia y se finaliza; en paralelo se vigila la posición que recibe el servidor | `12_gps_simulador.yaml` + `gps_preparar_ruta.py` + `gps_vigilar.py` | 19/11/2026 12:28 | ✅ Aprobada. En el teléfono, todos los pasos completados. En el servidor, 8 posiciones distintas en 1 min 46 s y 988 m recorridos. Ausencias marcadas en cada casa **sin** la nota "Sin ubicación verificada" (el furgón estaba a menos de 100 m) | `04_gps/12_gps_simulador_2026-11-19_1228` (capturas G1 a G4, `gps_posiciones.csv`, `gps_resumen.txt`) |
| QR | Escaneo QR de abordaje con dos teléfonos: el apoderado (Samsung A70) muestra el QR de Tomás, el conductor (HONOR CRT) lo escanea en su casa y luego intenta usar el mismo QR otra vez | `13_qr_apoderado.yaml` + `13_qr_conductor.yaml` con `correr_dos_telefonos.ps1 qr` (semiautomática: la persona solo acerca la cámara) | 19/11/2026 20:00 | ✅ Aprobada. Primer escaneo: "¡Registro Confirmado!". Segundo escaneo del mismo QR: rechazado con "CÓDIGO QR NO VÁLIDO · El codigo QR ya fue utilizado o no existe" (el QR es de un solo uso) | `05_qr/13_qr_2026-11-19_2000` (capturas Q0 a Q4) |
| PUSH | Notificación push al apoderado con la app cerrada: el conductor marca a Tomás "No se presentó" y la notificación llega al teléfono del apoderado | `14_push_apoderado_preparar.yaml` + `14_push_conductor.yaml` + `14_push_apoderado_verificar.yaml` con `correr_dos_telefonos.ps1 push` (100% automática) | 19/11/2026 13:42 (HONOR NLA) y 18:04 (Samsung A70) | ✅ Aprobada en dos teléfonos de marcas distintas. La notificación "No se presentó al furgón" aparece en la barra de notificaciones y `adb dumpsys notification` confirma que la registró Android. Ver O-02 | `06_push/14_push_2026-11-19_1342` y `..._1804` (capturas P1 y P2, `push_resumen.txt`, `detalle/notificaciones_telefono_B.txt`) |
| CARGA | Prueba de carga (hasta 30 usuarios simultáneos, 2 minutos) | `k6/carga.js` | 19/11/2026 | ⚠️ **Correcta, pero lenta**: 0% de errores y 100% de respuestas correctas (762 de 762), pero el p95 de tiempo de respuesta fue 10,8 s (objetivo: menos de 1 s). Ver R-01 | `08_carga_k6/resultado_carga_2026-11-19.json` |

---

## 2. Defectos encontrados

### D-01 · Sin conexión, la app decía "contraseña incorrecta"

- **Prueba:** SIN-01, login en modo avión.
- **Qué pasó:** la app mostró *"Correo electrónico o contraseña incorrectos."*, aunque la contraseña era correcta y lo que faltaba era la conexión.
- **Por qué no lo detectó la automatización:** la prueba solo verificaba que la persona no entrara. El defecto se encontró al **revisar la captura de evidencia**.
- **Impacto:** la persona podría creer que olvidó su contraseña y pedir recuperarla sin necesidad.
- **Causa:** el login mostraba ese mensaje ante **cualquier** error, también cuando el servidor no respondía.
- **Corrección:** el login ahora distingue el tipo de error:
  - sin respuesta del servidor (sin internet, servidor apagado o IP equivocada): *"No hay conexión con el servidor. Revisa tu internet y vuelve a intentarlo."*;
  - error del servidor (500 o más): *"El servidor tuvo un problema. Intenta de nuevo en unos minutos."*;
  - credenciales incorrectas: se mantiene *"Correo electrónico o contraseña incorrectos."*.
- **Archivo modificado:** `mobile-app/src/app/pages/auth/login/login.page.ts`.
- **Pruebas agregadas:**
  - 2 pruebas automáticas en `login.page.spec.ts`: "sin conexión no dice que la contraseña está mal" y "con credenciales incorrectas sí lo dice";
  - la prueba de uso `05_sin_conexion.yaml` ahora verifica el mensaje nuevo.
- **Estado:** ✅ corregido y verificado el 18/11/2026 a las 13:22. Con el APK nuevo, en modo avión, la app muestra *"No hay conexión con el servidor. Revisa tu internet y vuelve a intentarlo."* (evidencia: `05_sin_conexion_2026-11-18_1322/05_sin_conexion.png`).

### D-02 · Sin permiso de ubicación, el aviso desaparecía a los 2 segundos

- **Prueba:** PERM-A, iniciar la ruta del conductor con el permiso de ubicación denegado.
- **Qué pasó:**
  - el teléfono quedó **sin permiso de ubicación** (verificado con `adb`: `ACCESS_FINE_LOCATION granted=false`);
  - la ruta siguió en curso, como corresponde, porque la regla es permitir la acción y registrar "Sin ubicación verificada";
  - **la pantalla no mostraba ningún aviso visible:** el aviso era un mensaje flotante de unos 2 segundos;
  - el furgón no aparecía en el mapa.
- **Impacto:** el conductor podía hacer todo el recorrido **sin compartir su ubicación y sin darse cuenta**. El apoderado no ve el furgón, y las subidas y entregas quedan como "Sin ubicación verificada".
- **Corrección:** en la pantalla de la ruta hay un **aviso fijo** mientras el teléfono no entregue la ubicación. Desaparece solo cuando vuelve el GPS:
  - permiso denegado: *"Ubicación desactivada: el apoderado no ve el furgón. Actívala en Ajustes > Aplicaciones > Rutas Seguras > Permisos > Ubicación."*;
  - GPS apagado o sin señal: *"No se puede obtener tu ubicación: revisa que el GPS del teléfono esté encendido."*;
  - en el simulador de ruta no aparece, porque ahí la posición la entrega la app.
- **Archivos modificados:** `mobile-app/src/app/pages/conductor/ruta-activa/ruta-activa.page.ts`, `.html` y `.scss`.
- **Pruebas actualizadas:** `06_ubicacion_denegada.yaml`, `07_ubicacion_permitida.yaml` y `08_quitar_permiso_en_ruta.yaml` ahora verifican el aviso fijo.
- **Estado:** ✅ corregido y verificado el 18/11/2026 a las 13:24. Con el permiso denegado, la pantalla de la ruta muestra el aviso fijo amarillo *"Ubicación desactivada…"* y la ruta sigue en curso, sin que la app se cierre (evidencia: `06_ubicacion_denegada_2026-11-18_1324/A_ubicacion_denegada.png`).

---

## 2.1 Observaciones (no bloquean la prueba)

### O-01 · Pantalla "Escanear QR" sin permiso de cámara

- **Prueba:** PERM-E. El mensaje de error correcto **sí aparece**, por eso la prueba se aprueba.
- **Detalles visuales encontrados en la captura:**
  1. El indicador superior dice **"ESCANER ACTIVO"**, con un punto verde, aunque la cámara no funciona. Además, a "ESCANER" le falta la tilde: "ESCÁNER".
  2. El recuadro de la cámara muestra un **ícono grande de "reproducir" (▶)**, que es el video vacío del teléfono. Parece un botón que no hace nada.
  3. El mensaje de error se ve **muy desteñido** (poco contraste). Puede ser la animación de entrada, pero hay que confirmarlo.
- **Impacto:** bajo. Un conductor podría creer que el escáner está funcionando.
- **Propuesta:** sin cámara, mostrar el indicador como "Cámara no disponible" (en rojo o gris), ocultar el video vacío y asegurar que el mensaje se lea con buen contraste.
- **Estado:** registrado; la corrección queda a decisión del equipo.

### O-02 · La notificación push no aparece como aviso flotante

- **Prueba:** PUSH. La notificación llega y se ve en la barra de notificaciones, por eso la prueba se aprueba.
- **Detalle:** no aparece como aviso flotante (el cartel que baja desde arriba de la pantalla). El registro de Android muestra `importance=3`: la app usa el canal de notificaciones por defecto, que tiene importancia normal.
- **Impacto:** medio. Un aviso urgente como "No se presentó al furgón" podría pasar desapercibido hasta que el apoderado revise el teléfono.
- **Propuesta:** crear en la app un canal de importancia alta y que el servidor envíe las notificaciones por ese canal. Requiere un APK nuevo, y en los teléfonos que ya tienen la app hay que reinstalarla.
- **Estado:** registrado; la corrección queda a decisión del equipo.

## 2.2 Resultado de la prueba de carga

### R-01 · Rendimiento con 30 usuarios simultáneos

- **Escenario:**
  - sube de 0 a 10 usuarios en 30 s, de 10 a 30 en 1 minuto y baja a 0 en 30 s;
  - cada usuario consulta sus hijos y sus notificaciones (como apoderado), y el Dashboard y la lista de rutas (como administrador).
- **Resultados:**

| Métrica | Valor |
|---|---|
| Peticiones | 762 (6,1 por segundo) |
| Respuestas correctas | 100% (762 de 762) |
| Errores | 0% |
| Tiempo de respuesta: mediana | 0,95 s |
| Tiempo de respuesta: promedio | 2,32 s |
| Tiempo de respuesta: p95 | 10,81 s (objetivo: menos de 1 s → **no cumple**) |
| Tiempo de respuesta: máximo | 13,72 s |

- **Tiempo de cada consulta sola, sin carga:**

| Consulta | Tiempo |
|---|---|
| Mis hijos | 0,09 s |
| Notificaciones | 0,02 s |
| Dashboard | 0,07 s |
| Lista de rutas | 0,4 a 0,6 s |

- **Análisis:** cada consulta es rápida por sí sola. La demora aparece cuando muchas personas consultan a la vez y las peticiones se hacen fila. El entorno de pruebas usa el servidor de desarrollo de Django (`runserver`) y SQLite, que no están pensados para atender en paralelo. La lista de rutas del panel es la consulta más costosa.
- **Conclusión:** el sistema es **correcto y estable bajo carga** (sin errores ni caídas), pero en el entorno de desarrollo **no alcanza el tiempo de respuesta objetivo** con 30 usuarios simultáneos. Esto confirma las condiciones de puesta en marcha que ya están en la Planificación.
- **Recomendaciones para producción:**
  - migrar a PostgreSQL;
  - usar un servidor de aplicaciones con varios procesos (Gunicorn o uWSGI);
  - optimizar la consulta de la lista de rutas.

## 3. Verificación después de las correcciones

- **App móvil:** compila sin errores, y sus pruebas automáticas pasan (46 en total: las 44 anteriores más las 2 nuevas del login).
- **APK nuevo:** generado el 18/11/2026 a las 13:17 e instalado en el teléfono de pruebas. Copia en `documentos/apk/RutasSeguras-demo.apk`.
- **Repetición:** SIN-01 y PERM-A se repitieron con el APK nuevo el 18/11/2026 y **ambas aprobaron**. Las capturas muestran los mensajes nuevos.
- **Ajuste de las pruebas:** se agregó el subflujo `_cerrar_sesion_si_hay.yaml`, para que cada prueba de login parta sin una sesión abierta de otra prueba. La prueba de sin conexión ahora desactiva siempre el modo avión al terminar (`onFlowComplete`).

---

## 4. Observaciones del proceso

- **Campos sin etiqueta:** los campos de correo y contraseña del login no exponen su nombre a las herramientas de accesibilidad, así que Maestro los toca por posición en la pantalla. No afecta al usuario, pero mejoraría la accesibilidad (lectores de pantalla). Queda como mejora futura.
- **Revisar siempre las capturas:** una prueba automatizada que pasa no garantiza que el comportamiento sea correcto, como mostró D-01.
- **Ajustes de las pruebas durante la ejecución:** la página de la ruta se desplaza deslizando desde abajo, porque desde el centro se mueve el mapa; "No se presentó" pide una confirmación (OK) que la prueba responde; el GPS se apaga con `adb shell cmd location set-location-enabled false` desde `correr.ps1`.
- **Prueba de GPS:**
  - el primer intento (12:20) falló porque a velocidad x10 el furgón llegaba a la casa antes de que la prueba alcanzara a ver el texto "Avanzando…"; se quitó esa espera;
  - el resumen del segundo intento marcó "FALLO" por un error del script, que no leía el código de salida del vigilante; todos los pasos y el vigilante habían aprobado, y el script se corrigió para leer el resultado desde `gps_resumen.txt`.
- **Regla de los 100 m, verificada en los dos sentidos:** sin GPS (PERM-C2), la ausencia se registra con "Sin ubicación verificada"; con el furgón en la casa (GPS), se registra sin esa nota.
- **Avisos de la consola:** los avisos de Java (`sun.misc.Unsafe`) que muestra Maestro y los íconos que la consola de Windows no dibuja no afectan los resultados.
- **Pruebas con dos teléfonos (QR y push):**
  - el primer intento de push marcó "FALLO" en la verificación con `adb`, aunque la notificación sí llegó. PowerShell leía mal las tildes que entrega `adb`; se corrigió leyendo la salida como UTF-8 y buscando un texto sin tildes;
  - en el QR, el botón del estudiante dice "🎓 Tomás Morales Soto" (con un emoji al inicio), así que la búsqueda se cambió a `.*Tom.s Morales.*`;
  - después de leer el QR, la app pide tocar "Confirmar subida al furgón"; la prueba no lo hacía y se quedaba esperando;
  - el script mostraba "APROBADA" aunque Maestro fallara, porque la función devolvía también el texto que imprimía Maestro. Se corrigió y se revisó que la aprobación del push fuera real (0 pasos fallidos en sus tres flujos).
