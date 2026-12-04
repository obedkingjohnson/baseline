import { apiFetch } from '@/utils/api'
import { useEffect, useState } from 'react'
import type { FC } from 'react'
import { Loader2, Save } from 'lucide-react'
import AppSelect from '@/components/AppSelect'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'



type Site = Record<string, unknown>

const BOOLS: { key: string; label: string }[] = [
  { key: 'regulated_system', label: 'Regulated / production system' },
  { key: 'host_is_router', label: 'Host is a router' },
  { key: 'udp_heavy', label: 'UDP-heavy workload' },
  { key: 'large_page_application', label: 'Large-page application' },
  { key: 'dedicated_keep_idle', label: 'Dedicated LPAR keeps idle cycles' },
]

const NUMBERS: { key: string; label: string }[] = [
  { key: 'maxuproc_minimum', label: 'maxuproc minimum' },
  { key: 'paging_min_gb', label: 'Paging minimum (GB)' },
  { key: 'min_ntp_servers', label: 'Minimum NTP servers' },
  { key: 'min_nameservers', label: 'Minimum nameservers' },
  { key: 'counter_low_max', label: 'Counter stays Low through' },
  { key: 'counter_moderate_max', label: 'Counter stays Moderate through' },
]

function asList(value: unknown): string {
  return Array.isArray(value) ? value.join(', ') : ''
}

const SiteInputsCard: FC<{ assetId: string; inputs: Site | null; onSaved: () => void }> = ({ assetId, inputs, onSaved }) => {
  const [globalSite, setGlobalSite] = useState<Site>({})
  const [draft, setDraft] = useState<Site>(inputs || {})
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  useEffect(() => { setDraft(inputs || {}) }, [assetId, inputs])
  useEffect(() => {
    apiFetch('/api/v1/settings/assessment')
      .then((data) => setGlobalSite(data.site || {}))
      .catch(() => setGlobalSite({}))
  }, [])

  const shown = (key: string) => (key in draft ? draft[key] : globalSite[key])
  const setKey = (key: string, value: unknown) => setDraft((prev) => ({ ...prev, [key]: value }))
  const clearKey = (key: string) => setDraft((prev) => {
    const next = { ...prev }
    delete next[key]
    return next
  })

  const save = async () => {
    setSaving(true)
    setError('')
    setMessage('')
    const overrides: Site = {}
    for (const [key, value] of Object.entries(draft)) {
      if (JSON.stringify(value) !== JSON.stringify(globalSite[key])) overrides[key] = value
    }
    try {
      const result = await apiFetch(`/api/v1/assets/${assetId}`, {
        method: 'PUT',
        body: JSON.stringify({ assessment_inputs: overrides }),
      })
      setDraft(result.assessment_inputs || overrides)
      setMessage('Site inputs saved. The stored raw capture was rescored.')
      onSaved()
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : 'Could not save site inputs')
    } finally { setSaving(false) }
  }

  const os = (shown('recommended_os') as Site) || {}
  const setOs = (release: string, value: string) => {
    const next = { ...(typeof draft.recommended_os === 'object' && draft.recommended_os ? draft.recommended_os as Site : os) }
    if (value.trim()) next[release] = value.trim()
    else delete next[release]
    setKey('recommended_os', next)
  }

  return (
    <section className="sh-card p-6">
      <h3 className="text-h3 text-[#1E293B] mb-1">Site inputs</h3>
      <p className="text-sm text-[#64748B] mb-4">Values here override the global Assessment settings for this asset. A blank number keeps the global value. Saving rescores this asset's stored raw capture.</p>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {BOOLS.map((field) => (
          <div key={field.key} className="flex items-center justify-between gap-3 h-10 px-3 rounded-input border border-[#E2E8F0] text-sm text-[#334155] min-w-0">
            <span className="truncate">{field.label}</span>
            <button type="button" onClick={() => setKey(field.key, !shown(field.key))} className={`relative w-11 h-6 rounded-full flex-shrink-0 ${shown(field.key) ? 'bg-accent' : 'bg-[#CBD5E1]'}`} aria-label={field.label}>
              <span className={`absolute top-[2px] w-5 h-5 rounded-full bg-white transition-all ${shown(field.key) ? 'left-[22px]' : 'left-[2px]'}`} />
            </button>
          </div>
        ))}
      </div>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mt-4">
        <label className="text-sm text-[#334155] min-w-0">Security profile
          <AppSelect className="mt-1 w-full" triggerClassName="!w-full" align="start" aria-label="Security profile" value={String(shown('security_profile') || 'IBM')} onValueChange={(v) => setKey('security_profile', v)} options={[{ value: 'IBM', label: 'IBM' }, { value: 'PCI', label: 'PCI' }]} />
        </label>
        <label className="text-sm text-[#334155] min-w-0">Network profile
          <AppSelect className="mt-1 w-full" triggerClassName="!w-full" align="start" aria-label="Network profile" value={String(shown('network_profile') || 'LAN')} onValueChange={(v) => setKey('network_profile', v)} options={[{ value: 'LAN', label: 'LAN' }, { value: 'WAN', label: 'WAN' }]} />
        </label>
        {NUMBERS.map((field) => (
          <label key={field.key} className="text-sm text-[#334155] min-w-0">{field.label}
            <Input className="mt-1 w-full min-w-0" inputMode="decimal" aria-label={field.label} placeholder={globalSite[field.key] == null ? 'Global default' : String(globalSite[field.key])} value={field.key in draft && draft[field.key] != null ? String(draft[field.key]) : ''} onChange={(e) => e.target.value.trim() === '' ? clearKey(field.key) : setKey(field.key, Number(e.target.value))} />
          </label>
        ))}
        <label className="text-sm text-[#334155] min-w-0">Recommended 7200 level
          <Input className="mt-1 w-full min-w-0" aria-label="Recommended 7200 level" placeholder={String((globalSite.recommended_os as Site | undefined)?.['7200'] || '')} value={String((draft.recommended_os as Site | undefined)?.['7200'] || '')} onChange={(e) => setOs('7200', e.target.value)} />
        </label>
        <label className="text-sm text-[#334155] min-w-0">Recommended 7300 level
          <Input className="mt-1 w-full min-w-0" aria-label="Recommended 7300 level" placeholder={String((globalSite.recommended_os as Site | undefined)?.['7300'] || '')} value={String((draft.recommended_os as Site | undefined)?.['7300'] || '')} onChange={(e) => setOs('7300', e.target.value)} />
        </label>
        <label className="text-sm text-[#334155] min-w-0">Rootvg filesystems
          <Input className="mt-1 w-full min-w-0" aria-label="Rootvg filesystems" placeholder={asList(globalSite.rootvg_filesystems) || '/, /var, /tmp'} value={asList(draft.rootvg_filesystems)} onChange={(e) => e.target.value.trim() === '' ? clearKey('rootvg_filesystems') : setKey('rootvg_filesystems', e.target.value.split(',').map((part) => part.trim()).filter(Boolean))} />
        </label>
        <label className="text-sm text-[#334155] min-w-0">Shared disks
          <Input className="mt-1 w-full min-w-0" aria-label="Shared disks" placeholder={asList(globalSite.shared_disks) || 'none'} value={asList(draft.shared_disks)} onChange={(e) => e.target.value.trim() === '' ? clearKey('shared_disks') : setKey('shared_disks', e.target.value.split(',').map((part) => part.trim()).filter(Boolean))} />
        </label>
      </div>
      <div className="flex items-center justify-end gap-3 mt-4">
        {error && <span role="alert" className="text-xs text-[#B91C1C]">{error}</span>}
        {message && <span role="status" className="text-xs text-[#047857]">{message}</span>}
        <Button type="button" onClick={save} disabled={saving} className="flex items-center gap-2" variant="default">
          {saving ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />} Save site inputs
        </Button>
      </div>
    </section>
  )
}

export default SiteInputsCard
