// k6 load test for the Baseline API.
//
//   TOKEN=$(SMOKE_STATE=/tmp/baseline-smoke-state.json python tests/load/get_token.py)
//   docker run --rm -i --network baseline-internal -e TOKEN -e BASE=http://kong:8000 \
//     -v "$PWD/tests/load:/load" grafana/k6 run /load/api.js
//
// BASE=http://kong:8000 measures the gateway and services. Through nginx
// (https://<host>) the per-IP edge limit (60 requests per minute, burst 20)
// answers most of this load with 429, which is the intended protection.
import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter, Rate } from 'k6/metrics';

const BASE = __ENV.BASE || 'http://kong:8000';
// Each virtual user gets its own client address (Kong trusts X-Real-IP from
// nginx), so the per-IP limits behave as they would for real users.
const H = () => ({ headers: { Authorization: `Bearer ${__ENV.TOKEN}`, 'X-Real-IP': `10.77.${Math.floor(__VU / 250)}.${__VU % 250 + 1}` } });
export const serverErrors = new Rate('server_errors');
export const limited = new Counter('rate_limited_429');

// PROFILE=browse (default): 100 users with think time.
// PROFILE=stress: 200 users, no think time, to find the throughput ceiling.
// PROFILE=deploy: 30 users for DURATION (default 8m) while
//   scripts/rolling-deploy.sh runs, to prove deploys drop no requests.
const PROFILE = __ENV.PROFILE || 'browse';
const SCENARIOS = {
  browse: { executor: 'ramping-vus', startVUs: 0,
    stages: [{ duration: '30s', target: 50 }, { duration: '90s', target: 100 }, { duration: '30s', target: 0 }] },
  stress: { executor: 'constant-vus', vus: 200, duration: '60s' },
  deploy: { executor: 'constant-vus', vus: 30, duration: __ENV.DURATION || '8m' },
};

export const options = {
  scenarios: { [PROFILE]: SCENARIOS[PROFILE] },
  thresholds: {
    server_errors: [PROFILE === 'deploy' ? 'rate==0' : 'rate<0.01'],
    'http_req_duration{kind:read,expected_response:true}': ['p(95)<800'],
  },
};

const READS = [
  '/api/v1/clients/', '/api/v1/assets/', '/api/v1/alerts/', '/api/v1/reports/',
  '/api/v1/reports/builder/catalog', '/api/v1/system-types/',
];

export default function () {
  const path = READS[Math.floor(Math.random() * READS.length)];
  const r = http.get(`${BASE}${path}`, Object.assign({ tags: { kind: 'read', name: path } }, H()));
  serverErrors.add(r.status >= 500);
  if (r.status === 429) limited.add(1);
  check(r, { 'not 5xx': (x) => x.status < 500, '200': (x) => x.status === 200 });
  if (PROFILE !== 'stress') sleep(0.5 + Math.random()); // think time: 100 users is about 60 requests per second
}
