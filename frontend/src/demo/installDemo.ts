/**
 * Demo estate for local review. Installed only when VITE_DEMO=1.
 * Harbour Trust keeps aix-lab-01. Scores move across 30 days.
 */
const DAY = 86400000

const clients = [
  { id: 'harbour', name: 'Harbour Trust', is_active: true },
  { id: 'meridian', name: 'Meridian Bank', is_active: true },
  { id: 'northwind', name: 'Northwind Power', is_active: true },
]

type Metric = { value: number; unit: string; severity: string; threshold_warning?: number; threshold_critical?: number }

function metric(value: number, unit: string, severity: string, warning?: number, critical?: number): Metric {
  return { value, unit, severity, threshold_warning: warning, threshold_critical: critical }
}

const systems = [
  {
    id: 'aix-lab-01', hostname: 'aix-lab-01', tenant_id: 'harbour', machine_id: 'AIX-LAB-01', os_version: 'AIX 7.2',
    score: 41, status: 'critical',
    categories: {
      paging_swap: { status: 'critical', metrics: { paging_space_used_percent: metric(94, '%', 'critical', 80, 90) } },
      filesystem: { status: 'critical', metrics: { capacity_percent: metric(93, '%', 'critical', 80, 90) } },
      cpu_processor: { status: 'moderate', metrics: { logical_cpu_count: { value: 8, unit: '' }, utilization_percent: metric(86, '%', 'moderate', 80, 90) } },
      memory: { status: 'pass', metrics: { configured_memory_mb: { value: 32768, unit: 'mb' }, memory_used_percent: metric(62, '%', 'pass', 85, 95) } },
      disk_storage_performance: { status: 'pass', metrics: { total_storage_gb: { value: 900, unit: 'GB' } } },
      network: { status: 'pass', inventory: { interfaces: [{ name: 'ent0' }, { name: 'ent1' }] }, metrics: {} },
    },
  },
  {
    id: 'p730-app-02', hostname: 'p730-app-02', tenant_id: 'harbour', machine_id: 'P730-APP-02', os_version: 'AIX 7.3',
    score: 68, status: 'moderate',
    categories: {
      disk_storage_performance: { status: 'moderate', metrics: { read_latency_ms: metric(28, 'ms', 'moderate', 15, 30) } },
      cpu_processor: { status: 'pass', metrics: { utilization_percent: metric(44, '%', 'pass', 80, 90) } },
    },
  },
  {
    id: 'vios-01', hostname: 'vios-01', tenant_id: 'harbour', machine_id: 'VIOS-01', os_version: 'VIOS 3.1',
    score: 96, status: 'pass',
    categories: {
      cpu_processor: { status: 'pass', metrics: { utilization_percent: metric(18, '%', 'pass', 80, 90) } },
      memory: { status: 'pass', metrics: { memory_used_percent: metric(41, '%', 'pass', 85, 95) } },
    },
  },
  {
    id: 'p740-db-01', hostname: 'p740-db-01', tenant_id: 'meridian', machine_id: 'P740-DB-01', os_version: 'AIX 7.3',
    score: 52, status: 'critical',
    categories: {
      memory: { status: 'critical', metrics: { memory_used_percent: metric(97, '%', 'critical', 85, 95) } },
      mpio_multipathing: { status: 'moderate', metrics: { failed_paths: metric(1, 'count', 'moderate', 1, 2) } },
      filesystem: { status: 'pass', metrics: { capacity_percent: metric(61, '%', 'pass', 80, 90) } },
    },
  },
  {
    id: 'p740-mq-01', hostname: 'p740-mq-01', tenant_id: 'meridian', machine_id: 'P740-MQ-01', os_version: 'AIX 7.2',
    score: 81, status: 'low',
    categories: {
      network: { status: 'low', metrics: { error_percent: metric(1.4, '%', 'low', 1, 5) } },
      cpu_processor: { status: 'pass', metrics: { utilization_percent: metric(33, '%', 'pass', 80, 90) } },
    },
  },
  {
    id: 'e870-batch-01', hostname: 'e870-batch-01', tenant_id: 'northwind', machine_id: 'E870-BATCH-01', os_version: 'AIX 7.3',
    score: 94, status: 'pass',
    categories: {
      cpu_processor: { status: 'pass', metrics: { utilization_percent: metric(22, '%', 'pass', 80, 90) } },
      paging_swap: { status: 'pass', metrics: { paging_space_used_percent: metric(12, '%', 'pass', 80, 90) } },
    },
  },
]

function history(score: number) {
  const points = []
  const start = Date.now() - 29 * DAY
  for (let i = 0; i < 30; i += 1) {
    const wave = Math.round(Math.sin(i / 4) * 6 + ((i % 5) - 2))
    const day = new Date(start + i * DAY)
    points.push({
      day: day.toISOString().slice(0, 10),
      timestamp: day.toISOString(),
      score: Math.max(8, Math.min(99, score + wave - (i > 24 ? 4 : 0))),
    })
  }
  points[points.length - 1].score = score
  return points
}

function estateSummary() {
  return {
    assets: systems.map((system) => ({
      id: system.id,
      hostname: system.hostname,
      tenant_id: system.tenant_id,
      machine_id: system.machine_id,
      os_version: system.os_version,
      overall_score: system.score,
      overall_status: system.status,
      generated_at: new Date().toISOString(),
      upload_id: `up-${system.id}`,
      categories: system.categories,
      history: history(system.score),
    })),
  }
}

const alerts = [
  { id: 'al-1', title: 'Paging space at 94% on aix-lab-01', severity: 'critical', status: 'open', created_at: new Date(Date.now() - 2 * 3600000).toISOString(), asset_id: 'aix-lab-01', client_id: 'harbour', category_key: 'paging_swap', metric_key: 'paging_space_used_percent', metric_value: 94, metric_unit: '%' },
  { id: 'al-2', title: 'Filesystem /var at 93% on aix-lab-01', severity: 'critical', status: 'acknowledged', created_at: new Date(Date.now() - 5 * 3600000).toISOString(), asset_id: 'aix-lab-01', client_id: 'harbour', category_key: 'filesystem', metric_value: 93, metric_unit: '%' },
  { id: 'al-3', title: 'Read latency 28 ms on p730-app-02', severity: 'warning', status: 'open', created_at: new Date(Date.now() - 26 * 3600000).toISOString(), asset_id: 'p730-app-02', client_id: 'harbour', category_key: 'disk_storage_performance', metric_value: 28, metric_unit: 'ms' },
  { id: 'al-4', title: 'Memory used 97% on p740-db-01', severity: 'critical', status: 'escalated', created_at: new Date(Date.now() - 8 * 3600000).toISOString(), asset_id: 'p740-db-01', client_id: 'meridian', category_key: 'memory', metric_value: 97, metric_unit: '%' },
  { id: 'al-5', title: 'Failed path on hdisk2, p740-db-01', severity: 'warning', status: 'open', created_at: new Date(Date.now() - 50 * 3600000).toISOString(), asset_id: 'p740-db-01', client_id: 'meridian', category_key: 'mpio_multipathing', metric_value: 1, metric_unit: 'count' },
  { id: 'al-6', title: 'Network errors cleared on p740-mq-01', severity: 'informational', status: 'resolved', created_at: new Date(Date.now() - 3 * DAY).toISOString(), asset_id: 'p740-mq-01', client_id: 'meridian' },
]

function page(items: unknown[]) {
  if (localStorage.getItem('baseline-demo-empty') === '1') {
    return { items: [], total: 0, pages: 1, data: [] }
  }
  return { items, total: items.length, pages: 1, data: items }
}

function asset(id: string) {
  return systems.find((item) => item.id === id)
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

export function installDemo() {
  const original = window.fetch.bind(window)
  window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    if (!url.includes('/api/')) return original(input, init)
    const path = url.replace(/^https?:\/\/[^/]+/, '')
    const empty = localStorage.getItem('baseline-demo-empty') === '1'
    if (path.includes('/auth/login')) {
      return json({ access_token: 'demo', mfa_required: false })
    }
    if (path.includes('/auth/me')) {
      return json({ id: 'u1', email: 'ada@harbour.example', full_name: 'Ada Mensah', role: 'PLATFORM_ADMIN', session_timeout_minutes: 30 })
    }
    if (path.includes('/settings/workspace')) {
      return json({
        product_name: 'Baseline',
        login_title: 'Sign in',
        login_text: 'Health checks for the AIX estate.',
        primary_color: '#1C1917',
        accent_color: '#9C4221',
      })
    }
    if (path.includes('/settings/onboarding')) return json({ dismissed: true, steps: { branding: true, rulebook: true, client: true, upload: true } })
    if (path.includes('/settings/organization')) return json({ name: 'Baseline', legal_name: 'Baseline' })
    if (path.includes('/settings/profile')) return json({ full_name: 'Ada Mensah', email: 'ada@harbour.example', role: 'PLATFORM_ADMIN' })
    if (path.includes('/settings/integrations')) return json({ items: [{ name: 'Twilio SMS', configured: false }] })
    if (path.includes('/clients/') && path.includes('/system-groups')) return json([])
    if (path.includes('/clients/') && path.includes('/business-units')) return json([])
    if (/\/clients\/[^/?]+$/.test(path)) {
      const id = path.split('/').pop() || ''
      return json(clients.find((client) => client.id === id) || clients[0])
    }
    if (path.includes('/clients')) return json(page(clients))
    if (path.includes('/estate-summary')) return json(empty ? { assets: [] } : estateSummary())
    if (path.includes('/analysis/by-asset/')) {
      const id = path.split('/by-asset/')[1]?.split('?')[0]
      const system = asset(id || '')
      if (!system) return json({ items: [] })
      const stamps = [0, 7, 14, 21, 28].map((days, index) => {
        const when = new Date(Date.now() - days * DAY).toISOString()
        return { upload_id: index === 0 ? `up-${system.id}` : `up-${system.id}~d${days}`, status: 'completed', overall_health_score: Math.min(99, system.score + days / 2), overall_status: system.status, generated_at: when, completed_at: when }
      })
      return json({ items: stamps })
    }
    if (path.includes('/analysis/upload/') && path.includes('/analysis')) {
      const raw = path.split('/upload/')[1]?.split('/')[0] || ''
      const previous = raw.includes('~')
      const id = raw.replace(/^up-/, '').replace(/~d\d+$/, '')
      const system = asset(id)
      if (!system) return json({})
      const days = previous ? Number(raw.match(/~d(\d+)/)?.[1] || 7) : 0
      const categories = JSON.parse(JSON.stringify(system.categories))
      const paging = categories.paging_swap?.metrics?.paging_space_used_percent
      if (previous && paging) paging.value = Math.max(10, paging.value - Math.round(days * 12 / 7))
      const cpu = categories.cpu_processor?.metrics?.utilization_percent
      if (previous && cpu) cpu.value = Math.max(10, cpu.value - 8)
      return json({
        overall_health_score: system.score,
        overall_status: system.status,
        parsed_metrics: { os_version: system.os_version, hostname: system.hostname, categories, date: new Date(Date.now() - days * DAY).toISOString() },
        health_checks: [],
      })
    }
    if (/\/assets\/[^/?]+$/.test(path) && !path.includes('reassess')) {
      const id = path.split('/assets/')[1]?.split('?')[0]
      const system = asset(id || '')
      if (!system) return json({ detail: 'Not found' }, 404)
      return json({ ...system, status: 'ONLINE', health_score: system.score, system_type: 'AIX' })
    }
    if (path.includes('/assets')) return json(page(systems.map((system) => ({ ...system, status: 'ONLINE', health_score: system.score, system_type: 'AIX' }))))
    if (path.includes('/alerts/policies')) return json({ items: [{ id: 'pol-1', name: 'Page on critical', severity_filter: 'critical', is_active: true, escalation_delay_minutes: 15, notify_channels: ['email'], client_id: 'harbour' }] })
    if (path.includes('/maintenance-windows')) return json([{ id: 'mw-1', name: 'Quarterly firmware', asset_id: 'aix-lab-01', starts_at: new Date(Date.now() + DAY).toISOString(), ends_at: new Date(Date.now() + DAY + 4 * 3600000).toISOString(), client_id: 'harbour' }])
    if (path.includes('/oncall')) return json([{ id: 'oc-1', user_name: 'Ada Mensah', name: 'Primary', paused: false }])
    if (path.includes('/alerts/groups')) return json([{ id: 'g-1', category: 'paging', severity: 'critical', asset_id: 'aix-lab-01', count: 2 }])
    if (path.includes('/alerts')) return json(page(alerts))
    if (path.includes('/upload')) {
      const wanted = new URL(path, 'http://demo.local').searchParams.get('asset_id')
      const source = wanted ? systems.filter((system) => system.id === wanted) : systems.slice(0, 4)
      const rows = source.flatMap((system) => [0, 7].map((days) => ({
        upload_id: days === 0 ? `up-${system.id}` : `up-${system.id}~d${days}`,
        original_name: system.id === 'aix-lab-01' ? 'aix-lab-01.txt' : `${system.hostname}.tar.gz`,
        file_size: 180000,
        status: 'completed',
        created_at: new Date(Date.now() - days * DAY).toISOString(),
        asset_id: system.id,
      })))
      return json(page(rows))
    }
    if (path.includes('/reports/builder/catalog')) return json({ types: ['kpi', 'table', 'chart', 'text', 'findings', 'recommendations'], kpis: [{ key: 'worst_score', label: 'Worst score' }], datasets: [{ key: 'assets', label: 'Systems', columns: [{ key: 'hostname', label: 'System' }] }], series: [{ key: 'scores', label: 'Scores' }], max_blocks: 40 })
    if (path.includes('/reports/builder')) return json({ items: [] })
    if (path.includes('/reports/templates')) return json([{ id: 'tpl-exec', name: 'executive', description: 'Health audit' }])
    if (path.includes('/reports/schedules')) return json([])
    if (path.includes('/reports')) return json(page([{ id: 'rep-1', template_name: 'executive', client_id: 'harbour', status: 'completed', created_at: new Date().toISOString(), completed_at: new Date().toISOString(), file_size: 240000 }]))
    if (path.includes('/users/custom-roles')) return json([])
    if (path.includes('/users')) return json(page([
      { id: 'u1', email: 'ada@harbour.example', full_name: 'Ada Mensah', role: 'PLATFORM_ADMIN', mfa_enabled: true, is_active: true, last_login: new Date().toISOString() },
      { id: 'u2', email: 'leo@meridian.example', full_name: 'Leo Okonkwo', role: 'CLIENT_ADMIN', client_id: 'meridian', mfa_enabled: true, is_active: true, last_login: new Date(Date.now() - DAY).toISOString() },
      { id: 'u3', email: 'nia@northwind.example', full_name: 'Nia Berg', role: 'OPERATOR', client_id: 'northwind', mfa_enabled: false, is_active: true, last_login: new Date(Date.now() - 4 * DAY).toISOString() },
      { id: 'u4', email: 'sam@harbour.example', full_name: 'Sam Iqbal', role: 'READ_ONLY', client_id: 'harbour', mfa_enabled: true, is_active: true, last_login: new Date(Date.now() - 2 * DAY).toISOString() },
    ]))
    if (path.includes('/audit/summary')) return json({ total: 4, today: 2 })
    if (path.includes('/audit')) return json(page([
      { id: 'au-1', action: 'upload.completed', actor_email: 'ada@harbour.example', created_at: new Date().toISOString(), target: 'aix-lab-01.txt', ip_address: '10.2.0.14' },
      { id: 'au-2', action: 'alert.acknowledged', actor_email: 'ada@harbour.example', created_at: new Date(Date.now() - 3600000).toISOString(), target: 'al-2', ip_address: '10.2.0.14' },
      { id: 'au-3', action: 'report.generated', actor_email: 'leo@meridian.example', created_at: new Date(Date.now() - DAY).toISOString(), target: 'Health audit', ip_address: '10.8.1.4' },
      { id: 'au-4', action: 'user.invited', actor_email: 'ada@harbour.example', created_at: new Date(Date.now() - 2 * DAY).toISOString(), target: 'sam@harbour.example', ip_address: '10.2.0.14' },
    ]))
    if (path.includes('/scripts')) return json(page([{ id: 'sc-1', name: 'aix-snap', current: { version: '1.4.2' }, updated_at: new Date().toISOString() }]))
    if (path.includes('/system-types')) return json({ items: [{ id: 'aix', code: 'AIX', name: 'AIX', label: 'AIX', is_active: true, versions: [{ id: 'aix72', label: '7.2' }, { id: 'aix73', label: '7.3' }] }, { id: 'vios', code: 'VIOS', name: 'VIOS', label: 'VIOS', is_active: true, versions: [{ id: 'v31', label: '3.1' }] }] })
    if (path.includes('/auth/security-policy')) return json({ min_length: 12, require_mfa: true, session_timeout_minutes: 30 })
    if (path.includes('/auth/api-keys')) return json([])
    if (path.includes('/auth/login-history')) return json({ items: [] })
    if (path.includes('/settings/notifications')) return json({ email_enabled: true })
    if (path.includes('/settings/assessment')) return json({ categories: [] })
    if (path.includes('/settings/grades')) return json({ items: [] })
    if (path.includes('/settings/rulebooks')) return json({ items: [] })
    if (path.includes('/operations') || path.includes('/maintenance') || path.includes('/oncall')) return json(page([]))
    return json(page([]))
  }
}
