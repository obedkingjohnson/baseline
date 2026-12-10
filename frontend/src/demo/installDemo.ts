/**
 * Demo estate for local review. Installed only when VITE_DEMO=1.
 * Harbour Trust keeps aix-lab-01. Scores move across 30 days.
 */
const DAY = 86400000

const clients = [
  { id: 'harbour', name: 'Harbour Trust', is_active: true, industry: 'Financial services' },
  { id: 'meridian', name: 'Meridian Bank', is_active: true, industry: 'Banking' },
  { id: 'northwind', name: 'Northwind Power', is_active: true, industry: 'Energy' },
  { id: 'lumen', name: 'Lumen Archive', is_active: true, industry: 'Archive' },
]

const ago = (hours: number) => new Date(Date.now() - hours * 3600000).toISOString()

const businessUnits: Record<string, { id: string; name: string; description: string; client_id: string; created_at: string }[]> = {
  harbour: [
    { id: 'bu-harbour-ops', name: 'Operations', description: 'Production AIX and VIOS hosts', client_id: 'harbour', created_at: ago(30) },
    { id: 'bu-harbour-data', name: 'Data services', description: 'Reporting capacity held for the next host', client_id: 'harbour', created_at: ago(24 * 20) },
  ],
  meridian: [
    { id: 'bu-meridian', name: 'Operations', description: 'Core banking systems', client_id: 'meridian', created_at: ago(24 * 40) },
  ],
  northwind: [
    { id: 'bu-northwind', name: 'Generation', description: 'Batch and plant systems', client_id: 'northwind', created_at: ago(24 * 15) },
  ],
  lumen: [],
}

const systemGroups: Record<string, { id: string; name: string; description: string; business_unit_id: string; created_at: string }[]> = {
  harbour: [
    { id: 'sg-harbour-core', name: 'Core systems', description: 'Lab and application hosts', business_unit_id: 'bu-harbour-ops', created_at: ago(28) },
    { id: 'sg-harbour-vios', name: 'Virtual I/O', description: 'VIOS hosts', business_unit_id: 'bu-harbour-ops', created_at: ago(26) },
    { id: 'sg-harbour-report', name: 'Reporting', description: 'Reserved for the next host', business_unit_id: 'bu-harbour-data', created_at: ago(24 * 12) },
  ],
  meridian: [
    { id: 'sg-meridian', name: 'AIX estate', description: 'Database and messaging', business_unit_id: 'bu-meridian', created_at: ago(24 * 40) },
  ],
  northwind: [
    { id: 'sg-northwind', name: 'AIX estate', description: 'Batch estate', business_unit_id: 'bu-northwind', created_at: ago(24 * 15) },
  ],
  lumen: [],
}

function groupIdFor(systemId: string, tenantId: string) {
  if (systemId === 'vios-01') return 'sg-harbour-vios'
  if (tenantId === 'harbour') return 'sg-harbour-core'
  return `sg-${tenantId}`
}

const clientProfiles: Record<string, Record<string, unknown>> = {
  harbour: {
    industry: 'Financial services',
    contact_name: 'Ada Mensah',
    contact_email: 'ada@harbour.example',
    contact_phone: '+44 20 7946 0991',
    address: { street: '18 Wharf Lane', city: 'London', country: 'United Kingdom' },
    created_at: '2026-03-12T09:14:00Z',
  },
  meridian: {
    industry: 'Banking',
    contact_name: 'Leo Okonkwo',
    contact_email: 'leo@meridian.example',
    address: { street: '4 King Street', city: 'Lagos', country: 'Nigeria' },
    created_at: '2026-02-02T08:00:00Z',
  },
  northwind: {
    industry: 'Energy',
    contact_name: 'Nia Berg',
    contact_email: 'nia@northwind.example',
    address: { city: 'Bergen', country: 'Norway' },
    created_at: '2026-04-18T10:30:00Z',
  },
  lumen: {
    industry: 'Archive',
    contact_name: 'Sam Iqbal',
    contact_email: 'sam@lumen.example',
    created_at: '2026-11-02T10:00:00Z',
  },
}

type Metric = { value: number; unit: string; severity: string; threshold_warning?: number; threshold_critical?: number; score?: number }

function metric(value: number, unit: string, severity: string, warning?: number, critical?: number, score?: number): Metric {
  return { value, unit, severity, threshold_warning: warning, threshold_critical: critical, ...(score === undefined ? {} : { score }) }
}

const systems = [
  {
    id: 'aix-lab-01', hostname: 'aix-lab-01', tenant_id: 'harbour', machine_id: 'AIX-LAB-01', ip_address: '192.168.8.45', os_version: 'AIX 7.2',
    score: 39, status: 'critical',
    categories: {
      paging_swap: { status: 'critical', metrics: { paging_space_used_percent: metric(94, '%', 'critical', 80, 90, 39) } },
      filesystem: { status: 'critical', metrics: { capacity_percent: metric(93, '%', 'critical', 80, 90, 39) } },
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
      disk_storage_performance: { status: 'moderate', metrics: { read_latency_ms: metric(28, 'ms', 'moderate', 15, 30, 68) } },
      cpu_processor: { status: 'pass', metrics: { utilization_percent: metric(44, '%', 'pass', 80, 90) } },
    },
  },
  {
    id: 'vios-01', hostname: 'vios-01', tenant_id: 'harbour', machine_id: 'VIOS-01', os_version: 'VIOS 3.1',
    score: 96, status: 'pass',
    categories: {
      cpu_processor: { status: 'pass', metrics: { utilization_percent: metric(18, '%', 'pass', 80, 90, 96) } },
      memory: { status: 'pass', metrics: { memory_used_percent: metric(41, '%', 'pass', 85, 95) } },
    },
  },
  {
    id: 'p740-db-01', hostname: 'p740-db-01', tenant_id: 'meridian', machine_id: 'P740-DB-01', os_version: 'AIX 7.3',
    score: 52, status: 'critical',
    categories: {
      memory: { status: 'critical', metrics: { memory_used_percent: metric(97, '%', 'critical', 85, 95, 52) } },
      mpio_multipathing: { status: 'moderate', metrics: { failed_paths: metric(1, 'count', 'moderate', 1, 2) } },
      filesystem: { status: 'pass', metrics: { capacity_percent: metric(61, '%', 'pass', 80, 90) } },
    },
  },
  {
    id: 'p740-mq-01', hostname: 'p740-mq-01', tenant_id: 'meridian', machine_id: 'P740-MQ-01', os_version: 'AIX 7.2',
    score: 81, status: 'low',
    categories: {
      network: { status: 'low', metrics: { error_percent: metric(1.4, '%', 'low', 1, 5, 81) } },
      cpu_processor: { status: 'pass', metrics: { utilization_percent: metric(33, '%', 'pass', 80, 90) } },
    },
  },
  {
    id: 'e870-batch-01', hostname: 'e870-batch-01', tenant_id: 'northwind', machine_id: 'E870-BATCH-01', os_version: 'AIX 7.3',
    score: 94, status: 'pass',
    categories: {
      cpu_processor: { status: 'pass', metrics: { utilization_percent: metric(22, '%', 'pass', 80, 90, 94) } },
      paging_swap: { status: 'pass', metrics: { paging_space_used_percent: metric(12, '%', 'pass', 80, 90) } },
    },
  },
]

const HARDWARE: Record<string, { cpu: number; mem: number; disk: number; nics: string[] }> = {
  'aix-lab-01': { cpu: 8, mem: 32768, disk: 900, nics: ['ent0', 'ent1'] },
  'p730-app-02': { cpu: 16, mem: 65536, disk: 1200, nics: ['ent0', 'ent2'] },
  'vios-01': { cpu: 4, mem: 16384, disk: 300, nics: ['ent0'] },
  'p740-db-01': { cpu: 32, mem: 131072, disk: 2400, nics: ['ent0', 'ent1', 'ent2'] },
  'p740-mq-01': { cpu: 8, mem: 32768, disk: 600, nics: ['ent0', 'ent1'] },
  'e870-batch-01': { cpu: 24, mem: 98304, disk: 1800, nics: ['ent0', 'ent4'] },
}

systems.forEach((system) => {
  const spec = HARDWARE[system.id]
  if (!spec) return
  const categories = system.categories as unknown as Record<string, { status?: string; metrics?: Record<string, unknown>; inventory?: { interfaces: { name: string }[] } }>
  const cpu = categories.cpu_processor || (categories.cpu_processor = { status: 'pass', metrics: {} })
  cpu.metrics = cpu.metrics || {}
  if (!cpu.metrics.logical_cpu_count) cpu.metrics.logical_cpu_count = { value: spec.cpu, unit: '' }
  const memory = categories.memory || (categories.memory = { status: 'pass', metrics: {} })
  memory.metrics = memory.metrics || {}
  if (!memory.metrics.configured_memory_mb) memory.metrics.configured_memory_mb = { value: spec.mem, unit: 'mb' }
  const disk = categories.disk_storage_performance || (categories.disk_storage_performance = { status: 'pass', metrics: {} })
  disk.metrics = disk.metrics || {}
  if (!disk.metrics.total_storage_gb) disk.metrics.total_storage_gb = { value: spec.disk, unit: 'GB' }
  const network = categories.network || (categories.network = { status: 'pass', metrics: {} })
  network.metrics = network.metrics || {}
  if (!network.inventory) network.inventory = { interfaces: spec.nics.map((name) => ({ name })) }
})

function history(score: number) {
  const points = []
  const end = new Date()
  end.setUTCHours(12, 0, 0, 0)
  for (let ago = 29; ago >= 0; ago -= 1) {
    const day = new Date(end.getTime() - ago * DAY)
    const index = 29 - ago
    const wave = Math.round(Math.sin(index / 3.2) * 7 + ((index % 5) - 2))
    points.push({
      day: day.toISOString().slice(0, 10),
      timestamp: day.toISOString(),
      score: Math.max(8, Math.min(99, score + wave)),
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
        login_title: 'Welcome back',
        login_text: 'Health checks for every server in the estate.',
        primary_color: '#1C1917',
        accent_color: '#171717',
      })
    }
    if (path.includes('/settings/onboarding')) return json({ dismissed: true, steps: { branding: true, rulebook: true, client: true, upload: true } })
    if (path.includes('/settings/organization')) return json({ name: 'Baseline', legal_name: 'Baseline' })
    if (path.includes('/settings/profile')) return json({ full_name: 'Ada Mensah', email: 'ada@harbour.example', role: 'PLATFORM_ADMIN', mfa_enabled: true, phone: '+44 20 7946 0991', job_title: 'Estate lead' })
    if (path.includes('/settings/integrations')) return json({ items: [{ name: 'Twilio SMS', configured: false }] })
    if (path.includes('/clients/') && path.includes('/system-groups')) {
      const clientId = path.split('/clients/')[1]?.split('/')[0] || 'harbour'
      return json(systemGroups[clientId] || [])
    }
    if (path.includes('/clients/') && path.includes('/business-units')) {
      const clientId = path.split('/clients/')[1]?.split('/')[0] || 'harbour'
      return json(businessUnits[clientId] || [])
    }
    if (/\/clients\/[^/?]+$/.test(path)) {
      const id = path.split('/').pop() || ''
      const client = clients.find((item) => item.id === id) || clients[0]
      return json({ ...client, is_active: true, ...(clientProfiles[client.id] || {}) })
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
      if (previous && paging) paging.value = Math.max(10, paging.value - 12)
      const cpu = categories.cpu_processor?.metrics?.utilization_percent
      if (previous && cpu) cpu.value = Math.max(10, cpu.value - 8)
      const filesystem = categories.filesystem?.metrics?.capacity_percent
      if (previous && filesystem) filesystem.value = Math.max(40, filesystem.value - 6)
      const latency = categories.disk_storage_performance?.metrics?.read_latency_ms
      if (previous && latency) latency.value = Math.max(4, latency.value - 9)
      return json({
        overall_health_score: system.score,
        overall_status: system.status,
        parsed_metrics: { os_version: system.os_version, hostname: system.hostname, ip_address: system.ip_address, categories, date: new Date(Date.now() - days * DAY).toISOString() },
        health_checks: [],
      })
    }
    if (/\/assets\/[^/?]+$/.test(path) && !path.includes('reassess')) {
      const id = path.split('/assets/')[1]?.split('?')[0]
      const system = asset(id || '')
      if (!system) return json({ detail: 'Not found' }, 404)
      return json({ ...system, status: 'ONLINE', health_score: system.score, system_type: 'AIX', score_history: history(system.score) })
    }
    if (path.includes('/assets')) {
      const clientId = new URL(path, 'http://demo.local').searchParams.get('client_id')
      const list = systems.filter((system) => !clientId || system.tenant_id === clientId)
      return json(page(list.map((system) => ({ ...system, status: 'ONLINE', health_score: system.score, system_type: 'AIX', system_group_id: groupIdFor(system.id, system.tenant_id), created_at: ago(20) }))))
    }
    if (path.includes('/alerts/policies')) return json({ items: [{ id: 'pol-1', name: 'Page on critical', severity_filter: 'critical', is_active: true, escalation_delay_minutes: 15, notify_channels: ['email'], client_id: 'harbour' }] })
    if (path.includes('/maintenance-windows')) return json([{ id: 'mw-1', name: 'Quarterly firmware', asset_id: 'aix-lab-01', starts_at: new Date(Date.now() + DAY).toISOString(), ends_at: new Date(Date.now() + DAY + 4 * 3600000).toISOString(), client_id: 'harbour' }])
    if (path.includes('/oncall')) return json([{ id: 'oc-1', user_name: 'Ada Mensah', name: 'Primary', paused: false, members: [], client_id: 'harbour', rotation_hours: 168, is_active: true }])
    if (path.includes('/alerts/groups')) return json([{ id: 'g-1', category: 'paging', severity: 'critical', asset_id: 'aix-lab-01', count: 2 }])
    if (path.includes('/alerts')) return json(page(alerts))
    if (path.includes('/upload')) {
      const captures = [
        { id: 'aix-lab-01', name: 'aix-lab-01.txt', size: 186432, hours: 2, upload_id: 'up-aix-lab-01' },
        { id: 'aix-lab-01', name: 'aix-lab-01-27nov.txt', size: 241120, hours: 24 * 7, upload_id: 'up-aix-lab-01~d7' },
        { id: 'p730-app-02', name: 'p730-app-02.nmon', size: 89412, hours: 26, upload_id: 'up-p730-app-02' },
        { id: 'vios-01', name: 'vios-01.out', size: 51204, hours: 24 * 3, upload_id: 'up-vios-01' },
        { id: 'p740-db-01', name: 'p740-db-01.tar.gz', size: 734003, hours: 24 * 2 + 5, upload_id: 'up-p740-db-01' },
        { id: 'p740-mq-01', name: 'p740-mq-01.txt', size: 128844, hours: 24 * 9, upload_id: 'up-p740-mq-01' },
        { id: 'e870-batch-01', name: 'e870-batch-01.snap', size: 64012, hours: 24 * 4 + 8, upload_id: 'up-e870-batch-01' },
      ]
      const wanted = new URL(path, 'http://demo.local').searchParams.get('asset_id')
      const rows = captures.filter((row) => !wanted || row.id === wanted).map((row) => ({
        upload_id: row.upload_id,
        original_name: row.name,
        file_size: row.size,
        status: 'completed',
        created_at: new Date(Date.now() - row.hours * 3600000).toISOString(),
        asset_id: row.id,
      }))
      return json(page(rows))
    }
    if (path.includes('/reports/builder/catalog')) return json({ types: ['kpi', 'table', 'chart', 'text', 'findings', 'recommendations'], kpis: [{ key: 'worst_score', label: 'Worst score' }], datasets: [{ key: 'assets', label: 'Systems', columns: [{ key: 'hostname', label: 'System' }] }], series: [{ key: 'scores', label: 'Scores' }], max_blocks: 40 })
    if (path.includes('/reports/builder')) return json({ items: [] })
    if (path.includes('/reports/templates')) return json([
      { id: 'tpl-exec', name: 'executive', description: 'High-level health overview with key metrics and trends for leadership' },
      { id: 'tpl-comp', name: 'compliance', description: 'Detailed compliance status with control checks and audit findings' },
      { id: 'tpl-cap', name: 'capacity', description: 'Resource utilisation with growth projections and exhaustion forecasts' },
      { id: 'tpl-inc', name: 'incident', description: 'Incident timeline, severity breakdown, and mean time to resolution' },
      { id: 'tpl-custom', name: 'custom', description: 'Ad-hoc report built from arbitrary parameters' },
    ])
    if (path.includes('/reports/schedules')) return json([])
    if (path.includes('/reports')) return json(page([{ id: 'rep-1', template_name: 'executive', client_id: 'harbour', status: 'completed', created_at: new Date().toISOString(), completed_at: new Date().toISOString(), file_size: 240000 }]))
    if (path.includes('/users/custom-roles')) return json([])
    if (path.includes('/users')) return json(page([
      { id: 'u1', email: 'ada@harbour.example', full_name: 'Ada Mensah', role: 'PLATFORM_ADMIN', mfa_enabled: true, is_active: true, last_login: new Date().toISOString() },
      { id: 'u2', email: 'leo@meridian.example', full_name: 'Leo Okonkwo', role: 'CLIENT_ADMIN', client_id: 'meridian', mfa_enabled: true, is_active: true, last_login: new Date(Date.now() - DAY).toISOString() },
      { id: 'u3', email: 'nia@northwind.example', full_name: 'Nia Berg', role: 'OPERATOR', client_id: 'northwind', mfa_enabled: false, is_active: true, last_login: new Date(Date.now() - 4 * DAY).toISOString() },
      { id: 'u4', email: 'sam@harbour.example', full_name: 'Sam Iqbal', role: 'READ_ONLY', client_id: 'harbour', mfa_enabled: true, is_active: true, last_login: new Date(Date.now() - 2 * DAY).toISOString() },
    ]))
    if (path.includes('/audit/summary')) return json({ events_today: 4, active_users_today: 2, destructive_actions: 0, failed_logins: 0 })
    if (path.includes('/audit')) {
      const query = new URL(path, 'http://demo.local').searchParams
      let rows = [
        { id: 1, action: 'login', resource_type: 'session', user_email: 'ada@harbour.example', created_at: ago(1), ip_address: '10.2.0.14' },
        { id: 2, action: 'mfa_verify', resource_type: 'session', user_email: 'ada@harbour.example', created_at: ago(1), ip_address: '10.2.0.14' },
        { id: 3, action: 'create', resource_type: 'asset', resource_id: 'aix-lab-01', tenant_id: 'harbour', user_email: 'ada@harbour.example', created_at: ago(3), ip_address: '10.2.0.14', details: { client_id: 'harbour', hostname: 'aix-lab-01' } },
        { id: 4, action: 'logout', resource_type: 'session', user_email: 'leo@meridian.example', created_at: ago(26), ip_address: '10.8.1.4' },
        { id: 5, action: 'create', resource_type: 'business_unit', resource_id: 'bu-harbour-ops', tenant_id: 'harbour', user_email: 'ada@harbour.example', created_at: ago(30), ip_address: '10.2.0.14', details: { client_id: 'harbour', name: 'Operations' } },
        { id: 6, action: 'create', resource_type: 'client', resource_id: 'harbour', tenant_id: 'harbour', user_email: 'ada@harbour.example', created_at: '2026-03-12T09:14:00Z', ip_address: '10.2.0.14', details: { client_id: 'harbour', client_name: 'Harbour Trust' } },
      ]
      const action = query.get('action')
      const resource = query.get('resource_type')
      const user = query.get('user_email')
      const search = (query.get('search') || '').toLowerCase()
      if (action) rows = rows.filter((row) => row.action === action)
      if (resource) rows = rows.filter((row) => row.resource_type === resource)
      if (user) rows = rows.filter((row) => (row.user_email || '').includes(user))
      if (search) rows = rows.filter((row) => [row.user_email, row.resource_type, row.resource_id, row.ip_address].some((value) => String(value || '').toLowerCase().includes(search)))
      return json(page(rows))
    }
    if (path.includes('/scripts')) return json(page([{ id: 'sc-1', name: 'aix-snap', current: { version: '1.4.2' }, updated_at: new Date().toISOString() }]))
    if (path.includes('/system-types')) return json({ items: [{ id: 'aix', code: 'AIX', name: 'AIX', label: 'AIX', is_active: true, versions: [{ id: 'aix72', label: '7.2' }, { id: 'aix73', label: '7.3' }] }, { id: 'vios', code: 'VIOS', name: 'VIOS', label: 'VIOS', is_active: true, versions: [{ id: 'v31', label: '3.1' }] }] })
    if (path.includes('/auth/security-policy')) return json({
      password: { min_length: 12, require_upper: true, require_lower: true, require_digit: true, require_symbol: true, expiry_days: 0 },
      session: { timeout_minutes: 30 },
      api_keys: { enabled: true, max_per_user: 5, max_lifetime_days: 90 },
    })
    if (path.includes('/auth/retention-policy')) return json({ audit_days: 365, erase_deactivated_after_days: 0, health_days: 395, reports_days: 730, uploads_days: 395 })
    if (path.includes('/auth/api-keys')) return json([])
    if (path.includes('/auth/login-history')) return json({ items: [] })
    if (path.includes('/settings/notifications')) return json({ email_enabled: true })
    if (path.includes('/settings/assessment')) return json({
      fail_grades: ['Critical', 'Moderate'],
      alert_grades: ['Critical', 'Moderate'],
      site: { security_profile: 'IBM', network_profile: 'LAN', regulated_system: true, host_is_router: false, udp_heavy: false, large_page_application: false },
      site_defaults: {},
      checks: [],
      vios_support: [{ stream: '3.1', end_of_fix_support: '2027-04-30', estimated: false }],
      scoring: { summary: 'Grades decide which results count as a failure and which open an alert.' },
    })
    if (path.includes('/settings/grades')) return json({ items: [] })
    if (path.includes('/settings/rulebooks')) return json({ items: [] })
    if (path.includes('/operations') || path.includes('/maintenance') || path.includes('/oncall')) return json(page([]))
    return json(page([]))
  }
}
