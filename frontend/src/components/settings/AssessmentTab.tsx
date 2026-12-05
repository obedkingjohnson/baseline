import { apiFetch } from '@/utils/api'
import { useEffect, useMemo, useState } from 'react'
import type { FC } from 'react'
import { Loader2, RotateCcw, Save } from 'lucide-react'
import AppSelect from '@/components/AppSelect'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { DateTimePicker } from '@/components/DateTimePicker'



interface ThresholdRow {
  key: string
  label: string
  direction: string
  moderate: number | null
  critical: number | null
  moderate_default: number | null
  critical_default: number | null
}
interface CheckRow {
  id: string
  title: string
  category: string
  info_only: boolean
  enabled: boolean
  thresholds: ThresholdRow[]
}
interface SupportRow { stream: string; end_of_fix_support: string; estimated: boolean }
interface Payload {
  fail_grades: string[]
  alert_grades: string[]
  site: Record<string, unknown>
  site_defaults: Record<string, unknown>
  checks: CheckRow[]
  vios_support: SupportRow[]
  scoring: { summary: string }
}

const GRADES = ['Critical', 'Moderate', 'Low', 'Pass', 'Info']

const AssessmentTab: FC<{ onSave: (msg: string) => void; onError: (msg: string) => void }> = ({ onSave, onError }) => {
  const [data, setData] = useState<Payload | null>(null)
  const [saving, setSaving] = useState(false)
  const [rescoring, setRescoring] = useState(false)
  const [category, setCategory] = useState('all')

  useEffect(() => {
    apiFetch('/api/v1/settings/assessment')
      .then(setData)
      .catch((e: { message?: string }) => onError(e.message || 'Could not load assessment settings'))
  }, [])

  const categories = useMemo(() => ['all', ...Array.from(new Set((data?.checks || []).map((c) => c.category)))], [data])
  const visible = (data?.checks || []).filter((c) => category === 'all' || c.category === category)

  const patchCheck = (id: string, patch: Partial<CheckRow>) => {
    setData((prev) => prev ? { ...prev, checks: prev.checks.map((c) => c.id === id ? { ...c, ...patch } : c) } : prev)
  }
  const patchThreshold = (id: string, key: string, edge: 'moderate' | 'critical', raw: string) => {
    setData((prev) => {
      if (!prev) return prev
      return {
        ...prev,
        checks: prev.checks.map((c) => c.id !== id ? c : {
          ...c,
          thresholds: c.thresholds.map((t) => t.key !== key ? t : { ...t, [edge]: raw === '' ? null : Number(raw) }),
        }),
      }
    })
  }

  const save = async () => {
    if (!data) return
    setSaving(true)
    try {
      const thresholds: Record<string, Record<string, { moderate: number | null; critical: number | null }>> = {}
      const enabled: Record<string, boolean> = {}
      data.checks.forEach((check) => {
        enabled[check.id] = check.enabled
        check.thresholds.forEach((t) => {
          const changed = t.moderate !== t.moderate_default || t.critical !== t.critical_default
          if (!changed) return
          thresholds[check.id] = thresholds[check.id] || {}
          thresholds[check.id][t.key] = { moderate: t.moderate, critical: t.critical }
        })
      })
      const result = await apiFetch('/api/v1/settings/assessment', {
        method: 'PUT',
        body: JSON.stringify({
          fail_grades: data.fail_grades,
          alert_grades: data.alert_grades,
          enabled,
          thresholds,
          site: data.site,
          vios_support: data.vios_support,
        }),
      })
      onSave(`Assessment settings saved. ${result.rescored || 0} stored captures rescored.`)
    } catch (e: unknown) {
      onError(e instanceof Error ? e.message : 'Could not save assessment settings')
    } finally { setSaving(false) }
  }

  const rescoreJson = async () => {
    setRescoring(true)
    try {
      const result = await apiFetch('/api/v1/settings/assessment/rescore-json', { method: 'POST' })
      onSave(`Rescored ${result.rescored || 0} JSON uploads. ${result.kept || 0} kept their previous score.`)
    } catch (e: unknown) {
      onError(e instanceof Error ? e.message : 'Could not rescore JSON uploads')
    } finally { setRescoring(false) }
  }

  if (!data) return <div className="flex justify-center py-12"><Loader2 className="animate-spin text-accent" /></div>

  return (
    <div className="space-y-8">
      <p className="text-sm text-[#57534E]">{data.scoring.summary}</p>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <GradeSet title="Counts as failing" hint="Low and Pass count as healthy unless you include them." grades={data.fail_grades} onChange={(fail_grades) => setData({ ...data, fail_grades })} />
        <GradeSet title="Opens an alert" hint="Critical and Moderate alert unless you turn a grade off." grades={data.alert_grades} onChange={(alert_grades) => setData({ ...data, alert_grades })} />
      </div>

      <section>
        <h3 className="text-sm font-semibold text-[#1C1917] mb-3">Site inputs</h3>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <label className="text-sm text-[#334155]">Security profile
            <AppSelect className="mt-1 w-full" triggerClassName="!w-full" aria-label="Security profile" value={String(data.site.security_profile || 'IBM')} onValueChange={(v) => setData({ ...data, site: { ...data.site, security_profile: v } })} options={[{ value: 'IBM', label: 'IBM' }, { value: 'PCI', label: 'PCI' }]} />
          </label>
          <label className="text-sm text-[#334155]">Network profile
            <AppSelect className="mt-1 w-full" triggerClassName="!w-full" aria-label="Network profile" value={String(data.site.network_profile || 'LAN')} onValueChange={(v) => setData({ ...data, site: { ...data.site, network_profile: v } })} options={[{ value: 'LAN', label: 'LAN' }, { value: 'WAN', label: 'WAN' }]} />
          </label>
          <BoolField label="Regulated / production system" value={Boolean(data.site.regulated_system)} onChange={(v) => setData({ ...data, site: { ...data.site, regulated_system: v } })} />
          <BoolField label="Host is a router" value={Boolean(data.site.host_is_router)} onChange={(v) => setData({ ...data, site: { ...data.site, host_is_router: v } })} />
          <BoolField label="UDP-heavy workload" value={Boolean(data.site.udp_heavy)} onChange={(v) => setData({ ...data, site: { ...data.site, udp_heavy: v } })} />
          <BoolField label="Large-page application" value={Boolean(data.site.large_page_application)} onChange={(v) => setData({ ...data, site: { ...data.site, large_page_application: v } })} />
        </div>
      </section>

      <section>
        <h3 className="text-sm font-semibold text-[#1C1917] mb-3">VIOS end of fix support</h3>
        <div className="space-y-2">
          {data.vios_support.map((row, index) => (
            <div key={row.stream} className="grid grid-cols-1 sm:grid-cols-[8rem_1fr_auto] gap-2 items-center">
              <div className="text-sm text-[#1C1917]">{row.stream}{row.estimated ? ' (est.)' : ''}</div>
              <DateTimePicker mode="date" className="w-full" aria-label={`${row.stream} end of fix support`} value={row.end_of_fix_support} onChange={(end_of_fix_support) => {
                const vios_support = data.vios_support.slice()
                vios_support[index] = { ...row, end_of_fix_support }
                setData({ ...data, vios_support })
              }} />
              <span className="text-xs text-[#57534E]">End of fix support</span>
            </div>
          ))}
        </div>
      </section>

      <section>
        <div className="flex items-center justify-between gap-3 mb-3">
          <h3 className="text-sm font-semibold text-[#1C1917]">Checks</h3>
          <AppSelect aria-label="Check category" size="sm" value={category} onValueChange={setCategory} options={categories.map((c) => ({ value: c, label: c === 'all' ? 'All categories' : c }))} />
        </div>
        <div className="space-y-3">
          {visible.map((check) => (
            <div key={check.id} className="rounded-lg border border-[#E7E3DC] p-4 h-full">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="text-sm font-medium text-[#1C1917]">{check.id} · {check.title}</div>
                  <div className="text-xs text-[#57534E]">{check.category}{check.info_only ? ' · display only' : ''}</div>
                </div>
                <button type="button" onClick={() => patchCheck(check.id, { enabled: !check.enabled })} className={`relative w-11 h-6 rounded-full flex-shrink-0 ${check.enabled ? 'bg-accent' : 'bg-[#CBD5E1]'}`} aria-label={`${check.enabled ? 'Disable' : 'Enable'} ${check.id}`}>
                  <span className={`absolute top-[2px] w-5 h-5 rounded-full bg-white transition-all ${check.enabled ? 'left-[22px]' : 'left-[2px]'}`} />
                </button>
              </div>
              {check.thresholds.length > 0 && (
                <div className="mt-3 grid grid-cols-1 md:grid-cols-2 gap-3">
                  {check.thresholds.map((t) => (
                    <div key={t.key} className="text-xs text-[#57534E]">
                      <div className="mb-1">{t.label}</div>
                      <div className="grid grid-cols-2 gap-4 min-w-0">
                        <BandField label="Moderate" checkId={check.id} metric={t.label} value={t.moderate} unused={t.moderate_default == null && (t.moderate == null)} onChange={(raw) => patchThreshold(check.id, t.key, 'moderate', raw)} />
                        <BandField label="Critical" checkId={check.id} metric={t.label} value={t.critical} unused={t.critical_default == null && (t.critical == null)} onChange={(raw) => patchThreshold(check.id, t.key, 'critical', raw)} />
                      </div>
                      <button type="button" className="mt-1 inline-flex items-center gap-1 text-[#171717]" onClick={() => {
                        patchThreshold(check.id, t.key, 'moderate', t.moderate_default == null ? '' : String(t.moderate_default))
                        patchThreshold(check.id, t.key, 'critical', t.critical_default == null ? '' : String(t.critical_default))
                      }}><RotateCcw size={12} /> Reset</button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      </section>

      <div className="flex flex-wrap justify-end gap-2">
        <Button type="button" onClick={rescoreJson} disabled={rescoring || saving} className="flex items-center gap-2" variant="outline">
          {rescoring ? <Loader2 size={14} className="animate-spin" /> : <RotateCcw size={14} />} Rescore historical JSON uploads
        </Button>
        <Button type="button" onClick={save} disabled={saving || rescoring} className="flex items-center gap-2" variant="default">
          {saving ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />} Save assessment
        </Button>
      </div>
    </div>
  )
}

const GradeSet: FC<{ title: string; hint: string; grades: string[]; onChange: (grades: string[]) => void }> = ({ title, hint, grades, onChange }) => (
  <div className="rounded-lg border border-[#E7E3DC] p-4 h-full">
    <div className="text-sm font-medium text-[#1C1917]">{title}</div>
    <p className="text-xs text-[#57534E] mb-2">{hint}</p>
    <div className="flex flex-wrap gap-2">
      {GRADES.map((grade) => {
        const on = grades.includes(grade)
        return <button key={grade} type="button" onClick={() => onChange(on ? grades.filter((g) => g !== grade) : [...grades, grade])} className={`px-2 py-1 rounded-md text-xs border ${on ? 'bg-[#ECFDF5] border-[#A7F3D0] text-[#047857]' : 'bg-white border-[#E7E3DC] text-[#57534E]'}`}>{grade}</button>
      })}
    </div>
  </div>
)

const BandField: FC<{ label: string; checkId: string; metric: string; value: number | null; unused: boolean; onChange: (raw: string) => void }> = ({ label, checkId, metric, value, unused, onChange }) => (
  <label className="block min-w-0">
    <span className="sh-label">{label}</span>
    <Input
      className="mt-1 block w-full bg-white box-border disabled:bg-white disabled:opacity-100 disabled:text-[#6B6560] disabled:cursor-not-allowed"
      aria-label={`${checkId} ${metric} ${label.toLowerCase()}`}
      value={unused ? '' : (value ?? '')}
      placeholder={unused ? 'Not used' : ''}
      disabled={unused}
      onChange={(e) => onChange(e.target.value)}
    />
  </label>
)

const BoolField: FC<{ label: string; value: boolean; onChange: (v: boolean) => void }> = ({ label, value, onChange }) => (
  <label className="flex items-center justify-between gap-3 text-sm text-[#334155] py-2">
    {label}
    <button type="button" onClick={() => onChange(!value)} className={`relative w-11 h-6 rounded-full flex-shrink-0 ${value ? 'bg-accent' : 'bg-[#CBD5E1]'}`} aria-label={label}>
      <span className={`absolute top-[2px] w-5 h-5 rounded-full bg-white transition-all ${value ? 'left-[22px]' : 'left-[2px]'}`} />
    </button>
  </label>
)

export default AssessmentTab
