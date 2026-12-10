import { describe, expect, it } from 'vitest'
import { categoryInclusion, groupInclusion } from '@/utils/scoreExclusions'
import {
  collectPerformanceChecks,
  isLongMetricText,
  performanceStatusLabel,
  resolvePerformanceSeverity,
  scoreableMetricKeys,
} from '@/utils/performanceMetrics'

const checks = [
  {
    check_name: 'load_average_1m',
    status: 'warning',
    message: 'Load Average 1m is 36.06 load and was reported warning.',
    details: { category: 'cpu_processor', metric: 'load_average_1m' },
  },
  {
    check_name: 'load_average_15m',
    status: 'warning',
    message: 'Load Average 15m is 47.83 load and was reported warning.',
    details: { category: 'cpu_processor', metric: 'load_average_15m' },
  },
]

describe('performance metric grades', () => {
  it('keeps a health-check grade when the metric severity was stored as not assessed', () => {
    const load = resolvePerformanceSeverity(
      { value: 36.06, unit: 'load', severity: 'not_assessed' },
      checks,
      'cpu_processor',
      'load_average_1m',
    )
    expect(load).toEqual({ severity: 'warning', scored: true })
    expect(performanceStatusLabel(load.severity)).toBe('Moderate')

    const disk = resolvePerformanceSeverity(
      { value: 92.4, unit: 'percent', severity: 'not_assessed', grade: 'Moderate' },
      [],
      'disk_storage_performance',
      'max_disk_utilization_percent',
    )
    expect(disk.scored).toBe(true)
    expect(performanceStatusLabel(disk.severity)).toBe('Moderate')

    const kept = resolvePerformanceSeverity(
      { value: 41.44, unit: 'load', severity: 'warning' },
      checks,
      'cpu_processor',
      'load_average_5m',
    )
    expect(kept).toEqual({ severity: 'warning', scored: true })
  })

  it('does not borrow Load Average 1m for Load Average 15m', () => {
    const fifteen = resolvePerformanceSeverity(
      { value: 47.83, unit: 'load', severity: 'not_assessed' },
      [{ message: 'Load Average 1m is 36.06 load and was reported warning.', status: 'not_assessed' }],
      'cpu_processor',
      'load_average_15m',
    )
    expect(fifteen).toEqual({ severity: 'not_assessed', scored: false })
  })

  it('leaves genuinely not assessed and informational metrics out of the checkbox state', () => {
    const metrics = {
      load_average_1m: { value: 36.06, unit: 'load', severity: 'not_assessed' },
      load_average_5m: { value: 41.44, unit: 'load', severity: 'warning' },
      page_outs: { value: 12, unit: 'pages/s', severity: 'not_assessed' },
      logical_cpu_count: { value: 8, severity: 'informational' },
    }
    const keys = scoreableMetricKeys(metrics, checks, 'cpu_processor')
    expect(keys).toEqual(['load_average_1m', 'load_average_5m'])
    expect(resolvePerformanceSeverity(metrics.page_outs, checks, 'paging_swap', 'page_outs')).toEqual({
      severity: 'not_assessed',
      scored: false,
    })
    expect(resolvePerformanceSeverity(metrics.logical_cpu_count, checks, 'cpu_processor', 'logical_cpu_count')).toEqual({
      severity: 'informational',
      scored: false,
    })
    expect(performanceStatusLabel('informational')).toBe('Informational')

    const excluded = ['cpu_processor:load_average_1m', 'cpu_processor:load_average_5m']
    expect(categoryInclusion(keys, false, excluded, 'cpu_processor')).toBe('off')
    expect(categoryInclusion(keys, false, [], 'cpu_processor')).toBe('on')
    const referenceOnly = scoreableMetricKeys(
      { page_outs: { severity: 'not_assessed' }, logical_cpu_count: { severity: 'informational' } },
      [],
      'paging_swap',
    )
    expect(referenceOnly).toEqual([])
    expect(categoryInclusion(referenceOnly, false, [], 'paging_swap')).toBe('on')
    expect(groupInclusion([
      categoryInclusion(keys, false, [], 'cpu_processor'),
      categoryInclusion(referenceOnly, false, [], 'paging_swap'),
    ])).toBe('on')
  })

  it('reads a grade from a category finding when the health check list is empty', () => {
    const parsed = {
      categories: {
        cpu_processor: {
          findings: [{ metric: 'load_average_1m', severity: 'moderate', message: 'Load Average 1m is 36.06 load' }],
        },
      },
    }
    const evidence = collectPerformanceChecks(parsed, [])
    const load = resolvePerformanceSeverity(
      { value: 36.06, severity: 'not_assessed' },
      evidence,
      'cpu_processor',
      'load_average_1m',
    )
    expect(load.scored).toBe(true)
    expect(performanceStatusLabel(load.severity)).toBe('Moderate')
  })
})

describe('isLongMetricText', () => {
  it('keeps figures and short tokens at the large value size', () => {
    expect(isLongMetricText(36.06)).toBe(false)
    expect(isLongMetricText('84')).toBe(false)
    expect(isLongMetricText('fail_over')).toBe(false)
    expect(isLongMetricText('inoperative')).toBe(false)
    expect(isLongMetricText('7200-05-11-2546')).toBe(false)
    expect(isLongMetricText(null)).toBe(false)
  })

  it('treats an error log line as body text', () => {
    expect(isLongMetricText('192AC071 TEMP operator: ERROR LOGGING TURNED OFF')).toBe(true)
    expect(isLongMetricText('BFE4C025 PERM hardware: UNDETERMINED ERROR')).toBe(true)
  })
})
