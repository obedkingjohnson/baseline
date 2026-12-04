// Pure helpers for the report builder (kept apart from the page so they are unit tested).

export type BlockType = 'kpi' | 'table' | 'chart' | 'text' | 'findings' | 'recommendations'

export interface Block {
  id: string
  type: BlockType
  title: string
  options: Record<string, any>
}

export interface Catalog {
  types: BlockType[]
  kpis: { key: string; label: string }[]
  datasets: { key: string; label: string; columns: string[] }[]
  series: { key: string; label: string }[]
  max_blocks: number
}

export const BLOCK_LABELS: Record<BlockType, { name: string; hint: string }> = {
  kpi: { name: 'Headline number', hint: 'One key figure, such as overall health or open alerts' },
  table: { name: 'Table', hint: 'Rows from assets, alerts or health categories' },
  chart: { name: 'Bar chart', hint: 'Alerts by severity or status, scores by asset or category' },
  text: { name: 'Text', hint: 'Your own commentary or summary' },
  findings: { name: 'Top findings', hint: 'The most serious warning and critical findings' },
  recommendations: { name: 'Recommendations', hint: 'Suggested next steps from the data' },
}

let counter = 0
export const newId = (): string =>
  (globalThis.crypto && 'randomUUID' in globalThis.crypto)
    ? globalThis.crypto.randomUUID()
    : `b-${Date.now().toString(36)}-${(counter++).toString(36)}`

export function defaultOptions(type: BlockType, catalog?: Catalog | null): Record<string, any> {
  switch (type) {
    case 'kpi':
      return { metric: catalog?.kpis[0]?.key ?? 'health_score' }
    case 'table': {
      const ds = catalog?.datasets[0]
      return { dataset: ds?.key ?? 'assets', columns: ds ? ds.columns.slice(0, 5) : [], limit: 25 }
    }
    case 'chart':
      return { series: catalog?.series[0]?.key ?? 'alerts_by_severity' }
    case 'text':
      return { body: '' }
    case 'findings':
      return { limit: 10 }
    default:
      return {}
  }
}

export function createBlock(type: BlockType, catalog?: Catalog | null): Block {
  return { id: newId(), type, title: '', options: defaultOptions(type, catalog) }
}

/** Insert ``block`` at ``index`` (clamped). */
export function insertAt(blocks: Block[], block: Block, index: number): Block[] {
  const i = Math.max(0, Math.min(index, blocks.length))
  return [...blocks.slice(0, i), block, ...blocks.slice(i)]
}

/** Move the block at ``from`` so it ends up before the item that was at ``to``. */
export function move(blocks: Block[], from: number, to: number): Block[] {
  if (from < 0 || from >= blocks.length || from === to) return blocks
  const next = blocks.slice()
  const [b] = next.splice(from, 1)
  const target = to > from ? to - 1 : to
  next.splice(Math.max(0, Math.min(target, next.length)), 0, b)
  return next
}

export const remove = (blocks: Block[], id: string): Block[] => blocks.filter((b) => b.id !== id)

export const update = (blocks: Block[], id: string, patch: Partial<Block>): Block[] =>
  blocks.map((b) => (b.id === id ? { ...b, ...patch, options: { ...b.options, ...(patch.options || {}) } } : b))

/** Client-side check that mirrors the server's validation, so problems show before saving. */
export function problems(blocks: Block[], catalog?: Catalog | null): string[] {
  const out: string[] = []
  if (!blocks.length) out.push('Add at least one block.')
  if (catalog && blocks.length > catalog.max_blocks) out.push(`A report can have at most ${catalog.max_blocks} blocks.`)
  blocks.forEach((b, i) => {
    const n = `Block ${i + 1}`
    if (b.type === 'text' && !String(b.options.body || '').trim()) out.push(`${n}: write some text.`)
    if (b.type === 'table' && !(b.options.columns || []).length) out.push(`${n}: choose at least one column.`)
  })
  return out
}

export const toPayload = (blocks: Block[]) =>
  blocks.map(({ id, type, title, options }) => ({ id, type, title, options }))

export const humanise = (key: string): string => {
  const s = key.replace(/_/g, ' ')
  return s.charAt(0).toUpperCase() + s.slice(1)
}

/** Accept a partial or older catalog response without crashing the page. */
export function normaliseCatalog(raw: any): Catalog {
  const arr = (v: any) => (Array.isArray(v) ? v : [])
  return {
    types: arr(raw?.types).filter((t: string) => t in BLOCK_LABELS),
    kpis: arr(raw?.kpis),
    datasets: arr(raw?.datasets).map((d: any) => ({ ...d, columns: arr(d?.columns) })),
    series: arr(raw?.series),
    max_blocks: Number(raw?.max_blocks) || 40,
  }
}
