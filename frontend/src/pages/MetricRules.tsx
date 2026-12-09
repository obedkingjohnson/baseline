import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { apiFetch } from '@/utils/api'
import PageHeader from '@/components/PageHeader'
import DataTable, { type Column } from '@/components/DataTable'
import AppSelect from '@/components/AppSelect'
import ClearFiltersLink from '@/components/ClearFiltersLink'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Badge } from '@/components/ui/Badge'

interface Rule {
  id: string
  name: string
  enabled: boolean
  scope: string
  kind: string
  metric: string
  operator: string
  threshold?: number | null
  duration_seconds: number
  severity: string
  channels: string[]
}

const EMPTY = {
  name: '', scope: 'client', kind: 'threshold', metric: 'cpu.used_pct', operator: 'gt',
  threshold: '90', duration_seconds: '300', severity: 'warning', channels: 'email',
  client_id: '', asset_id: '', webhook_url: '', teams_webhook_url: '', slack_webhook_url: '',
}

export default function MetricRules() {
  const navigate = useNavigate()
  const [rules, setRules] = useState<Rule[]>([])
  const [clients, setClients] = useState<{ id: string; name: string }[]>([])
  const [assets, setAssets] = useState<{ id: string; hostname: string; tenant_id?: string }[]>([])
  const [form, setForm] = useState(EMPTY)
  const [search, setSearch] = useState('')
  const [severity, setSeverity] = useState('all')
  const [message, setMessage] = useState('')
  const [loading, setLoading] = useState(true)

  const load = () => {
    setLoading(true)
    apiFetch('/api/v1/alerts/metric-rules')
      .then((data) => setRules(data.rules || []))
      .catch(() => setRules([]))
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    load()
    apiFetch('/api/v1/clients/').then((data) => setClients(data.items || data || [])).catch(() => {})
    apiFetch('/api/v1/assets/').then((data) => setAssets(data.items || data || [])).catch(() => {})
  }, [])

  const filtered = rules.filter((rule) => {
    if (search && !`${rule.name} ${rule.metric}`.toLowerCase().includes(search.toLowerCase())) return false
    if (severity !== 'all' && rule.severity !== severity) return false
    return true
  })
  const filtersActive = Boolean(search || severity !== 'all')
  const set = (key: string, value: string) => setForm((prev) => ({ ...prev, [key]: value }))

  const save = async () => {
    setMessage('')
    try {
      await apiFetch('/api/v1/alerts/metric-rules', {
        method: 'POST',
        body: JSON.stringify({
          ...form,
          threshold: form.kind === 'offline' ? null : Number(form.threshold),
          duration_seconds: Number(form.duration_seconds),
          channels: form.channels.split(',').map((item) => item.trim()).filter(Boolean),
          client_id: form.client_id || null,
          asset_id: form.asset_id || null,
          webhook_url: form.webhook_url || null,
          teams_webhook_url: form.teams_webhook_url || null,
          slack_webhook_url: form.slack_webhook_url || null,
        }),
      })
      setForm(EMPTY)
      setMessage('Rule saved.')
      load()
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Could not save the rule')
    }
  }

  const remove = async (id: string) => {
    await apiFetch(`/api/v1/alerts/metric-rules/${id}`, { method: 'DELETE' }).catch(() => {})
    load()
  }

  const columns: Column<Rule>[] = [
    { key: 'name', header: 'Name', render: (row) => row.name },
    { key: 'kind', header: 'Kind', render: (row) => row.kind },
    { key: 'condition', header: 'Condition', render: (row) => row.kind === 'offline' ? `no data for ${row.duration_seconds}s` : `${row.metric} ${row.operator} ${row.threshold} for ${row.duration_seconds}s` },
    { key: 'severity', header: 'Severity', render: (row) => <Badge variant="outline" className="border-0 bg-[#F6F4EF] px-2 py-0.5 text-xs font-medium text-[#44403C]">{row.severity}</Badge> },
    { key: 'scope', header: 'Scope', render: (row) => row.scope },
    { key: 'actions', header: '', render: (row) => <button type="button" className="border-0 bg-transparent p-0 text-[13px] text-[#57534E]" onClick={(event) => { event.stopPropagation(); void remove(row.id) }}>Delete</button> },
  ]

  return (
    <div className="space-y-8">
      <p className="text-[13px] text-[#57534E]">
        <button type="button" className="border-0 bg-transparent p-0 text-[#57534E]" onClick={() => navigate('/alerts')}>Alerts</button>
        <span> / Metric rules</span>
      </p>
      <PageHeader title="Metric rules" subtitle="Fire when a live metric stays past a threshold, changes too fast, or the agent stops reporting." />
      <div className="grid gap-4 md:grid-cols-2">
        <label className="block text-[13px] text-[#44403C]">Name
          <Input aria-label="Rule name" value={form.name} onChange={(event) => set('name', event.target.value)} className="mt-1 h-10 rounded-lg" />
        </label>
        <label className="block text-[13px] text-[#44403C]">Kind
          <AppSelect aria-label="Rule kind" className="mt-1 w-full" value={form.kind} onValueChange={(value) => set('kind', value)} options={[
            { value: 'threshold', label: 'Threshold' }, { value: 'rate', label: 'Rate of change' }, { value: 'offline', label: 'Agent offline' },
          ]} />
        </label>
        <label className="block text-[13px] text-[#44403C]">Metric
          <Input aria-label="Metric" value={form.metric} onChange={(event) => set('metric', event.target.value)} className="mt-1 h-10 rounded-lg" />
        </label>
        <label className="block text-[13px] text-[#44403C]">Operator
          <AppSelect aria-label="Operator" className="mt-1 w-full" value={form.operator} onValueChange={(value) => set('operator', value)} options={['gt', 'gte', 'lt', 'lte', 'eq'].map((value) => ({ value, label: value }))} />
        </label>
        <label className="block text-[13px] text-[#44403C]">Threshold
          <Input aria-label="Threshold" value={form.threshold} onChange={(event) => set('threshold', event.target.value)} className="mt-1 h-10 rounded-lg" />
        </label>
        <label className="block text-[13px] text-[#44403C]">Duration (seconds)
          <Input aria-label="Duration" value={form.duration_seconds} onChange={(event) => set('duration_seconds', event.target.value)} className="mt-1 h-10 rounded-lg" />
        </label>
        <label className="block text-[13px] text-[#44403C]">Severity
          <AppSelect aria-label="Severity" className="mt-1 w-full" value={form.severity} onValueChange={(value) => set('severity', value)} options={[
            { value: 'critical', label: 'Critical' }, { value: 'warning', label: 'Warning' }, { value: 'informational', label: 'Informational' },
          ]} />
        </label>
        <label className="block text-[13px] text-[#44403C]">Scope
          <AppSelect aria-label="Scope" className="mt-1 w-full" value={form.scope} onValueChange={(value) => set('scope', value)} options={[
            { value: 'all', label: 'All assets' }, { value: 'client', label: 'One client' }, { value: 'asset', label: 'One asset' },
          ]} />
        </label>
        <label className="block text-[13px] text-[#44403C]">Client
          <AppSelect aria-label="Rule client" className="mt-1 w-full" value={form.client_id || 'none'} onValueChange={(value) => set('client_id', value === 'none' ? '' : value)} options={[{ value: 'none', label: 'None' }, ...clients.map((row) => ({ value: row.id, label: row.name }))]} />
        </label>
        <label className="block text-[13px] text-[#44403C]">Asset
          <AppSelect aria-label="Rule asset" className="mt-1 w-full" value={form.asset_id || 'none'} onValueChange={(value) => set('asset_id', value === 'none' ? '' : value)} options={[{ value: 'none', label: 'None' }, ...assets.map((row) => ({ value: row.id, label: row.hostname }))]} />
        </label>
        <label className="block text-[13px] text-[#44403C]">Channels
          <Input aria-label="Channels" value={form.channels} onChange={(event) => set('channels', event.target.value)} className="mt-1 h-10 rounded-lg" />
          <span className="mt-1 block text-[12px] text-[#57534E]">Comma separated: email, teams, slack, webhook, sms. SMS uses the Twilio settings already on the server.</span>
        </label>
        <label className="block text-[13px] text-[#44403C]">Teams webhook
          <Input aria-label="Teams webhook" value={form.teams_webhook_url} onChange={(event) => set('teams_webhook_url', event.target.value)} className="mt-1 h-10 rounded-lg" />
        </label>
        <label className="block text-[13px] text-[#44403C]">Slack webhook
          <Input aria-label="Slack webhook" value={form.slack_webhook_url} onChange={(event) => set('slack_webhook_url', event.target.value)} className="mt-1 h-10 rounded-lg" />
        </label>
        <label className="block text-[13px] text-[#44403C]">Generic webhook
          <Input aria-label="Generic webhook" value={form.webhook_url} onChange={(event) => set('webhook_url', event.target.value)} className="mt-1 h-10 rounded-lg" />
        </label>
      </div>
      <Button type="button" onClick={() => { void save() }}>Save rule</Button>
      {message && <p className="text-sm text-[#44403C]">{message}</p>}
      <DataTable
        columns={columns}
        data={filtered}
        keyExtractor={(row) => row.id}
        isLoading={loading}
        fit
        emptyTitle="No metric rules"
        emptyMessage="Add a rule to watch a live metric or an agent that stops checking in."
        toolbar={(
          <div className="flex min-w-0 w-full flex-wrap items-center gap-2">
            <Input aria-label="Search rules" placeholder="Search" value={search} onChange={(event) => setSearch(event.target.value)} className="h-8 w-[12rem] rounded-lg text-[13px]" />
            <div className="w-[9rem]">
              <AppSelect size="sm" aria-label="Filter by severity" value={severity} onValueChange={setSeverity} options={[
                { value: 'all', label: 'All severities' }, { value: 'critical', label: 'Critical' }, { value: 'warning', label: 'Warning' }, { value: 'informational', label: 'Informational' },
              ]} />
            </div>
            {filtersActive && <ClearFiltersLink onClick={() => { setSearch(''); setSeverity('all') }} />}
          </div>
        )}
      />
    </div>
  )
}
