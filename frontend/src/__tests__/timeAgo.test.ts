import { describe, expect, it } from 'vitest'
import { CustomTooltip, dayKey, outputGeneratedTime, timeAgo, trendTimestamp } from '@/pages/Dashboard'

describe('overview helpers', () => {
  it('formats seconds, minutes, hours and days', () => {
    const now = Date.now()
    expect(timeAgo(new Date(now - 5_000).toISOString())).toMatch(/s ago/)
    expect(timeAgo(new Date(now - 120_000).toISOString())).toMatch(/min ago/)
    expect(timeAgo(new Date(now - 7_200_000).toISOString())).toMatch(/h ago/)
    expect(timeAgo(new Date(now - 172_800_000).toISOString())).toMatch(/d ago/)
  })

  it('reads a capture time and draws the chart tooltip', () => {
    expect(outputGeneratedTime(null)).toBe(0)
    expect(outputGeneratedTime({ generated_at: '2026-01-01T00:00:00Z' })).toBeGreaterThan(0)
    expect(dayKey('2026-01-02T03:00:00Z')).toBe('2026-01-02')
    expect(trendTimestamp({})).toBeNull()
    expect(trendTimestamp({ completed_at: 'today' })).toBe('today')
    expect(CustomTooltip({ active: false, payload: [], label: '' })).toBeNull()
    expect(CustomTooltip({ active: true, payload: [{ color: '#991B1B', name: 'Critical', value: 2 }], label: 'CPU' })).toBeTruthy()
  })
})
