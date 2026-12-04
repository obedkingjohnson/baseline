import { describe, expect, it } from 'vitest'
import { formatCaptureStamp, plausibleCaptureDate } from '@/utils/captureTime'
import { overviewCards } from '@/utils/overviewCards'
import { countGradeBuckets, displayedHealthScore, estateHealth, healthGrade, healthGradeFrom, healthGradeLabel, matchingHealthScore, rulebookGradeLabel, scoreWithExclusions, worstHealthGrade, worstScoreByDay } from '@/utils/healthSeverity'
import { AIX_HEALTH_CATEGORIES, normalizeCategoryKey } from '@/config/healthCatalog'

describe('estate health', () => {
  it('headlines the worst score and keeps the average separate', () => {
    expect(estateHealth([82, 40, null])).toEqual({ worst: 40, average: 61, count: 2 })
    expect(estateHealth([null, undefined])).toEqual({ worst: null, average: null, count: 0 })
    expect(displayedHealthScore(0, 'not_assessed')).toBeNull()
    expect(displayedHealthScore(0, 'critical')).toBe(0)
    expect(displayedHealthScore(null, 'healthy')).toBeNull()
  })

  it('uses one percentage for the ring and the headline', () => {
    const rulebook = { assessment: { score_model: 'collected_equal_weight' } }
    const ring = matchingHealthScore(50, 'critical', rulebook, ['critical', 'low'])
    const headline = matchingHealthScore(50, 'critical', rulebook, ['critical', 'low'])
    expect(ring.score).toBe(50)
    expect(headline.score).toBe(ring.score)
    expect(headline.severity).toBe(ring.severity)
    const jsonArchive = matchingHealthScore(95, 'healthy', {}, ['critical'])
    expect(jsonArchive.score).toBe(95)
    expect(jsonArchive.severity).toBe('healthy')
    const regraded = matchingHealthScore(69, 'warning', {
      overall_score_evaluation: { low_below: 85, warning_below: 50, critical_below: 40 },
      categories: { cpu_processor: { metrics: { wait_percent: { score: 69, severity: 'warning' } } } },
    }, ['warning'])
    expect(regraded).toEqual({ score: 69, severity: 'low' })
    const assetsCard = matchingHealthScore(69, 'low')
    const uploadedFile = matchingHealthScore(69, 'low', { overall_score_evaluation: { low_below: 85, warning_below: 50, critical_below: 40 } })
    const assetHeader = matchingHealthScore(69, 'warning', { overall_score_evaluation: { low_below: 85, warning_below: 50, critical_below: 40 } })
    expect(assetsCard.score).toBe(69)
    expect(uploadedFile).toEqual(assetHeader)
    expect(uploadedFile).toEqual({ score: 69, severity: 'low' })
    expect(rulebookGradeLabel('low')).toBe('Low')
    expect(rulebookGradeLabel('healthy')).toBeNull()
    expect(plausibleCaptureDate('1972-05-30T08:17:00Z')).toBeNull()
    expect(formatCaptureStamp('1972-05-30T08:17:00Z', '2026-11-27T08:17:00Z')).toBe('27 Nov 2026, 08:17')
  })

  it('counts an asset once per day, using the latest file, then takes the worst asset', () => {
    const points = worstScoreByDay([
      [
        { day: '2026-10-01', score: 90, timestamp: '2026-10-01T01:00:00Z' },
        { day: '2026-10-01', score: 50, timestamp: '2026-10-01T09:00:00Z' },
      ],
      [{ day: '2026-10-01', score: 80, timestamp: '2026-10-01T08:00:00Z' }],
    ])
    expect(points).toEqual([{ date: '2026-10-01', score: 50 }])
  })

  it('shows assessed categories from an old analysis that has no per-check grades', () => {
    const hidden = overviewCards({
      checks: [{ check_id: 'OS-05', grade: 'Not collected', collected: false, title: 'Missing' }],
      categories: {},
      findings: [],
    })
    expect(hidden).toEqual([])
    const old = overviewCards({
      checks: [],
      categories: {
        filesystem: { status: 'warning', findings: [{ message: 'Filesystem /var is 92 percent used' }] },
        cpu_processor: { status: 'not_assessed', metrics: [], findings: [] },
      },
      findings: [{ check_name: 'filesystem_space', status: 'warning', message: 'Filesystem /var is 92 percent used' }],
      labels: { filesystem: 'Filesystem' },
    })
    expect(old).toEqual([{ id: 'filesystem', title: 'Filesystem', grade: 'Moderate', reason: 'Filesystem /var is 92 percent used' }])
    const fromFindings = overviewCards({
      checks: [],
      categories: {},
      findings: [{ check_name: 'filesystem_space', status: 'critical', message: 'Filesystem /var is full' }],
    })
    expect(fromFindings[0].title).toBe('filesystem_space')
    expect(fromFindings[0].grade).toBe('Critical')
    const withMetric = overviewCards({
      checks: [],
      categories: {
        disk_storage_performance: {
          status: 'not_assessed',
          metrics: [{ name: 'drive count', value: 1, unit: 'count' }],
          findings: [],
        },
      },
      findings: [{ check_name: 'mystery', status: 'not_assessed', message: 'No grade' }],
      labels: { disk_storage_performance: 'Disk / Storage Performance' },
    })
    expect(withMetric).toEqual([])
    const genuineWarning = overviewCards({
      checks: [],
      categories: {},
      findings: [{ check_name: 'disk', grade: 'Warning', message: 'Drive latency is high' }],
    })
    expect(genuineWarning).toEqual([{ id: 'disk-0', title: 'disk', grade: 'Moderate', reason: 'Drive latency is high' }])
    const cpu = overviewCards({
      checks: [],
      categories: {
        cpu_processor: {
          status: 'warning',
          metrics: [
            { name: 'wait percent', value: 7, unit: '%', severity: 'warning' },
            { name: 'load average 1m', value: 36.06, severity: 'warning' },
            { name: 'load average 5m', value: 41.44, severity: 'warning' },
            { name: 'load average 15m', value: 47.83, severity: 'warning' },
          ],
          findings: [
            { message: 'Wait Percent is 7 % and was reported warning.' },
            { message: 'Load Average 1m is 36.06 and was reported warning.' },
            { message: 'Load Average 5m is 41.44 and was reported warning.' },
            { message: 'Load Average 15m is 47.83 and was reported warning.' },
          ],
        },
      },
      labels: { cpu_processor: 'CPU / Processor' },
    })
    expect(cpu).toHaveLength(1)
    expect(cpu[0].grade).toBe('Moderate')
    expect(cpu[0].reason).toContain('Load Average 1m')
    expect(cpu[0].reason).toContain('Load Average 5m')
    expect(cpu[0].reason).toContain('Load Average 15m')
    expect(cpu[0].reason).toContain('is Moderate')
    expect(cpu[0].reason.toLowerCase()).not.toContain('was reported warning')
  })

  it('drops excluded categories and individual metrics from the legacy score', () => {
    const parsed = {
      categories: {
        cpu_processor: {
          metrics: {
            wait_percent: { value: 7, score: 55, severity: 'warning' },
            load_average_1m: { value: 36.06, score: 50, severity: 'warning' },
            utilization_percent: { value: 10, score: 92, severity: 'healthy' },
          },
        },
        disk_storage_performance: {
          metrics: { max_disk_utilization_percent: { value: 92.4, score: 48, severity: 'warning' } },
        },
      },
      overall_score_evaluation: { warning_below: 70, critical_below: 40 },
    }
    const full = scoreWithExclusions(parsed, [], [])
    expect(full?.severity).toBe('warning')
    expect(full?.score).toBeLessThanOrEqual(69)
    const withoutCpu = scoreWithExclusions(parsed, ['cpu_processor'], [])
    expect(withoutCpu?.score).toBeLessThanOrEqual(69)
    const withoutBreaches = scoreWithExclusions(parsed, ['disk_storage_performance'], ['cpu_processor:wait_percent', 'cpu_processor:load_average_1m'])
    expect(withoutBreaches?.severity).toBe('healthy')
    expect(withoutBreaches?.score).toBeGreaterThanOrEqual(70)
  })

  it('scores moderate checks that have no numeric score and keeps the file score when metrics are excluded', () => {
    const parsed = {
      categories: {
        cpu_processor: {
          metrics: {
            wait_percent: { value: 7, severity: 'moderate' },
            load_average_1m: { value: 36.06, severity: 'moderate' },
            load_average_5m: { value: 41.44, severity: 'warning' },
            load_average_15m: { value: 47.83, severity: 'warning' },
            idle_percent: { value: 80, score: 100, severity: 'healthy' },
          },
        },
        disk_storage_performance: {
          metrics: { max_disk_utilization_percent: { value: 92.4, severity: 'moderate' } },
        },
      },
      overall_score_evaluation: { low_below: 85, warning_below: 50, critical_below: 40 },
    }
    const file = matchingHealthScore(100, 'healthy', parsed)
    expect(file).toEqual({ score: 69, severity: 'low' })
    expect(file.score).not.toBe(49)
    const partial = scoreWithExclusions(parsed, [], ['cpu_processor:load_average_5m', 'disk_storage_performance:max_disk_utilization_percent'])
    expect(partial).toEqual({ score: 69, severity: 'low' })
    const cleared = scoreWithExclusions(parsed, ['disk_storage_performance'], [
      'cpu_processor:wait_percent',
      'cpu_processor:load_average_1m',
      'cpu_processor:load_average_5m',
      'cpu_processor:load_average_15m',
    ])
    expect(cleared).toEqual({ score: 100, severity: 'healthy' })
    expect(matchingHealthScore(100, 'healthy', parsed)).toEqual(file)
  })

  it('keeps rulebook grades apart and maps legacy warning and healthy', () => {
    expect(healthGrade('warning')).toBe('moderate')
    expect(healthGrade('healthy')).toBe('pass')
    expect(healthGrade('ok')).toBe('pass')
    expect(healthGrade('low')).toBe('low')
    expect(healthGrade('Moderate')).toBe('moderate')
    expect(healthGradeFrom('healthy', 'Low')).toBe('low')
    expect(healthGradeFrom('warning', null)).toBe('moderate')
    expect(healthGradeLabel('critical')).toBe('Critical')
    expect(healthGradeLabel('not_assessed', 'No data')).toBe('No data')
    expect(worstHealthGrade(['pass', 'low', 'moderate'])).toBe('moderate')
    const buckets = countGradeBuckets([
      { status: 'warning', scored: true },
      { status: 'healthy', grade: 'Low', scored: true },
      { status: 'critical', scored: true },
      { status: 'ok', scored: true },
      { status: null, scored: false },
    ])
    expect(buckets).toEqual({ critical: 1, moderate: 1, low: 1, pass: 1, not_assessed: 1 })
  })

  it('covers the same 16 categories the backend catalogue uses', () => {
    expect(AIX_HEALTH_CATEGORIES).toHaveLength(16)
    expect(normalizeCategoryKey('cpu')).toBe('cpu_processor')
    expect(normalizeCategoryKey('disk')).toBe('disk_storage_performance')
    expect(AIX_HEALTH_CATEGORIES.map((c) => c.key)).toContain('os_system_boot')
  })
})
