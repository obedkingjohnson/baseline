import { useEffect, useState } from 'react'
import type { FC } from 'react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { apiFetch } from '@/utils/api'
import AppSelect from '@/components/AppSelect'

const MODES = [
  { value: 'inherit', label: 'Inherit from client' },
  { value: 'off', label: 'Off' },
  { value: 'scheduled', label: 'Scheduled collector' },
  { value: 'always_on', label: 'Always-on agent' },
]

interface Sample { metric: string; value: number; time: string }

interface Detail {
  mode?: string
  effective_mode?: string
  effective_label?: string
  automated?: boolean
  last_check_in?: string | null
  samples?: Sample[]
}

function stamp(value?: string | null) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

/** Quiet collection status. Renders nothing for viewers when automation is off. */
const CollectionNote: FC<{ assetId: string; canEdit: boolean }> = ({ assetId, canEdit }) => {
  const [detail, setDetail] = useState<Detail | null>(null)
  const [mode, setMode] = useState('inherit')

  useEffect(() => {
    let stop = false
    apiFetch(`/api/v1/settings/collection/assets/${assetId}`)
      .then((data) => {
        if (stop || !data?.effective_mode) return
        setDetail(data)
        setMode(data.mode || 'inherit')
      })
      .catch(() => {})
    return () => { stop = true }
  }, [assetId])

  if (!detail) return null
  if (!canEdit && !detail.automated) return null

  const samples = detail.samples || []
  const names = Array.from(new Set(samples.map((row) => row.metric)))
  const byTime = new Map<string, Record<string, string | number>>()
  for (const row of samples) {
    const point = byTime.get(row.time) || { time: stamp(row.time) }
    point[row.metric] = row.value
    byTime.set(row.time, point)
  }
  const series = Array.from(byTime.values())
  const checked = stamp(detail.last_check_in)

  const save = async (next: string) => {
    setMode(next)
    const saved = await apiFetch(`/api/v1/settings/collection/assets/${assetId}`, {
      method: 'PUT', body: JSON.stringify({ mode: next }),
    }).catch(() => null)
    if (saved?.effective_mode) setDetail(saved)
  }

  return (
    <div className="mt-3 space-y-3" data-testid="collection-note">
      {detail.automated && (
        <p className="text-xs text-[#57534E]">
          {detail.effective_label}. Data arrives automatically. No upload is needed.{checked ? ` Last check-in ${checked}.` : ''}
        </p>
      )}
      {canEdit && (
        <div className="max-w-xs">
          <label className="sh-label" htmlFor="asset-collection-mode">Automatic collection</label>
          <AppSelect id="asset-collection-mode" className="w-full" aria-label="Automatic collection" value={mode} onValueChange={(value) => { void save(value) }} options={MODES} />
          <p className="mt-1 text-xs text-[#57534E]">Inherit uses the client setting. Uploads stay available.</p>
        </div>
      )}
      {detail.effective_mode === 'always_on' && series.length > 0 && (
        <div className="h-[180px]" data-testid="collection-metrics">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={series} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
              <CartesianGrid stroke="#E6E1D6" vertical={false} />
              <XAxis dataKey="time" tick={{ fontSize: 11, fill: '#57534E' }} axisLine={false} tickLine={false} />
              <YAxis width={32} tick={{ fontSize: 11, fill: '#57534E' }} axisLine={false} tickLine={false} />
              <Tooltip />
              {names.map((name, index) => (
                <Line key={name} type="linear" dataKey={name} stroke={index === 0 ? '#1C1917' : '#57534E'} strokeWidth={1.6} dot={false} />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  )
}

export default CollectionNote
