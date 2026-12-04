import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { Activity } from 'lucide-react'
import DataTable from '@/components/DataTable'
import EmptyState from '@/components/EmptyState'
import HealthRing from '@/components/HealthRing'
import { IconButton } from '@/components/IconButton'
import LoadingSkeleton from '@/components/LoadingSkeleton'
import MetricCard from '@/components/MetricCard'
import PageHeader from '@/components/PageHeader'
import ContentCard from '@/components/ContentCard'
import StatusBadge from '@/components/StatusBadge'
import TrendIndicator from '@/components/TrendIndicator'

afterEach(cleanup)

interface Row { id: string; name: string; score: number }
const rows: Row[] = Array.from({ length: 23 }, (_, i) => ({ id: `r${i}`, name: `host-${String(i).padStart(2, '0')}`, score: (i * 37) % 100 }))
const cols = [
  { key: 'name', header: 'Name', sortable: true },
  { key: 'score', header: 'Score', sortable: true, render: (r: Row) => <b>{r.score}</b> },
]
const names = () => screen.getAllByRole('row').slice(1).map((r) => r.textContent)

describe('DataTable', () => {
  it('paginates, sorts both ways and reports clicks', () => {
    const onRowClick = vi.fn()
    render(<DataTable columns={cols} data={rows} keyExtractor={(r) => r.id} onRowClick={onRowClick} pageSizeOptions={[5, 10]} />)
    expect(screen.getAllByRole('row')).toHaveLength(11)
    fireEvent.click(screen.getByText('Name'))
    expect(names()[0]).toContain('host-00')
    fireEvent.click(screen.getByText('Name'))
    expect(names()[0]).toContain('host-22')
    fireEvent.click(screen.getByText('Score'))
    fireEvent.click(screen.getAllByRole('row')[1])
    expect(onRowClick).toHaveBeenCalledOnce()
    const buttons = screen.getAllByRole('button')
    buttons.forEach((b) => fireEvent.click(b))
    const select = screen.queryByRole('combobox')
    if (select) fireEvent.change(select, { target: { value: '5' } })
  })

  it('shows loading and empty states', () => {
    const { rerender } = render(<DataTable columns={cols} data={[]} keyExtractor={(r: Row) => r.id} isLoading />)
    rerender(<DataTable columns={cols} data={[]} keyExtractor={(r: Row) => r.id} emptyTitle="Nothing here" emptyMessage="Add one"
                        emptyAction={{ label: 'Add', onClick: () => {} }} sortable={false} />)
    expect(screen.getByText('Nothing here')).toBeTruthy()
    fireEvent.click(screen.getByText('Add'))
  })
})

describe('small components', () => {
  it('render their content', () => {
    render(
      <div>
        <PageHeader title="Title" subtitle="Sub" actions={<button>Act</button>} />
        <ContentCard title="Card" actions={<span>x</span>}>Body</ContentCard>
        <ContentCard noPadding>Bare</ContentCard>
        <EmptyState title="Empty" message="Msg" icon="/x.svg" action={{ label: 'Go', onClick: () => {} }} />
        <MetricCard label="Assets" value={12} trend={-3} icon={Activity} />
        <MetricCard label="Alerts" value="5" icon={Activity} />
        <TrendIndicator value={4} />
        <TrendIndicator value={-2} suffix="pt" />
        <TrendIndicator value={0} />
        {['critical', 'high', 'warning', 'medium', 'low', 'info', 'informational', 'passed', 'healthy', 'weird'].map((s) =>
          <StatusBadge key={s} severity={s} size={s === 'high' ? 'lg' : 'sm'} />)}
        {[95, 70, 30, 0].map((s) => <HealthRing key={s} score={s} />)}
        <HealthRing score={50} severity="critical" size={40} />
        {(['text', 'card', 'table', 'chart'] as const).map((v) => <LoadingSkeleton key={v} variant={v as any} rows={2} />)}
      </div>,
    )
    for (const t of ['Title', 'Sub', 'Card', 'Body', 'Bare', 'Empty', 'Assets', '12']) expect(screen.getAllByText(t).length).toBeGreaterThan(0)
  })

  it('prints the same score the headline uses, without an in-between number', () => {
    render(<HealthRing score={50} severity="critical" />)
    expect(screen.getByText('50')).toBeTruthy()
    expect(screen.queryByText('44')).toBeNull()
  })

  it('covers the remaining score colours and the shared icon button', () => {
    const onClick = vi.fn()
    const { container } = render(
      <div>
        <IconButton aria-label="Refresh" onClick={onClick}>R</IconButton>
        <HealthRing score={96} severity="online" />
        <HealthRing score={68} severity="warning" />
        <HealthRing score={81} severity="low" />
        <HealthRing score={80} severity="custom" />
        <HealthRing score={50} severity="custom" />
        <HealthRing score={10} severity="custom" />
        <StatusBadge severity="nota ssessed" />
        <StatusBadge severity="critical" />
        <StatusBadge severity="acknowledged" />
        <StatusBadge severity="escalated" />
        <StatusBadge severity="open" />
      </div>,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Refresh' }))
    expect(onClick).toHaveBeenCalledOnce()
    expect(screen.getByLabelText('Health score 96/100. Status: Pass.')).toBeTruthy()
    const strokes = Array.from(container.querySelectorAll('circle')).map((node) => node.getAttribute('stroke'))
    expect(strokes).toContain('#A6854A')
    expect(strokes).toContain('#5C7394')
    expect(strokes).toContain('#4E8A66')
    expect(strokes).toContain('#A35D58')
    expect(screen.getByText('Critical').className).toContain('bg-[#F3E4E1]')
    expect(screen.getByText('Acknowledged').className).toContain('bg-[#F6F4EF]')
    expect(screen.getByText('Escalated').className).toContain('bg-[#E4EAF1]')
    expect(screen.getByText('Open').className).toContain('bg-[#F6F4EF]')
    expect(screen.getByText('Not assessed')).toBeTruthy()
  })

  it('keeps a square ring when the surrounding row is taller than the score', () => {
    const { container } = render(<HealthRing score={50} severity="critical" size={40} />)
    const ring = container.querySelector('[aria-label]') as HTMLElement
    expect(ring.className).toContain('aspect-square')
    expect(ring.className).toContain('shrink-0')
    expect(ring.style.width).toBe('40px')
    expect(ring.style.height).toBe('40px')
    const svg = container.querySelector('svg')
    expect(svg?.getAttribute('viewBox')).toBe('0 0 40 40')
    expect(svg?.getAttribute('preserveAspectRatio')).toBe('xMidYMid meet')
  })
})
