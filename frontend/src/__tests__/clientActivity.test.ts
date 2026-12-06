import { describe, expect, it } from 'vitest'
import { actorInitials, buildClientActivity, groupActivityByDay } from '@/utils/clientActivity'

const base = {
  clientId: 'harbour',
  clientName: 'Harbour Trust',
  createdAt: '2026-03-12T09:14:00Z',
  businessUnits: [],
  systemGroups: [],
  assets: [],
  analysis: [],
}

describe('client activity', () => {
  it('logs a client creation once, keeping the person and dropping System', () => {
    const events = buildClientActivity({
      ...base,
      auditLogs: [{
        id: 4,
        action: 'create',
        resource_type: 'client',
        resource_id: 'harbour',
        tenant_id: 'harbour',
        user_email: 'ada@harbour.example',
        created_at: '2026-03-12T09:14:02Z',
        details: { client_name: 'Harbour Trust', client_id: 'harbour' },
      }],
    })
    const created = events.filter((event) => event.kind === 'client' && event.verb === 'created')
    expect(created).toHaveLength(1)
    expect(created[0].actor).toBe('ada@harbour.example')
    expect(created[0].entityName).toBe('Harbour Trust')
  })

  it('keeps a single System row when nothing was audited', () => {
    const events = buildClientActivity({ ...base, auditLogs: [] })
    expect(events).toHaveLength(1)
    expect(events[0].actor).toBe('System')
  })

  it('uses plain initials and groups today, yesterday, then a date', () => {
    expect(actorInitials('ada@harbour.example')).toBe('AD')
    expect(actorInitials('Ada Mensah')).toBe('AM')
    const now = new Date(2026, 11, 6, 15, 0, 0)
    const groups = groupActivityByDay([
      { id: '1', kind: 'asset', verb: 'registered', entityName: 'aix-lab-01', actor: 'ada@harbour.example', timestamp: new Date(2026, 11, 6, 14, 2).toISOString() },
      { id: '2', kind: 'business_unit', verb: 'created', entityName: 'Operations', actor: 'ada@harbour.example', timestamp: new Date(2026, 11, 5, 11, 0).toISOString() },
      { id: '3', kind: 'client', verb: 'created', entityName: 'Harbour Trust', actor: 'ada@harbour.example', timestamp: new Date(2026, 2, 12, 9, 14).toISOString() },
    ], now)
    expect(groups.map((group) => group.label)).toEqual(['Today', 'Yesterday', '12 Mar 2026'])
  })
})
