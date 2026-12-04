import { chooseSelectOption } from '@/test/select'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'

const auth = { user: { id: 'u', email: 'e', name: 'n', role: 'OPERATOR', clientId: 'c1' } as any }
vi.mock('@/contexts/AuthContext', () => ({ useAuth: () => auth }))

const catalog = {
  types: ['kpi', 'table', 'chart', 'text', 'findings', 'recommendations'],
  kpis: [{ key: 'health_score', label: 'Overall health' }, { key: 'open_alerts', label: 'Open alerts' }],
  datasets: [{ key: 'assets', label: 'Assets', columns: ['hostname', 'score', 'status'] },
             { key: 'alerts', label: 'Alerts', columns: ['title', 'severity'] }],
  series: [{ key: 'alerts_by_severity', label: 'Alerts by severity' }, { key: 'asset_scores', label: 'Scores' }],
  max_blocks: 40,
}

const calls: { url: string; init?: RequestInit }[] = []
let layouts: any[] = []
const ok = (b: unknown, s = 200) => new Response(s === 204 ? null : JSON.stringify(b), { status: s, headers: { 'Content-Type': 'application/json' } })

function server(url: string, init?: RequestInit) {
  calls.push({ url, init })
  const m = init?.method || 'GET'
  if (url.endsWith('/catalog')) return ok(catalog)
  if (url.includes('/api/v1/clients/')) return ok({ items: [{ id: 'c1', name: 'Acme' }, { id: 'c2', name: 'Beta' }] })
  if (url.includes('/layouts?')) return ok({ items: layouts })
  if (url.endsWith('/preview')) {
    const body = JSON.parse(String(init?.body))
    return ok({ blocks: body.blocks.map((b: any) => ({
      ...b,
      ...(b.type === 'kpi' ? { value: 87 } : {}),
      ...(b.type === 'text' ? { body: b.options.body } : {}),
      ...(b.type === 'chart' ? { points: [{ label: 'critical', value: 2, pct: 100 }] } : {}),
      ...(b.type === 'table' ? { columns: b.options.columns, rows: Array.from({ length: 12 }, (_, i) => [`h${i}`, null]) } : {}),
      ...(b.type === 'findings' ? { entries: [{ asset: 'h1', message: 'Disk full' }] } : {}),
      ...(b.type === 'recommendations' ? { entries: [] } : {}),
    })) })
  }
  if (url.endsWith('/generate')) return ok({ report_id: 'r1' }, 202)
  if (m === 'POST' && url.endsWith('/layouts')) {
    const body = JSON.parse(String(init?.body)); const l = { id: 'L1', ...body }; layouts = [l]; return ok(l, 201)
  }
  if (m === 'PUT') { const body = JSON.parse(String(init?.body)); return ok({ id: 'L1', client_id: 'c1', ...body }) }
  if (m === 'DELETE') { layouts = []; return ok(null, 204) }
  return ok({}, 404)
}

function dt() {
  const store: Record<string, string> = {}
  return { setData: (k: string, v: string) => { store[k] = v }, getData: (k: string) => store[k] ?? '', effectAllowed: '' }
}

async function renderPage() {
  const { default: ReportBuilder } = await import('@/pages/ReportBuilder')
  render(<MemoryRouter><ReportBuilder /></MemoryRouter>)
  await screen.findByRole('button', { name: /Headline number/ })
}

describe('ReportBuilder page', () => {
  beforeEach(() => {
    calls.length = 0; layouts = []
    auth.user = { id: 'u', email: 'e', name: 'n', role: 'OPERATOR', clientId: 'c1' }
    vi.stubGlobal('fetch', vi.fn((u: string, i?: RequestInit) => Promise.resolve(server(u, i))))
  })
  afterEach(() => { cleanup(); vi.unstubAllGlobals() })

  it('drags blocks from the palette, reorders, edits, previews, saves and generates', async () => {
    await renderPage()
    const page = screen.getByRole('region', { name: 'Report page' })
    // empty canvas accepts a drop
    const d1 = dt()
    fireEvent.dragStart(screen.getByRole('button', { name: /Headline number/ }), { dataTransfer: d1 })
    fireEvent.dragOver(page, { dataTransfer: d1 })
    fireEvent.drop(page, { dataTransfer: d1 })
    expect(screen.getAllByTestId('canvas-block')).toHaveLength(1)
    // click adds at the end
    fireEvent.click(screen.getByRole('button', { name: /^Text/ }))
    fireEvent.click(screen.getByRole('button', { name: /^Table/ }))
    fireEvent.click(screen.getByRole('button', { name: /Bar chart/ }))
    fireEvent.click(screen.getByRole('button', { name: /Top findings/ }))
    fireEvent.click(screen.getByRole('button', { name: /Recommendations/ }))
    expect(screen.getAllByTestId('canvas-block')).toHaveLength(6)
    // text block with no body is a problem
    expect((screen.getByLabelText('Problems')).textContent).toContain('write some text')
    fireEvent.click(within(screen.getAllByTestId('canvas-block')[1]).getByText('Text'))
    fireEvent.change(screen.getByLabelText('Text'), { target: { value: 'Quarterly summary' } })
    fireEvent.change(screen.getByLabelText('Heading'), { target: { value: 'Intro' } })
    expect(screen.queryByLabelText('Problems')).toBeNull()
    // drag the text block (index 1) to the top slot
    const d2 = dt()
    fireEvent.dragStart(screen.getAllByTestId('canvas-block')[1], { dataTransfer: d2 })
    fireEvent.dragOver(screen.getByTestId('slot-0'), { dataTransfer: d2 })
    fireEvent.drop(screen.getByTestId('slot-0'), { dataTransfer: d2 })
    expect((screen.getAllByTestId('canvas-block')[0]).textContent).toContain('Intro')
    // drop a new block between, via a slot
    const d3 = dt()
    fireEvent.dragStart(screen.getByRole('button', { name: /Headline number/ }), { dataTransfer: d3 })
    fireEvent.drop(screen.getByTestId('slot-1'), { dataTransfer: d3 })
    expect(screen.getAllByTestId('canvas-block')).toHaveLength(7)
    // move buttons and remove
    fireEvent.click(within(screen.getAllByTestId('canvas-block')[1]).getByLabelText('Move down'))
    fireEvent.click(within(screen.getAllByTestId('canvas-block')[2]).getByLabelText('Move up'))
    fireEvent.click(within(screen.getAllByTestId('canvas-block')[1]).getByLabelText('Remove block'))
    expect(screen.getAllByTestId('canvas-block')).toHaveLength(6)
    // settings for kpi, table, chart, findings
    fireEvent.click(within(screen.getAllByTestId('canvas-block')[1]).getByText('Headline number'))
    await chooseSelectOption('Figure', 'Open alerts')
    fireEvent.click(within(screen.getAllByTestId('canvas-block')[2]).getByText('Table'))
    await chooseSelectOption('Data', 'Alerts')
    await chooseSelectOption('Data', 'Assets')
    fireEvent.click(screen.getByLabelText('Status'))
    fireEvent.click(screen.getByLabelText('Hostname'))
    fireEvent.click(screen.getByLabelText('Hostname'))
    fireEvent.change(screen.getByLabelText('Maximum rows'), { target: { value: '20' } })
    fireEvent.click(within(screen.getAllByTestId('canvas-block')[3]).getByText('Bar chart'))
    await chooseSelectOption('Chart', 'Scores')
    fireEvent.click(within(screen.getAllByTestId('canvas-block')[4]).getByText('Top findings'))
    fireEvent.change(screen.getByLabelText('How many'), { target: { value: '3' } })
    fireEvent.change(screen.getByLabelText('Report title'), { target: { value: 'Board pack' } })
    fireEvent.change(screen.getByLabelText('Subtitle'), { target: { value: 'Monthly' } })
    fireEvent.change(screen.getByLabelText('From'), { target: { value: '2026-01-01' } })
    fireEvent.change(screen.getByLabelText('To'), { target: { value: '2026-12-31' } })

    fireEvent.click(screen.getByRole('button', { name: /Preview with live data/ }))
    expect((await screen.findByTestId('preview-kpi')).textContent).toContain('87')
    expect(screen.getByText('Showing 10 of 12 rows. The PDF includes them all.')).toBeTruthy()
    expect(screen.getByText('h1: Disk full')).toBeTruthy()
    const prev = calls.find((c) => c.url.endsWith('/preview'))!
    expect(JSON.parse(String(prev.init!.body)).date_range).toEqual({ start: '2026-01-01', end: '2026-12-31' })

    expect((screen.getByRole('button', { name: /Generate PDF/ }) as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: /Save layout/ }))
    expect(await screen.findByText('Layout saved.')).toBeTruthy()
    const saved = JSON.parse(String(calls.find((c) => c.init?.method === 'POST' && c.url.endsWith('/layouts'))!.init!.body))
    expect(saved.client_id).toBe('c1')
    expect(saved.name).toBe('Board pack')
    expect(saved.blocks[0]).toMatchObject({ type: 'text', title: 'Intro' })
    expect(saved.blocks.find((b: any) => b.type === 'table').options.columns).toEqual(['hostname', 'score'])

    fireEvent.click(screen.getByRole('button', { name: /Save layout/ }))
    await waitFor(() => expect(calls.some((c) => c.init?.method === 'PUT')).toBe(true))
    // Save clears the status line while it is in flight and writes it again when it
    // finishes. Generate must wait, or that later "Layout saved." replaces the PDF line.
    const generate = screen.getByRole('button', { name: /Generate PDF/ })
    await waitFor(() => expect((generate as HTMLButtonElement).disabled).toBe(false))
    fireEvent.click(generate)
    expect(await screen.findByText(/PDF is being generated/)).toBeTruthy()
  })

  it('opens a saved layout and shows server errors', async () => {
    layouts = [{ id: 'L9', client_id: 'c1', name: 'Saved one', description: 'd', blocks: [{ id: 'x', type: 'recommendations', title: '', options: {} }] }]
    await renderPage()
    await chooseSelectOption('Saved layouts', 'Saved one')
    expect((screen.getByLabelText('Report title') as HTMLInputElement).value).toBe('Saved one')
    expect(screen.getAllByTestId('canvas-block')).toHaveLength(1)
    vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(ok({ detail: 'block 1: nope' }, 422))))
    fireEvent.click(screen.getByRole('button', { name: /Preview with live data/ }))
    expect((await screen.findByRole('alert')).textContent).toContain('block 1: nope')
    await chooseSelectOption('Saved layouts', 'New layout')
    expect(screen.queryAllByTestId('canvas-block')).toHaveLength(0)
  })

  it('lets admins delete and pick a client; read-only users can only preview', async () => {
    auth.user = { id: 'u', email: 'e', name: 'n', role: 'PLATFORM_ADMIN' }
    layouts = [{ id: 'L9', client_id: 'c1', name: 'Saved one', blocks: [{ id: 'x', type: 'findings', title: '', options: { limit: 5 } }] }]
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    await renderPage()
    await chooseSelectOption('Saved layouts', 'Saved one')
    fireEvent.click(screen.getByRole('button', { name: /Delete layout/ }))
    await waitFor(() => expect(calls.some((c) => c.init?.method === 'DELETE')).toBe(true))
    await chooseSelectOption('Client', 'Beta')
    await waitFor(() => expect(calls.some((c) => c.url.includes('client_id=c2'))).toBe(true))
    cleanup()

    auth.user = { id: 'u', email: 'e', name: 'n', role: 'READ_ONLY', clientId: 'c1' }
    await renderPage()
    expect((screen.getByRole('button', { name: /Headline number/ }) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.queryByRole('button', { name: /Save layout/ })).toBeNull()
  })
})
