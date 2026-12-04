import { INVENTORY_METRICS, normalizeCategoryKey } from '@/config/healthCatalog'

export type HealthSeverity = 'healthy' | 'warning' | 'critical' | 'not_assessed'
export type HealthGrade = 'critical' | 'moderate' | 'low' | 'pass' | 'not_assessed'

const CRITICAL = ['critical', 'failed', 'failure', 'error', 'severe']
const WARNING = ['warning', 'warn', 'degraded', 'high', 'moderate']
const HEALTHY = ['healthy', 'passed', 'pass', 'ok', 'online', 'success', 'low']

/** Muted grade inks for charts. Badges stay on the paler tints in rulebookGradeTone. */
export const HEALTH_GRADE_COLOR: Record<HealthGrade, string> = {
  critical: '#A35D58',
  moderate: '#A6854A',
  low: '#5C7394',
  pass: '#4E8A66',
  not_assessed: '#C4BFB6',
}

export const HEALTH_GRADE_LABEL: Record<Exclude<HealthGrade, 'not_assessed'>, 'Critical' | 'Moderate' | 'Low' | 'Pass'> = {
  critical: 'Critical',
  moderate: 'Moderate',
  low: 'Low',
  pass: 'Pass',
}

const GRADE_RANK: HealthGrade[] = ['critical', 'moderate', 'low', 'pass']

export function normalizeHealthSeverity(value?: string | null): HealthSeverity {
  const normalized = String(value || '').trim().toLowerCase().replace(/[\s_-]+/g, '')
  if (!normalized) return 'not_assessed'
  if (CRITICAL.includes(normalized)) return 'critical'
  // Score bands still collapse Moderate into warning and Low into healthy.
  // Charts and labels use healthGrade, which keeps the four grades apart.
  if (WARNING.includes(normalized)) return 'warning'
  if (HEALTHY.includes(normalized)) return 'healthy'
  return 'not_assessed'
}

export function healthGrade(value?: string | null): HealthGrade {
  const key = String(value ?? '').trim().toLowerCase().replace(/[\s_-]+/g, '')
  if (!key) return 'not_assessed'
  if (CRITICAL.includes(key)) return 'critical'
  if (['moderate', 'warning', 'warn', 'degraded', 'high'].includes(key)) return 'moderate'
  if (key === 'low') return 'low'
  if (['pass', 'passed', 'healthy', 'ok', 'success', 'online'].includes(key)) return 'pass'
  return 'not_assessed'
}

/** Prefer a rulebook grade. Legacy warning becomes Moderate and healthy/ok becomes Pass. */
export function healthGradeFrom(status?: string | null, rulebookGrade?: string | null): HealthGrade {
  if (String(rulebookGrade ?? '').trim()) {
    const graded = healthGrade(rulebookGrade)
    if (graded !== 'not_assessed') return graded
  }
  return healthGrade(status)
}

export function healthGradeLabel(value?: string | null, empty: 'Not assessed' | 'No data' = 'Not assessed'): 'Critical' | 'Moderate' | 'Low' | 'Pass' | 'Not assessed' | 'No data' {
  const grade = healthGrade(value)
  if (grade === 'not_assessed') return empty
  return HEALTH_GRADE_LABEL[grade]
}

export function healthGradeLabelFrom(status?: string | null, rulebookGrade?: string | null, empty: 'Not assessed' | 'No data' = 'Not assessed'): 'Critical' | 'Moderate' | 'Low' | 'Pass' | 'Not assessed' | 'No data' {
  const grade = healthGradeFrom(status, rulebookGrade)
  if (grade === 'not_assessed') return empty
  return HEALTH_GRADE_LABEL[grade]
}

export function healthGradeBadgeClass(status?: string | null, rulebookGrade?: string | null): string {
  const grade = healthGradeFrom(status, rulebookGrade)
  if (grade === 'critical') return 'bg-[#F3E4E1] text-[#7A534E]'
  if (grade === 'moderate') return 'bg-[#F4EBD7] text-[#7A6848]'
  if (grade === 'low') return 'bg-[#E4EAF1] text-[#3D5278]'
  if (grade === 'pass') return 'bg-[#E3F0E6] text-[#1F6B45]'
  return 'bg-[#EFEBE4] text-[#57534E]'
}

export function worstHealthGrade(values: Array<string | null | undefined>): HealthGrade {
  const grades = values.map((value) => healthGrade(value))
  for (const grade of GRADE_RANK) {
    if (grades.includes(grade)) return grade
  }
  return 'not_assessed'
}

export function countGradeBuckets(rows: Array<{ status?: string | null; grade?: string | null; scored?: boolean }>): Record<HealthGrade, number> {
  const counts: Record<HealthGrade, number> = { critical: 0, moderate: 0, low: 0, pass: 0, not_assessed: 0 }
  rows.forEach((row) => {
    if (row.scored === false) {
      counts.not_assessed += 1
      return
    }
    counts[healthGradeFrom(row.status, row.grade)] += 1
  })
  return counts
}

export function healthSeverityLabel(value?: string | null): 'Critical' | 'Moderate' | 'Low' | 'Pass' | 'Not assessed' {
  const grade = healthGrade(value)
  if (grade === 'not_assessed') return 'Not assessed'
  return HEALTH_GRADE_LABEL[grade]
}

export function healthSeverityColor(value?: string | null): string {
  const grade = healthGrade(value)
  if (grade === 'not_assessed') return '#6B6560'
  return HEALTH_GRADE_COLOR[grade]
}

export function worstHealthSeverity(values: Array<string | null | undefined>): HealthSeverity {
  const severities = values.map(normalizeHealthSeverity)
  if (severities.includes('critical')) return 'critical'
  if (severities.includes('warning')) return 'warning'
  if (severities.includes('healthy')) return 'healthy'
  return 'not_assessed'
}

export function metricSeverities(parsed: any): string[] {
  const values: string[] = []
  for (const category of Object.values(parsed?.categories || {}) as any[]) {
    if (category?.status) values.push(String(category.status))
    const metrics = category?.metrics
    if (metrics && typeof metrics === 'object' && !Array.isArray(metrics)) {
      for (const metric of Object.values(metrics) as any[]) {
        if (metric?.severity) values.push(String(metric.severity))
      }
    }
  }
  for (const group of parsed?.groups || []) {
    if (group?.severity) values.push(String(group.severity))
    for (const metric of group?.metrics || []) {
      if (metric?.severity) values.push(String(metric.severity))
    }
  }
  return values
}

export type ScoreGates = { low_below?: number | null; warning_below?: number | null; critical_below?: number | null }

/** Pass, Low, Moderate or Critical from a numeric score and the health score gates. */
export function gradeForScore(score: number, gates?: ScoreGates | null): HealthSeverity | 'low' {
  const ordered = [Number(gates?.critical_below ?? 40), Number(gates?.warning_below ?? 70), Number(gates?.low_below ?? 85)].sort((a, b) => a - b)
  const [critical, moderate, low] = ordered
  if (score < critical) return 'critical'
  if (score < moderate) return 'warning'
  if (score < low) return 'low'
  return 'healthy'
}

function severityFromStatus(status: string | null | undefined): HealthSeverity | 'low' {
  const grade = healthGrade(status)
  if (grade === 'low') return 'low'
  if (grade === 'moderate') return 'warning'
  if (grade === 'critical') return 'critical'
  if (grade === 'pass') return 'healthy'
  return normalizeHealthSeverity(status)
}

export function reconcileHeadline(
  score: number | null | undefined,
  status: string | null | undefined,
  _severities: Array<string | null | undefined> = [],
  _options?: { preserveScore?: boolean },
): { score: number | null; severity: HealthSeverity | 'low' } {
  // The stored number stands. Metric grades do not pull it down to a gate.
  const severity = severityFromStatus(status)
  if (score === null || score === undefined || Number.isNaN(Number(score))) {
    return { score: null, severity }
  }
  return { score: Math.round(Number(score)), severity }
}

/** Null when the asset has not been assessed, including a stored score of 0. A real 0% failure stays 0. */
export function displayedHealthScore(score: number | null | undefined, status?: string | null): number | null {
  if (normalizeHealthSeverity(status) === 'not_assessed') return null
  if (score === null || score === undefined || Number.isNaN(Number(score))) return null
  return Math.round(Number(score))
}

const BAND_SCORE: Partial<Record<HealthGrade, number>> = { critical: 39, moderate: 69, low: 84, pass: 100 }

/** Numeric score, or the grade's band when the collector stored a breach without a number. */
export function contributionScore(metric: { score?: unknown; severity?: unknown; status?: unknown; grade?: unknown } | null | undefined): number | null {
  if (!metric || typeof metric !== 'object') return null
  const raw = metric.score
  const numeric = typeof raw === 'number' && !Number.isNaN(raw)
    ? raw
    : typeof raw === 'string' && raw.trim() !== '' && Number.isFinite(Number(raw))
      ? Number(raw)
      : null
  if (numeric !== null) return numeric
  const band = BAND_SCORE[healthGrade(String(metric.severity || metric.status || metric.grade || ''))]
  return band === undefined ? null : band
}

function metricExcluded(dropped: Set<string>, category: string, rawCategory: string, metricKey: string): boolean {
  if (dropped.has(`${category}:${metricKey}`) || dropped.has(`${rawCategory}:${metricKey}`) || dropped.has(metricKey)) return true
  for (const item of dropped) {
    if (item.endsWith(`:${metricKey}`)) return true
  }
  return false
}

/** Live headline after category and per-metric exclusions. Rulebook captures return null. */
export function scoreWithExclusions(
  parsed: { categories?: Record<string, any>; health_checks?: Array<any>; assessment?: { score_model?: string }; overall_score_evaluation?: ScoreGates } | null | undefined,
  excludedCategories: string[] = [],
  excludedMetrics: string[] = [],
): { score: number | null; severity: HealthSeverity | 'low' } | null {
  if (!parsed?.categories || parsed.assessment?.score_model) return null
  const droppedCategories = new Set(excludedCategories)
  const droppedMetrics = new Set(excludedMetrics)
  const scores: number[] = []
  const seen = new Set<string>()
  let saw = false
  for (const [rawKey, category] of Object.entries(parsed.categories)) {
    const key = normalizeCategoryKey(rawKey)
    if (droppedCategories.has(key) || droppedCategories.has(rawKey)) continue
    const metrics = category?.metrics
    if (!metrics || typeof metrics !== 'object' || Array.isArray(metrics)) continue
    for (const [metricKey, metric] of Object.entries(metrics) as [string, any][]) {
      if (INVENTORY_METRICS.has(metricKey)) continue
      if (metricExcluded(droppedMetrics, key, rawKey, metricKey)) continue
      saw = true
      const number = contributionScore(metric)
      if (number === null) continue
      seen.add(`${key}:${metricKey}`)
      scores.push(number)
    }
  }
  for (const check of parsed.health_checks || []) {
    const details = check?.details || {}
    const rawCategory = String(details.category || check?.category || '')
    const key = rawCategory ? normalizeCategoryKey(rawCategory) : ''
    const metricKey = String(details.metric || check?.metric || check?.check_name || '')
    if (key && (droppedCategories.has(key) || droppedCategories.has(rawCategory))) continue
    if (metricKey && (INVENTORY_METRICS.has(metricKey) || metricExcluded(droppedMetrics, key, rawCategory, metricKey))) continue
    const token = key && metricKey ? `${key}:${metricKey}` : ''
    if (token && seen.has(token)) continue
    const number = contributionScore({ score: check?.score, severity: check?.status || check?.severity })
    if (number === null) continue
    saw = true
    if (token) seen.add(token)
    scores.push(number)
  }
  if (!saw || !scores.length) return { score: null, severity: 'not_assessed' }
  const raw = Math.round(Math.min(...scores))
  return { score: raw, severity: gradeForScore(raw, parsed.overall_score_evaluation) }
}

export function preserveRulebookScore(parsed: { assessment?: { score_model?: string } } | null | undefined): boolean {
  return Boolean(parsed?.assessment?.score_model)
}

/**
 * The one percentage shown for an analysis.
 * The number is the stored score. When health score gates are present, the
 * grade is that number compared with the gates. Metric grades do not rewrite either.
 * Ring, headline, asset page, lists, dashboard, analytics, PDF and history all read this value.
 */
export function matchingHealthScore(
  score: number | null | undefined,
  status: string | null | undefined,
  parsed?: { assessment?: { score_model?: string }; overall_score_evaluation?: ScoreGates; categories?: Record<string, unknown>; health_checks?: Array<{ check_name?: string; status?: string; severity?: string; score?: unknown; category?: string; metric?: string; details?: { category?: string; metric?: string } }> } | null,
  _severities?: Array<string | null | undefined>,
): { score: number | null; severity: HealthSeverity | 'low' } {
  const rulebook = preserveRulebookScore(parsed)
  const fromFile = !rulebook ? scoreWithExclusions(parsed, [], []) : null
  const stored = score === null || score === undefined || Number.isNaN(Number(score)) ? null : Math.round(Number(score))
  // The file's own checks win over a headline that exclusions or a missing
  // metric score previously flattened to 100.
  const numeric = fromFile && fromFile.score !== null ? fromFile.score : stored
  const gates = parsed?.overall_score_evaluation
  const hasGates = !rulebook && gates != null && (gates.low_below != null || gates.warning_below != null || gates.critical_below != null)
  const severity = numeric != null && hasGates
    ? gradeForScore(numeric, gates)
    : numeric != null && fromFile && fromFile.score !== null
      ? fromFile.severity
      : severityFromStatus(status)
  return {
    score: displayedHealthScore(numeric, severity === 'low' ? 'healthy' : severity),
    severity,
  }
}

export type RulebookGradeName = 'Pass' | 'Low' | 'Moderate' | 'Critical' | 'Info'

/** Rulebook grades keep their own labels. Low passes the percentage, and it is still labelled Low. */
export function rulebookGradeLabel(value: unknown): RulebookGradeName | null {
  const key = String(value ?? '').trim().toLowerCase()
  if (key === 'pass' || key === 'passed') return 'Pass'
  if (key === 'low') return 'Low'
  if (key === 'moderate') return 'Moderate'
  if (key === 'critical') return 'Critical'
  if (key === 'info') return 'Info'
  return null
}

export function rulebookGradeTone(value: unknown): { label: RulebookGradeName; badge: string; bar: string } | null {
  const label = rulebookGradeLabel(value)
  if (!label) return null
  if (label === 'Critical') return { label, badge: 'bg-[#F3E4E1] text-[#7A534E]', bar: 'bg-[#A35D58]' }
  if (label === 'Moderate') return { label, badge: 'bg-[#F4EBD7] text-[#7A6848]', bar: 'bg-[#A6854A]' }
  if (label === 'Low') return { label, badge: 'bg-[#E4EAF1] text-[#3D5278]', bar: 'bg-[#5C7394]' }
  if (label === 'Info') return { label, badge: 'bg-[#EFEBE4] text-[#57534E]', bar: 'bg-[#C4BFB6]' }
  return { label, badge: 'bg-[#E3F0E6] text-[#1F6B45]', bar: 'bg-[#4E8A66]' }
}

export function estateHealth(scores: Array<number | null | undefined>): { worst: number | null; average: number | null; count: number } {
  const values = scores.filter((score) => score !== null && score !== undefined && Number.isFinite(Number(score))).map(Number)
  if (!values.length) return { worst: null, average: null, count: 0 }
  const average = Math.round((values.reduce((sum, value) => sum + value, 0) / values.length) * 10) / 10
  return { worst: Math.min(...values), average, count: values.length }
}

/** One score per asset per day (the latest file), then the worst of those assets. */
export function worstScoreByDay(histories: Array<Array<{ day: string; score: number; timestamp: string }>>): Array<{ date: string; score: number }> {
  const byDay = new Map<string, number[]>()
  histories.forEach((history) => {
    const latest = new Map<string, { score: number; timestamp: string }>()
    history.forEach((point) => {
      const prev = latest.get(point.day)
      if (!prev || String(point.timestamp) > String(prev.timestamp)) latest.set(point.day, point)
    })
    latest.forEach((point, day) => {
      const list = byDay.get(day) || []
      list.push(Number(point.score))
      byDay.set(day, list)
    })
  })
  return [...byDay.entries()]
    .map(([date, scores]) => ({ date, score: Math.min(...scores) }))
    .sort((a, b) => a.date.localeCompare(b.date))
}

export function healthSeverityTextClass(value?: string | null): string {
  const grade = healthGrade(value)
  if (grade === 'critical') return 'text-red-600'
  if (grade === 'moderate') return 'text-amber-600'
  if (grade === 'low') return 'text-blue-600'
  if (grade === 'pass') return 'text-emerald-600'
  return 'text-slate-500'
}
