import { useEffect, useState } from 'react'
import { apiFetch } from '@/utils/api'
import PageHeader from '@/components/PageHeader'
import AppSelect from '@/components/AppSelect'
import EmptyState from '@/components/EmptyState'

interface Asset { id: string; hostname: string }

export default function Intelligence() {
  const [assets, setAssets] = useState<Asset[]>([])
  const [assetId, setAssetId] = useState('')
  const [metric, setMetric] = useState('cpu.used_pct')
  const [body, setBody] = useState<{ anomalies?: { time: string; value: number }[]; forecast_days?: number | null; explanation?: { source: string; text: string } } | null>(null)

  useEffect(() => {
    apiFetch('/api/v1/assets/').then((data) => {
      const rows = data.items || data || []
      setAssets(rows)
      if (rows[0]) setAssetId(rows[0].id)
    }).catch(() => {})
  }, [])

  useEffect(() => {
    if (!assetId) return
    apiFetch(`/api/v1/live/intelligence/assets/${assetId}?metric=${encodeURIComponent(metric)}`)
      .then(setBody)
      .catch(() => setBody(null))
  }, [assetId, metric])

  return (
    <div className="space-y-6">
      <PageHeader title="Intelligence" subtitle="Seasonal baselines, a disk forecast, and a plain-language note. A model is used only when one is configured on the server." />
      <div className="flex flex-wrap items-center gap-2">
        <div className="w-56">
          <AppSelect aria-label="Asset" value={assetId || 'none'} onValueChange={setAssetId} options={[{ value: 'none', label: 'Choose an asset' }, ...assets.map((row) => ({ value: row.id, label: row.hostname }))]} />
        </div>
        <div className="w-48">
          <AppSelect aria-label="Metric" value={metric} onValueChange={setMetric} options={[
            { value: 'cpu.used_pct', label: 'CPU' },
            { value: 'mem.used_pct', label: 'Memory' },
            { value: 'disk.used_pct', label: 'Disk' },
            { value: 'swap.used_pct', label: 'Swap' },
          ]} />
        </div>
      </div>
      {!body && <EmptyState title="No reading yet" message="Choose an asset that has live samples. The note below uses the rules when no model is configured." />}
      {body && (
        <div className="space-y-4">
          <p className="max-w-xl text-[14px] leading-6 text-[#1C1917]">{body.explanation?.text}</p>
          <p className="text-[13px] text-[#57534E]">Source: {body.explanation?.source === 'model' ? 'model' : 'rules'}. {body.forecast_days == null ? 'Disk use is not rising.' : `Disk full in ${body.forecast_days} days.`}</p>
          <p className="text-[13px] text-[#57534E]">{(body.anomalies || []).length} unusual samples in the seasonal baseline.</p>
        </div>
      )}
    </div>
  )
}
