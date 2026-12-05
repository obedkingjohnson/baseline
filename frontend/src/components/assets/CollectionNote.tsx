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
  samples?: Sample[]
}

function stamp(value?: string | null) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

function useCollectionDetail(assetId: string) {
  const [detail, setDetail] = useState<Detail | null>(null)
  useEffect(() => {
    let stop = false
    apiFetch(`/api/v1/settings/collection/assets/${assetId}`)
      .then((data) => { if (!stop && data?.mode) setDetail(data) })
      .catch(() => {})
    return () => { stop = true }
  }, [assetId])
  return { detail, setDetail }
}

/** Mode override. Lives on the Configuration tab. */
export const CollectionModeField: FC<{ assetId: string }> = ({ assetId }) => {
  const { detail, setDetail } = useCollectionDetail(assetId)
  const [mode, setMode] = useState('inherit')
  useEffect(() => { if (detail?.mode) setMode(detail.mode) }, [detail?.mode])
  if (!detail) return null

  const save = async (next: string) => {
    setMode(next)
    const saved = await apiFetch(`/api/v1/settings/collection/assets/${assetId}`, {
      method: 'PUT', body: JSON.stringify({ mode: next }),
    }).catch(() => null)
    if (saved?.mode) setDetail(saved)
  }

  return (
    <div className="max-w-xs" data-testid="collection-mode-field">
      <label className="sh-label" htmlFor="asset-collection-mode">Automatic collection</label>
      <AppSelect id="asset-collection-mode" className="w-full" aria-label="Automatic collection" value={mode} onValueChange={(value) => { void save(value) }} options={MODES} />
      <p className="mt-1 text-xs text-[#57534E]">Inherit uses the client setting. Uploads stay available.</p>
    </div>
  )
}

/** Recent samples. Lives on the Performance tab. */
export const CollectionSamples: FC<{ assetId: string }> = ({ assetId }) => {
  const { detail } = useCollectionDetail(assetId)
  const samples = detail?.effective_mode === 'always_on' ? (detail.samples || []) : []
  if (samples.length === 0) return null
  const names = Array.from(new Set(samples.map((row) => row.metric)))
  const byTime = new Map<string, Record<string, string | number>>()
  for (const row of samples) {
    const point = byTime.get(row.time) || { time: stamp(row.time) }
    point[row.metric] = row.value
    byTime.set(row.time, point)
  }
  return (
    <div className="sh-card p-6" data-testid="collection-metrics">
      <h3 className="text-h3 text-[#1C1917]">Live samples</h3>
      <p className="text-xs text-[#57534E] mt-1 mb-5">CPU, memory and disk from the always-on agent.</p>
      <div className="h-[230px]">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={Array.from(byTime.values())} margin={{ top: 16, right: 12, left: 0, bottom: 0 }}>
            <CartesianGrid stroke="#E6E1D6" vertical={false} />
            <XAxis dataKey="time" tick={{ fontSize: 11, fill: '#57534E' }} axisLine={false} tickLine={false} />
            <YAxis width={32} tick={{ fontSize: 11, fill: '#57534E' }} axisLine={false} tickLine={false} />
            <Tooltip />
            {names.map((name, index) => (
              <Line key={name} type="linear" dataKey={name} stroke={index === 0 ? '#171717' : '#57534E'} strokeWidth={1.75} dot={{ r: 3, fill: '#171717', stroke: '#fff', strokeWidth: 1 }} isAnimationActive={false} />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}
