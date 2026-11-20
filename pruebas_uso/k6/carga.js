// Prueba de carga del backend de Rutas Seguras.
// Ejecutar (con Django corriendo y los datos de prueba cargados):
//   k6 run --summary-export=resultado_carga.json carga.js
import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  stages: [
    { duration: '30s', target: 10 }, // sube de 0 a 10 usuarios
    { duration: '1m', target: 30 },  // sube a 30 usuarios
    { duration: '30s', target: 0 },  // baja a 0
  ],
  thresholds: {
    http_req_duration: ['p(95)<1000'], // el 95% de las respuestas en menos de 1 segundo
    http_req_failed: ['rate<0.01'],    // menos de 1% de errores
  },
};

const BASE = 'http://127.0.0.1:8000/api';
const JSON_HEADERS = { headers: { 'Content-Type': 'application/json' } };

function login(email) {
  const r = http.post(`${BASE}/auth/login/`, JSON.stringify({ email, password: 'Prueba1234' }), JSON_HEADERS);
  check(r, { [`login ${email}`]: (res) => res.status === 200 });
  return r.json('token');
}

// Se inicia sesión una vez con cada rol y los usuarios virtuales reutilizan esos tokens.
export function setup() {
  return {
    apoderado: login('apoderado1@prueba.cl'),
    admin: login('admin1@prueba.cl'),
  };
}

export default function (tokens) {
  const apoderado = { headers: { Authorization: `Token ${tokens.apoderado}` } };
  const admin = { headers: { Authorization: `Token ${tokens.admin}` } };

  // Lo que consulta un apoderado al abrir la app.
  check(http.get(`${BASE}/estudiantes/`, apoderado), { 'mis hijos 200': (r) => r.status === 200 });
  check(http.get(`${BASE}/notificaciones/`, apoderado), { 'notificaciones 200': (r) => r.status === 200 });

  // Lo que consulta un administrador en el panel.
  check(http.get(`${BASE}/dashboard/stats/`, admin), { 'dashboard 200': (r) => r.status === 200 });
  check(http.get(`${BASE}/rutas-admin/`, admin), { 'rutas 200': (r) => r.status === 200 });

  sleep(1);
}
