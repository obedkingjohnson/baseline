import { useCallback, useEffect, useState } from 'react'
import type { FC } from 'react'
import { apiFetch } from '@/utils/api'
import AppSelect from '@/components/AppSelect'
import EmptyState from '@/components/EmptyState'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/button'

const CLIENT_MODES = [
  { value: 'off', label: 'Off' },
  { value: 'scheduled', label: 'Scheduled collector' },
  { value: 'always_on', label: 'Always-on agent' },
]
const ASSET_MODES = [
  { value: 'inherit', label: 'Inherit from client' },
  { value: 'off', label: 'Off' },
  { value: 'scheduled', label: 'Scheduled collector' },
  { value: 'always_on', label: 'Always-on agent' },
]
const SCHEDULES = [
  { value: '3600', label: 'Every hour' },
  { value: '21600', label: 'Every 6 hours' },
  { value: '86400', label: 'Daily' },
]
const AGENT_INTERVALS = [
  { value: '30', label: '30 seconds' },
  { value: '60', label: '60 seconds' },
  { value: '300', label: '5 minutes' },
]
const STALE = [
  { value: '900', label: '15 minutes' },
  { value: '3600', label: '1 hour' },
  { value: '7200', label: '2 hours' },
  { value: '21600', label: '6 hours' },
  { value: '86400', label: '1 day' },
  { value: '259200', label: '3 days' },
]
const REFRESH = [
  { value: 'off', label: 'Off' },
  { value: '30', label: '30 seconds' },
  { value: '60', label: '1 minute' },
  { value: '300', label: '5 minutes' },
]

interface AssetRow {
  id: string
  hostname: string
  mode: string
  effective_mode: string
  effective_label: string
  last_check_in?: string | null
  version?: string | null
  status?: string | null
}

interface Commands {
  install?: { linux: string; windows: string } | null
  uninstall: { linux: string; windows: string }
  label: string
}

interface ClientRow {
  id: string
  name: string
  mode: string
  schedule_seconds: number
  agent_seconds: number
  stale_after_seconds: number
  live_enabled?: boolean
  live_interval_seconds?: number
  token?: { prefix: string } | null
  commands: Record<string, Commands>
  assets: AssetRow[]
}

interface View {
  clients: ClientRow[]
  automation_enabled: boolean
  refresh: { value: string; available: boolean }
}

function when(value?: string | null) {
  if (!value) return 'No check-in'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return 'No check-in'
  return date.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

const STATUS_PILL: Record<string, { label: string; className: string }> = {
  online: { label: 'Online', className: 'bg-[#E3F0E6] text-[#1F6B45]' },
  stale: { label: 'Stale', className: 'bg-[#F4EBD7] text-[#7A6848]' },
  offline: { label: 'Offline', className: 'bg-[#EFEBE4] text-[#57534E]' },
  enrolled: { label: 'Enrolled', className: 'bg-[#E4EAF1] text-[#3D5278]' },
  paused: { label: 'Paused', className: 'bg-[#EFEBE4] text-[#57534E]' },
}

const StatusPill: FC<{ status?: string | null }> = ({ status }) => {
  if (!status) return null
  const known = STATUS_PILL[status.toLowerCase()]
  const label = known?.label || status.charAt(0).toUpperCase() + status.slice(1)
  const className = known?.className || STATUS_PILL.offline.className
  return <Badge variant="outline" className={`px-2 py-0.5 text-xs font-medium ${className}`}>{label}</Badge>
}

const CommandBlock: FC<{ label: string; text: string }> = ({ label, text }) => {
  const [copied, setCopied] = useState(false)
  return (
    <div>
      <label className="sh-label">{label}</label>
      <div className="flex items-center gap-2">
        <input readOnly value={text} title={text} data-testid={`command-${label}`} className="sh-input min-w-0 flex-1 truncate bg-white text-[#1C1917]" />
        <Button type="button" variant="outline" className="h-8 shrink-0 rounded-lg bg-white text-[#1C1917]" onClick={() => {
          void navigator.clipboard?.writeText(text).then(() => { setCopied(true); window.setTimeout(() => setCopied(false), 1500) })
        }}>{copied ? 'Copied' : 'Copy'}</Button>
      </div>
    </div>
  )
}

const primaryButton = 'h-8 rounded-lg bg-[#171717] text-white hover:bg-[#292524]'

const CollectionTab: FC<{ onSave: (message: string) => void; onError: (message: string) => void }> = ({ onSave, onError }) => {
  const [view, setView] = useState<View | null>(null)
  const [clientId, setClientId] = useState('')
  const [mode, setMode] = useState('off')
  const [schedule, setSchedule] = useState('3600')
  const [agentInterval, setAgentInterval] = useState('60')
  const [stale, setStale] = useState('7200')
  const [liveEnabled, setLiveEnabled] = useState(false)
  const [liveInterval, setLiveInterval] = useState('15')
  const [refresh, setRefresh] = useState('off')
  const [revealed, setRevealed] = useState('')
  const [saving, setSaving] = useState(false)

  const apply = useCallback((data: View, prefer?: string) => {
    setView(data)
    const rows = data.clients || []
    const nextId = prefer && rows.some((row) => row.id === prefer) ? prefer : (rows[0]?.id || '')
    setClientId(nextId)
    const row = rows.find((item) => item.id === nextId)
    if (row) {
      setMode(row.mode || 'off')
      setSchedule(String(row.schedule_seconds || 3600))
      setAgentInterval(String(row.agent_seconds || 60))
      setStale(String(row.stale_after_seconds || 7200))
      setLiveEnabled(Boolean(row.live_enabled))
      setLiveInterval(String(row.live_interval_seconds || 15))
    }
    setRefresh(data.refresh?.value || 'off')
  }, [])

  useEffect(() => {
    apiFetch('/api/v1/settings/collection').then((data) => apply(data)).catch((error) => onError(error.message || 'Could not load automatic collection'))
  }, [apply, onError])

  const current = view?.clients?.find((row) => row.id === clientId)

  const save = async () => {
    if (!current) return
    setSaving(true)
    try {
      const data = await apiFetch(`/api/v1/settings/collection/clients/${current.id}`, {
        method: 'PUT',
        body: JSON.stringify({
          mode,
          schedule_seconds: Number(schedule),
          agent_seconds: Number(agentInterval),
          stale_after_seconds: Number(stale),
          live_enabled: liveEnabled,
          live_interval_seconds: Math.max(5, Number(liveInterval) || 15),
        }),
      })
      apply(data, current.id)
      onSave('Automatic collection saved')
    } catch (error) {
      onError(error instanceof Error ? error.message : 'Could not save automatic collection')
    } finally {
      setSaving(false)
    }
  }

  const generate = async () => {
    if (!current) return
    try {
      const data = await apiFetch(`/api/v1/settings/collection/clients/${current.id}/token`, { method: 'POST' })
      setRevealed(data.token || '')
      apply(data, current.id)
      onSave('Enrolment token created. Copy it now. It will not be shown again.')
    } catch (error) {
      onError(error instanceof Error ? error.message : 'Could not create a token')
    }
  }

  const revoke = async () => {
    if (!current) return
    try {
      await apiFetch(`/api/v1/settings/collection/clients/${current.id}/token`, { method: 'DELETE' })
      setRevealed('')
      const data = await apiFetch('/api/v1/settings/collection')
      apply(data, current.id)
      onSave('Enrolment token revoked')
    } catch (error) {
      onError(error instanceof Error ? error.message : 'Could not revoke the token')
    }
  }

  const setAssetMode = async (assetId: string, next: string) => {
    try {
      await apiFetch(`/api/v1/settings/collection/assets/${assetId}`, { method: 'PUT', body: JSON.stringify({ mode: next }) })
      const data = await apiFetch('/api/v1/settings/collection')
      apply(data, clientId)
    } catch (error) {
      onError(error instanceof Error ? error.message : 'Could not update the asset')
    }
  }

  const saveRefresh = async (value: string) => {
    setRefresh(value)
    if (!view?.automation_enabled) return
    try {
      const data = await apiFetch('/api/v1/settings/collection/refresh', { method: 'PUT', body: JSON.stringify({ value }) })
      setView((prev) => prev ? { ...prev, refresh: data } : prev)
    } catch (error) {
      onError(error instanceof Error ? error.message : 'Could not save auto refresh')
    }
  }

  if (!view) return <p className="text-sm text-[#57534E]">Loading automatic collection.</p>
  if (!current) return <p className="text-sm text-[#57534E]">Add a client before turning automatic collection on.</p>

  const enabled = Object.entries(current.commands || {})
  const staleChoices = STALE.some((item) => item.value === stale) ? STALE : [{ value: stale, label: stale }, ...STALE]

  return (
    <div className="space-y-6" data-testid="collection-settings">
      <div>
        <h3 className="text-sm font-semibold text-[#1C1917]">Automatic collection</h3>
        <p className="mt-1 text-xs text-[#57534E]">Uploads from the Upload page stay available either way.</p>
      </div>
      <div>
        <label className="sh-label">Client</label>
        <AppSelect aria-label="Client" value={clientId} onValueChange={(value) => apply(view, value)} options={view.clients.map((row) => ({ value: row.id, label: row.name }))} />
        <p className="mt-1 text-xs text-[#57534E]">Default, token and assets below are for this client.</p>
      </div>
      <div>
        <label className="sh-label">Client default</label>
        <AppSelect className="w-full" aria-label="Client default" value={mode} onValueChange={setMode} options={CLIENT_MODES} />
        <p className="mt-1 text-xs text-[#57534E]" data-testid="collection-mode-value">Assets that inherit use this. Uploads stay available.</p>
      </div>
      {mode === 'scheduled' && (
        <div>
          <label className="sh-label">Schedule</label>
          <AppSelect className="w-full" aria-label="Schedule" value={schedule} onValueChange={setSchedule} options={SCHEDULES} />
          <p className="mt-1 text-xs text-[#57534E]">How often the installed script runs and sends a report.</p>
        </div>
      )}
      {mode === 'always_on' && (
        <div>
          <label className="sh-label">Sample interval</label>
          <AppSelect className="w-full" aria-label="Sample interval" value={agentInterval} onValueChange={setAgentInterval} options={AGENT_INTERVALS} />
          <p className="mt-1 text-xs text-[#57534E]">How often the agent sends a sample. The default is 60 seconds.</p>
        </div>
      )}
      <div>
        <label className="sh-label">Live monitoring</label>
        <AppSelect className="w-full" aria-label="Live monitoring" value={liveEnabled ? 'on' : 'off'} onValueChange={(value) => setLiveEnabled(value === 'on')} options={[{ value: 'off', label: 'Off' }, { value: 'on', label: 'On' }]} />
        <p className="mt-1 text-xs text-[#57534E]">Streams CPU, memory, disk, network and process samples from the always-on agent. Off until you turn it on.</p>
      </div>
      {liveEnabled && (
        <div>
          <label className="sh-label" htmlFor="live-interval">Live interval (seconds)</label>
          <input id="live-interval" className="sh-input bg-white" type="number" min={5} value={liveInterval} onChange={(event) => setLiveInterval(event.target.value)} />
          <p className="mt-1 text-xs text-[#57534E]">Minimum 5 seconds. The default is 15.</p>
        </div>
      )}
      {mode !== 'off' && (
        <div>
          <label className="sh-label">Stale after</label>
          <AppSelect className="w-full" aria-label="Stale after" value={stale} onValueChange={setStale} options={staleChoices} />
          <p className="mt-1 text-xs text-[#57534E]">Raise an alert when a check-in is later than this.</p>
        </div>
      )}
      <Button type="button" className={primaryButton} onClick={() => { void save() }} disabled={saving}>{saving ? 'Saving' : 'Save'}</Button>
      <div>
        <label className="sh-label">Enrolment token</label>
        <div className="flex items-center gap-2">
          <input className="sh-input min-w-0 flex-1 bg-white text-[#1C1917]" readOnly value={revealed || current.token?.prefix || 'No token'} data-testid="enrolment-token" />
          <Button type="button" className={primaryButton} onClick={() => { void generate() }}>Generate</Button>
          <Button type="button" variant="outline" className="h-8 rounded-lg bg-white text-[#1C1917]" onClick={() => { void revoke() }} disabled={!current.token && !revealed}>Revoke</Button>
        </div>
        <p className="mt-1 text-xs text-[#57534E]">Shown once. Generating a new token revokes the previous one.</p>
      </div>
      {enabled.length === 0 && <p className="text-xs text-[#57534E]">Install commands appear when Scheduled collector or Always-on agent is enabled.</p>}
      {enabled.map(([name, block]) => (
        <div key={name} className="space-y-3" data-testid={`commands-${name}`}>
          <p className="text-sm font-medium text-[#1C1917]">{block.label}</p>
          {block.install ? (
            <>
              <CommandBlock label="Linux install" text={block.install.linux} />
              <CommandBlock label="Linux uninstall" text={block.uninstall.linux} />
              <CommandBlock label="Windows install" text={block.install.windows} />
              <CommandBlock label="Windows uninstall" text={block.uninstall.windows} />
            </>
          ) : (
            <>
              <p className="text-xs text-[#57534E]">Generate a token to build the install command. The current token cannot be shown again.</p>
              <CommandBlock label="Linux uninstall" text={block.uninstall.linux} />
              <CommandBlock label="Windows uninstall" text={block.uninstall.windows} />
            </>
          )}
        </div>
      ))}
      <div>
        <h3 className="text-sm font-semibold text-[#1C1917] mb-3">Assets</h3>
        {current.assets.length === 0 ? <EmptyState title="No assets yet." /> : (
        <table className="sh-table" data-testid="collection-assets">
          <thead>
            <tr>
              <th>Hostname</th>
              <th>Mode</th>
              <th>Effective</th>
              <th>Last check-in</th>
              <th>Version</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {current.assets.map((asset) => (
              <tr key={asset.id}>
                <td className="whitespace-nowrap">{asset.hostname}</td>
                <td>
                  <AppSelect size="sm" aria-label={`Mode for ${asset.hostname}`} value={asset.mode} onValueChange={(value) => { void setAssetMode(asset.id, value) }} options={ASSET_MODES} />
                </td>
                <td className="whitespace-nowrap">{asset.effective_label}</td>
                <td className="whitespace-nowrap">{when(asset.last_check_in)}</td>
                <td className="whitespace-nowrap">{asset.version || ''}</td>
                <td><StatusPill status={asset.status} /></td>
              </tr>
            ))}
          </tbody>
        </table>
        )}
      </div>
      <div data-testid="auto-refresh">
        <label className="sh-label">Auto refresh</label>
        <AppSelect className="w-full" aria-label="Auto refresh" value={view.automation_enabled ? refresh : 'off'} onValueChange={(value) => { void saveRefresh(value) }} options={REFRESH} disabled={!view.automation_enabled} />
        <p className="mt-1 text-xs text-[#57534E]" data-testid="auto-refresh-note">
          {view.automation_enabled ? 'Refreshes Overview, Assets, Alerts and the asset page.' : 'Available once an asset uses Scheduled collector or Always-on agent.'}
        </p>
      </div>
    </div>
  )
}

export default CollectionTab
