import { useCallback, useEffect, useMemo, useState } from 'react'
import type { DragEvent, FC } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowDown, ArrowLeft, ArrowUp, BarChart3, Eye, FileDown, GripVertical, Hash, Lightbulb,
  ListChecks, Loader2, Save, Table2, Trash2, Type,
} from 'lucide-react'
import PageHeader from '@/components/PageHeader'
import AppSelect from '@/components/AppSelect'
import { apiFetch } from '@/utils/api'
import { useAuth } from '@/contexts/AuthContext'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { DateTimePicker } from '@/components/DateTimePicker'
import {
  BLOCK_LABELS, createBlock, humanise, insertAt, move, normaliseCatalog, problems, remove, toPayload, update,
  type Block, type BlockType, type Catalog,
} from '@/lib/reportBuilder'

const API = '/api/v1/reports/builder'
const ICONS: Record<BlockType, FC<{ size?: number }>> = {
  kpi: Hash, table: Table2, chart: BarChart3, text: Type, findings: ListChecks, recommendations: Lightbulb,
}
const DRAG_NEW = 'application/x-shp-new-block'
const DRAG_MOVE = 'application/x-shp-move-block'

interface Layout { id: string; client_id: string; name: string; description?: string | null; blocks: Block[] }
interface ClientOption { id: string; name: string }

const ReportBuilder: FC = () => {
  const { user } = useAuth()
  const canWrite = user?.role !== 'READ_ONLY'
  const isPlatform = user?.role === 'PLATFORM_ADMIN'

  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [clients, setClients] = useState<ClientOption[]>([])
  const [clientId, setClientId] = useState<string>(user?.clientId || '')
  const [layouts, setLayouts] = useState<Layout[]>([])
  const [layoutId, setLayoutId] = useState<string | null>(null)
  const [name, setName] = useState('Untitled report')
  const [description, setDescription] = useState('')
  const [blocks, setBlocks] = useState<Block[]>([])
  const [selected, setSelected] = useState<string | null>(null)
  const [dropIndex, setDropIndex] = useState<number | null>(null)
  const [preview, setPreview] = useState<any[] | null>(null)
  const [range, setRange] = useState({ start: '', end: '' })
  const [busy, setBusy] = useState<string | null>(null)
  const [message, setMessage] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null)

  useEffect(() => {
    apiFetch(`${API}/catalog`).then((c) => setCatalog(normaliseCatalog(c))).catch((e) => setMessage({ kind: 'error', text: e.message }))
    if (isPlatform) {
      apiFetch('/api/v1/clients/').then((d) => {
        const items: ClientOption[] = (d?.items || d || []).map((c: any) => ({ id: c.id, name: c.name }))
        setClients(items)
        setClientId((cur) => cur || items[0]?.id || '')
      }).catch(() => setClients([]))
    }
  }, [isPlatform])

  const loadLayouts = useCallback(() => {
    if (!clientId) return
    apiFetch(`${API}/layouts?client_id=${encodeURIComponent(clientId)}`)
      .then((d) => setLayouts(d.items || []))
      .catch(() => setLayouts([]))
  }, [clientId])
  useEffect(loadLayouts, [loadLayouts])

  const issues = useMemo(() => problems(blocks, catalog), [blocks, catalog])
  const current = blocks.find((b) => b.id === selected) || null

  const add = (type: BlockType, index = blocks.length) => {
    const b = createBlock(type, catalog)
    setBlocks((bs) => insertAt(bs, b, index))
    setSelected(b.id)
    setPreview(null)
  }

  // Drag and drop: palette items carry DRAG_NEW, canvas items carry DRAG_MOVE.
  const onDragOverSlot = (e: DragEvent, index: number) => {
    if (!canWrite) return
    e.preventDefault()
    setDropIndex(index)
  }
  const onDrop = (e: DragEvent, index: number) => {
    e.preventDefault()
    setDropIndex(null)
    const t = e.dataTransfer.getData(DRAG_NEW) as BlockType
    if (t) return add(t, index)
    const from = Number(e.dataTransfer.getData(DRAG_MOVE))
    if (!Number.isNaN(from) && e.dataTransfer.getData(DRAG_MOVE) !== '') {
      setBlocks((bs) => move(bs, from, index))
      setPreview(null)
    }
  }

  const openLayout = (id: string) => {
    const l = layouts.find((x) => x.id === id)
    if (!l) { setLayoutId(null); setName('Untitled report'); setDescription(''); setBlocks([]); return }
    setLayoutId(l.id); setName(l.name); setDescription(l.description || ''); setBlocks(l.blocks); setSelected(null); setPreview(null)
  }

  const run = async (label: string, fn: () => Promise<void>) => {
    setBusy(label); setMessage(null)
    try { await fn() } catch (e: any) { setMessage({ kind: 'error', text: e.message || 'Something went wrong.' }) }
    finally { setBusy(null) }
  }

  const save = () => run('save', async () => {
    const body = { name, description: description || null, blocks: toPayload(blocks) }
    const saved: Layout = layoutId
      ? await apiFetch(`${API}/layouts/${layoutId}`, { method: 'PUT', body: JSON.stringify(body) })
      : await apiFetch(`${API}/layouts`, { method: 'POST', body: JSON.stringify({ ...body, client_id: clientId }) })
    setLayoutId(saved.id); setBlocks(saved.blocks); loadLayouts()
    setMessage({ kind: 'ok', text: 'Layout saved.' })
  })

  const dateRange = () => Object.fromEntries(Object.entries(range).filter(([, v]) => v))

  const runPreview = () => run('preview', async () => {
    const d = await apiFetch(`${API}/preview`, { method: 'POST', body: JSON.stringify({ client_id: clientId, blocks: toPayload(blocks), date_range: dateRange() }) })
    setPreview(d.blocks)
  })

  const generate = () => run('generate', async () => {
    if (!layoutId) throw new Error('Save the layout first.')
    await apiFetch(`${API}/layouts/${layoutId}`, { method: 'PUT', body: JSON.stringify({ name, description: description || null, blocks: toPayload(blocks) }) })
    await apiFetch(`${API}/layouts/${layoutId}/generate`, { method: 'POST', body: JSON.stringify({ date_range: dateRange() }) })
    setMessage({ kind: 'ok', text: 'PDF is being generated. It will appear in Reporting when ready.' })
  })

  const del = () => run('delete', async () => {
    if (!layoutId || !window.confirm('Delete this layout?')) return
    await apiFetch(`${API}/layouts/${layoutId}`, { method: 'DELETE' })
    openLayout(''); loadLayouts()
  })

  const Slot: FC<{ index: number }> = ({ index }) => (
    <div
      data-testid={`slot-${index}`}
      onDragOver={(e) => onDragOverSlot(e, index)}
      onDragLeave={() => setDropIndex(null)}
      onDrop={(e) => onDrop(e, index)}
      className={`transition-all rounded ${dropIndex === index ? 'h-10 border-2 border-dashed border-[#171717] bg-[#F7F7F8]' : 'h-2'}`}
    />
  )

  const dataset = catalog?.datasets.find((d) => d.key === current?.options.dataset)

  return (
    <div>
      <PageHeader
        title="Report builder"
        subtitle="Drag blocks onto the page, arrange them, preview with live data and generate a PDF."
        actions={<Button variant="ghost" asChild><Link to="/reports" className="flex items-center gap-2"><ArrowLeft size={16} />Back to reporting</Link></Button>}
      />

      <div className="mb-8 flex flex-wrap items-end gap-4 border-t border-[#E7E5E4] pt-4">
        {isPlatform && (
          <label className="flex flex-col gap-1"><span className="sh-label">Client</span>
            <AppSelect aria-label="Client" value={clientId}
              onValueChange={(v) => { setClientId(v); openLayout('') }}
              options={clients.map((c) => ({ value: c.id, label: c.name }))} />
          </label>
        )}
        <label className="flex flex-col gap-1"><span className="sh-label">Saved layouts</span>
          <AppSelect aria-label="Saved layouts" value={layoutId || ''} onValueChange={openLayout}
            options={[
              { value: '', label: 'New layout' },
              ...layouts.map((l) => ({ value: l.id, label: l.name })),
            ]} />
        </label>
        <label className="flex flex-col gap-1 flex-1 min-w-[180px]"><span className="sh-label">Report title</span>
          <Input aria-label="Report title" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} disabled={!canWrite} />
        </label>
        <label className="flex flex-col gap-1 flex-1 min-w-[180px]"><span className="sh-label">Subtitle</span>
          <Input aria-label="Subtitle" value={description} maxLength={300} onChange={(e) => setDescription(e.target.value)} disabled={!canWrite} />
        </label>
        <label className="flex flex-col gap-1"><span className="sh-label">From</span>
          <DateTimePicker aria-label="From" mode="date" value={range.start} onChange={(start) => setRange({ ...range, start })} />
        </label>
        <label className="flex flex-col gap-1"><span className="sh-label">To</span>
          <DateTimePicker aria-label="To" mode="date" value={range.end} onChange={(end) => setRange({ ...range, end })} />
        </label>
      </div>

      {message && (
        <div role={message.kind === 'error' ? 'alert' : 'status'}
             className={`mb-4 rounded-lg px-4 py-3 text-sm ${message.kind === 'error' ? 'bg-[#FEF2F2] text-[#B91C1C]' : 'bg-[#ECFDF5] text-[#047857]'}`}>
          {message.text}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-[220px_minmax(0,1fr)_320px] gap-8">
        <aside aria-label="Blocks">
          <h3 className="text-sm font-medium text-[#171717] mb-3">Blocks</h3>
          <ul className="space-y-1">
            {(catalog?.types || []).map((t) => {
              const Icon = ICONS[t]
              return (
                <li key={t}>
                  <button
                    type="button"
                    draggable={canWrite}
                    disabled={!canWrite}
                    onDragStart={(e) => { e.dataTransfer.setData(DRAG_NEW, t); e.dataTransfer.effectAllowed = 'copy' }}
                    onClick={() => add(t)}
                    title={BLOCK_LABELS[t].hint}
                    className="w-full flex items-center gap-2 px-1 py-2 text-left text-sm text-[#171717] hover:bg-[#F5F5F4] cursor-grab disabled:opacity-50"
                  >
                    <Icon size={16} /> {BLOCK_LABELS[t].name}
                  </button>
                </li>
              )
            })}
          </ul>
          <p className="mt-3 text-sm text-[#44403C]">Drag a block onto the page, or click to add it at the end.</p>
        </aside>

        <section className="min-h-[420px] border-l border-[#E7E5E4] pl-6" aria-label="Report page"
                 onDragOver={(e) => blocks.length === 0 && onDragOverSlot(e, 0)}
                 onDrop={(e) => blocks.length === 0 && onDrop(e, 0)}>
          {blocks.length === 0 && (
            <div className={`h-64 flex items-center justify-center text-sm text-[#44403C] ${dropIndex === 0 ? 'bg-[#F5F5F4]' : ''}`}>
              Drop blocks here to start your report
            </div>
          )}
          {blocks.length > 0 && <Slot index={0} />}
          {blocks.map((b, i) => {
            const Icon = ICONS[b.type]
            return (
              <div key={b.id}>
                <div
                  data-testid="canvas-block"
                  draggable={canWrite}
                  onDragStart={(e) => { e.dataTransfer.setData(DRAG_MOVE, String(i)); e.dataTransfer.effectAllowed = 'move' }}
                  onClick={() => setSelected(b.id)}
                  className={`group px-2 py-3 border-t border-[#E7E5E4] ${selected === b.id ? 'bg-[#F5F5F4]' : ''}`}
                >
                  <div className="flex items-center gap-2">
                    <GripVertical size={16} className="text-[#A8A29E] cursor-grab" aria-hidden />
                    <Icon size={16} />
                    <span className="font-medium text-sm text-[#171717] flex-1 truncate">
                      {b.title || BLOCK_LABELS[b.type].name}
                      <span className="ml-2 text-sm font-normal text-[#44403C]">{summary(b, catalog)}</span>
                    </span>
                    {canWrite && (
                      <span className="flex gap-1">
                        <button type="button" aria-label="Move up" disabled={i === 0} onClick={(e) => { e.stopPropagation(); setBlocks((bs) => move(bs, i, i - 1)) }} className="p-1 rounded hover:bg-[#F5F5F4] disabled:opacity-30"><ArrowUp size={14} /></button>
                        <button type="button" aria-label="Move down" disabled={i === blocks.length - 1} onClick={(e) => { e.stopPropagation(); setBlocks((bs) => move(bs, i, i + 2)) }} className="p-1 rounded hover:bg-[#F5F5F4] disabled:opacity-30"><ArrowDown size={14} /></button>
                        <button type="button" aria-label="Remove block" onClick={(e) => { e.stopPropagation(); setBlocks((bs) => remove(bs, b.id)); if (selected === b.id) setSelected(null); setPreview(null) }} className="p-1 rounded hover:bg-[#FEF2F2] text-[#B91C1C]"><Trash2 size={14} /></button>
                      </span>
                    )}
                  </div>
                </div>
                <Slot index={i + 1} />
              </div>
            )
          })}
        </section>

        <aside className="space-y-6 border-l border-[#E7E5E4] pl-6" aria-label="Report preview">
          <div>
            <h3 className="text-sm font-medium text-[#171717]">Preview</h3>
            <div className="mt-4 min-h-[220px]" data-testid="report-preview-pane">
              {!preview && <p className="text-sm text-[#44403C]">The report preview appears here after you preview with live data.</p>}
              {preview && preview.map((block, index) => (
                <article key={index} className="border-t border-[#E7E5E4] py-4">
                  <h4 className="text-sm font-medium text-[#171717]">{block.title || BLOCK_LABELS[block.type as BlockType]?.name || 'Section'}</h4>
                  <PreviewBody block={block} />
                </article>
              ))}
            </div>
          </div>
        <div className="space-y-3 border-t border-[#E7E5E4] pt-4" aria-label="Block settings">
          <h3 className="text-sm font-medium text-[#171717]">Block settings</h3>
          {!current && <p className="text-sm text-[#57534E]">Select a block to change it.</p>}
          {current && (
            <>
              <label className="flex flex-col gap-1"><span className="sh-label">Heading</span>
                <Input aria-label="Heading" maxLength={120} value={current.title} placeholder={BLOCK_LABELS[current.type].name}
                       onChange={(e) => setBlocks((bs) => update(bs, current.id, { title: e.target.value }))} disabled={!canWrite} />
              </label>
              {current.type === 'kpi' && (
                <label className="flex flex-col gap-1"><span className="sh-label">Figure</span>
                  <AppSelect aria-label="Figure" value={current.options.metric}
                    onValueChange={(v) => setBlocks((bs) => update(bs, current.id, { options: { metric: v } }))}
                    options={(catalog?.kpis || []).map((k) => ({ value: k.key, label: k.label }))} />
                </label>
              )}
              {current.type === 'chart' && (
                <label className="flex flex-col gap-1"><span className="sh-label">Chart</span>
                  <AppSelect aria-label="Chart" value={current.options.series}
                    onValueChange={(v) => setBlocks((bs) => update(bs, current.id, { options: { series: v } }))}
                    options={(catalog?.series || []).map((s) => ({ value: s.key, label: s.label }))} />
                </label>
              )}
              {current.type === 'table' && (
                <>
                  <label className="flex flex-col gap-1"><span className="sh-label">Data</span>
                    <AppSelect aria-label="Data" value={current.options.dataset}
                      onValueChange={(v) => {
                        const ds = catalog?.datasets.find((d) => d.key === v)
                        setBlocks((bs) => update(bs, current.id, { options: { dataset: v, columns: ds?.columns.slice(0, 5) || [] } }))
                      }}
                      options={(catalog?.datasets || []).map((d) => ({ value: d.key, label: d.label }))} />
                  </label>
                  <fieldset className="space-y-1"><legend className="sh-label">Columns</legend>
                    {dataset?.columns.map((c) => (
                      <label key={c} className="flex items-center gap-2 text-sm">
                        <input type="checkbox" checked={(current.options.columns || []).includes(c)}
                               onChange={(e) => {
                                 const cols: string[] = current.options.columns || []
                                 const next = e.target.checked ? dataset.columns.filter((x) => x === c || cols.includes(x)) : cols.filter((x) => x !== c)
                                 setBlocks((bs) => update(bs, current.id, { options: { columns: next } }))
                               }} />
                        {humanise(c)}
                      </label>
                    ))}
                  </fieldset>
                  <label className="flex flex-col gap-1"><span className="sh-label">Maximum rows</span>
                    <Input aria-label="Maximum rows" type="number" min={1} max={500} value={current.options.limit}
                           onChange={(e) => setBlocks((bs) => update(bs, current.id, { options: { limit: Number(e.target.value) } }))} />
                  </label>
                </>
              )}
              {current.type === 'findings' && (
                <label className="flex flex-col gap-1"><span className="sh-label">How many</span>
                  <Input aria-label="How many" type="number" min={1} max={100} value={current.options.limit}
                         onChange={(e) => setBlocks((bs) => update(bs, current.id, { options: { limit: Number(e.target.value) } }))} />
                </label>
              )}
              {current.type === 'text' && (
                <label className="flex flex-col gap-1"><span className="sh-label">Text</span>
                  <textarea aria-label="Text" className="sh-input min-h-[140px]" maxLength={4000} value={current.options.body}
                            onChange={(e) => setBlocks((bs) => update(bs, current.id, { options: { body: e.target.value } }))} />
                  <span className="text-xs text-[#57534E]">Leave a blank line between paragraphs.</span>
                </label>
              )}
            </>
          )}
        </div>
        </aside>
      </div>

      {issues.length > 0 && blocks.length > 0 && (
        <ul className="mt-4 text-sm text-[#B45309] list-disc pl-5" aria-label="Problems">{issues.map((p) => <li key={p}>{p}</li>)}</ul>
      )}

      <div className="mt-4 flex flex-wrap gap-2 justify-end">
        {layoutId && user?.role !== 'OPERATOR' && canWrite && (
          <Button type="button" onClick={del} className="flex items-center gap-2 text-[#B91C1C]" disabled={!!busy} variant="ghost"><Trash2 size={16} />Delete layout</Button>
        )}
        <Button type="button" onClick={runPreview} disabled={!!busy || !clientId || issues.length > 0} className="flex items-center gap-2" variant="outline">
          {busy === 'preview' ? <Loader2 size={16} className="animate-spin" /> : <Eye size={16} />}Preview with live data
        </Button>
        {canWrite && (
          <>
            <Button type="button" onClick={save} disabled={!!busy || !clientId || issues.length > 0} className="flex items-center gap-2" variant="outline">
              {busy === 'save' ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}Save layout
            </Button>
            <Button type="button" onClick={generate} disabled={!!busy || !layoutId || issues.length > 0} className="flex items-center gap-2" variant="default">
              {busy === 'generate' ? <Loader2 size={16} className="animate-spin" /> : <FileDown size={16} />}Generate PDF
            </Button>
          </>
        )}
      </div>
    </div>
  )
}

function summary(b: Block, catalog: Catalog | null): string {
  if (b.type === 'kpi') return catalog?.kpis.find((k) => k.key === b.options.metric)?.label || ''
  if (b.type === 'chart') return catalog?.series.find((s) => s.key === b.options.series)?.label || ''
  if (b.type === 'table') return `${catalog?.datasets.find((d) => d.key === b.options.dataset)?.label || ''}, ${(b.options.columns || []).length} columns`
  if (b.type === 'text') return String(b.options.body || '').slice(0, 60)
  return ''
}

export const PreviewBody: FC<{ block: any }> = ({ block }) => {
  if (block.type === 'kpi') return <div className="mt-2 text-2xl font-bold text-[#1C1917]" data-testid="preview-kpi">{String(block.value)}</div>
  if (block.type === 'text') return <div className="mt-2 text-sm text-[#334155] whitespace-pre-line">{block.body}</div>
  if (block.type === 'chart') {
    return (
      <div className="mt-2 space-y-1">
        {block.points.length === 0 && <p className="text-xs text-[#6B6560]">No data in this period.</p>}
        {block.points.map((p: any) => (
          <div key={p.label} className="text-xs">
            <div className="flex justify-between"><span>{p.label}</span><strong>{p.value}</strong></div>
            <div className="h-1.5 bg-[#EFEBE4] rounded"><div className="h-full bg-[#171717] rounded" style={{ width: `${p.pct}%` }} /></div>
          </div>
        ))}
      </div>
    )
  }
  if (block.type === 'table') {
    return (
      <div className="mt-2 overflow-x-auto">
        <table className="sh-table">
          <thead><tr>{block.columns.map((c: string) => <th key={c}>{humanise(c)}</th>)}</tr></thead>
          <tbody>
            {block.rows.length === 0 && <tr><td colSpan={block.columns.length} className="text-[#6B6560]">No data in this period.</td></tr>}
            {block.rows.slice(0, 10).map((r: any[], i: number) => <tr key={i}>{r.map((v, j) => <td key={j}>{v ?? '-'}</td>)}</tr>)}
          </tbody>
        </table>
        {block.rows.length > 10 && <p className="text-xs text-[#57534E] mt-1">Showing 10 of {block.rows.length} rows. The PDF includes them all.</p>}
      </div>
    )
  }
  const entries: any[] = block.entries || []
  return (
    <ul className="mt-2 text-xs space-y-1">
      {entries.length === 0 && <li className="text-[#6B6560]">Nothing to show.</li>}
      {entries.map((f, i) => <li key={i}>{typeof f === 'string' ? f : `${f.asset}: ${f.message}`}</li>)}
    </ul>
  )
}

export default ReportBuilder
