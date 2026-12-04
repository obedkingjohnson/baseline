import { describe, expect, it } from 'vitest'
import {
  createBlock, defaultOptions, humanise, normaliseCatalog, insertAt, move, problems, remove, toPayload, update,
  type Catalog,
} from '@/lib/reportBuilder'

const catalog: Catalog = {
  types: ['kpi', 'table', 'chart', 'text', 'findings', 'recommendations'],
  kpis: [{ key: 'open_alerts', label: 'Open alerts' }],
  datasets: [{ key: 'alerts', label: 'Alerts', columns: ['a', 'b', 'c', 'd', 'e', 'f'] }],
  series: [{ key: 'asset_scores', label: 'Scores' }],
  max_blocks: 3,
}

const ids = (bs: { id: string }[]) => bs.map((b) => b.id)

describe('report builder helpers', () => {
  it('creates blocks with catalog defaults', () => {
    expect(defaultOptions('kpi', catalog)).toEqual({ metric: 'open_alerts' })
    expect(defaultOptions('table', catalog)).toEqual({ dataset: 'alerts', columns: ['a', 'b', 'c', 'd', 'e'], limit: 25 })
    expect(defaultOptions('chart', catalog)).toEqual({ series: 'asset_scores' })
    expect(defaultOptions('kpi')).toEqual({ metric: 'health_score' })
    expect(defaultOptions('table')).toEqual({ dataset: 'assets', columns: [], limit: 25 })
    expect(defaultOptions('chart')).toEqual({ series: 'alerts_by_severity' })
    expect(defaultOptions('text')).toEqual({ body: '' })
    expect(defaultOptions('findings')).toEqual({ limit: 10 })
    expect(defaultOptions('recommendations')).toEqual({})
    const a = createBlock('kpi', catalog)
    const b = createBlock('kpi', catalog)
    expect(a.id).not.toBe(b.id)
  })

  it('inserts, moves and removes', () => {
    const [a, b, c] = ['kpi', 'text', 'chart'].map((t) => createBlock(t as any))
    let bs = insertAt([], a, 0)
    bs = insertAt(bs, c, 99)
    bs = insertAt(bs, b, 1)
    expect(ids(bs)).toEqual([a.id, b.id, c.id])
    expect(ids(insertAt(bs, createBlock('text'), -5))[0]).not.toBe(a.id)
    expect(ids(move(bs, 0, 3))).toEqual([b.id, c.id, a.id])
    expect(ids(move(bs, 2, 0))).toEqual([c.id, a.id, b.id])
    expect(ids(move(bs, 0, 2))).toEqual([b.id, a.id, c.id])
    expect(move(bs, 1, 1)).toBe(bs)
    expect(move(bs, 7, 0)).toBe(bs)
    expect(ids(remove(bs, b.id))).toEqual([a.id, c.id])
  })

  it('updates title and merges options', () => {
    const t = createBlock('table', catalog)
    const [u] = update([t], t.id, { title: 'Recent', options: { limit: 5 } })
    expect(u.title).toBe('Recent')
    expect(u.options).toMatchObject({ dataset: 'alerts', limit: 5 })
    expect(update([t], 'nope', { title: 'x' })[0]).toBe(t)
  })

  it('reports problems before saving', () => {
    expect(problems([])).toEqual(['Add at least one block.'])
    const text = createBlock('text')
    const table = { ...createBlock('table'), options: { dataset: 'assets', columns: [] } }
    const p = problems([text, table, createBlock('kpi'), createBlock('kpi')], catalog)
    expect(p).toContain('A report can have at most 3 blocks.')
    expect(p).toContain('Block 1: write some text.')
    expect(p).toContain('Block 2: choose at least one column.')
    expect(problems([createBlock('kpi')], catalog)).toEqual([])
  })

  it('serialises and humanises', () => {
    const k = { ...createBlock('kpi'), extra: 1 } as any
    expect(Object.keys(toPayload([k])[0]).sort()).toEqual(['id', 'options', 'title', 'type'])
    expect(humanise('memory_gb')).toBe('Memory gb')
  })

  it('normalises partial catalogs', () => {
    expect(normaliseCatalog(undefined)).toEqual({ types: [], kpis: [], datasets: [], series: [], max_blocks: 40 })
    const c = normaliseCatalog({ types: ['kpi', 'bogus'], datasets: [{ key: 'a' }], max_blocks: 5 })
    expect(c.types).toEqual(['kpi'])
    expect(c.datasets[0].columns).toEqual([])
    expect(c.max_blocks).toBe(5)
  })
})
