import { normalizeCategoryKey } from '@/config/healthCatalog'
import { healthGrade, healthGradeLabel } from '@/utils/healthSeverity'

export interface PerformanceAssessment {
  severity: string
  scored: boolean
}

interface CheckLike {
  category?: unknown
  metric?: unknown
  check_name?: unknown
  type?: unknown
  status?: unknown
  severity?: unknown
  grade?: unknown
  message?: unknown
  details?: {
    category?: unknown
    metric?: unknown
    grade?: unknown
    check_name?: unknown
  } | null
}

const GENERIC_TOKENS = new Set([
  'finding',
  'metric',
  'metric_threshold_breach',
  'overall',
  'overall_health_score',
  'note',
  'info',
  'informational',
  'information',
  'warning',
  'critical',
  'moderate',
  'healthy',
  'pass',
  'passed',
  'low',
  'high',
  'unknown',
  'not_assessed',
  'not_collected',
])

/** Collapse collector labels so `load_average_1m` and `Load Average 1m` compare equal. */
export function metricToken(value: unknown): string {
  return String(value ?? '')
    .trim()
    .toLowerCase()
    .replace(/[_-]+/g, ' ')
    .replace(/[^a-z0-9.]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/ /g, '_')
}

function metricLabel(metricKey: string): string {
  return metricToken(metricKey).replace(/_/g, ' ')
}

function isInformational(value: unknown): boolean {
  const token = metricToken(value)
  return token === 'info' || token === 'informational' || token === 'information'
}

function isRealGrade(value: unknown): boolean {
  const text = String(value ?? '').trim()
  if (!text || isInformational(text)) return false
  return healthGrade(text) !== 'not_assessed'
}

function firstRealGrade(values: unknown[]): string | null {
  for (const value of values) {
    if (isRealGrade(value)) return String(value).trim()
  }
  return null
}

function reportedGrade(message: unknown): string | null {
  const match = String(message ?? '').toLowerCase().match(/\bwas reported (critical|moderate|warning|low|healthy|pass)\b/)
  return match ? match[1] : null
}

function categoryOk(check: CheckLike, categoryKey: string): boolean {
  const details = check?.details && typeof check.details === 'object' ? check.details : {}
  const raw = details.category || check?.category
  if (raw == null || String(raw).trim() === '') return true
  const canon = normalizeCategoryKey(String(raw))
  return canon === categoryKey || metricToken(raw) === metricToken(categoryKey)
}

function identities(check: CheckLike): string[] {
  const details = check?.details && typeof check.details === 'object' ? check.details : {}
  return [details.metric, check?.metric, check?.check_name, check?.type, details.check_name]
    .map(metricToken)
    .filter((token) => token && !GENERIC_TOKENS.has(token))
}

function messageHits(check: CheckLike, metricKey: string): boolean {
  const label = metricLabel(metricKey)
  const message = metricLabel(String(check?.message ?? '').replace(/[_-]+/g, ' '))
  if (!label || !message) return false
  return message === label
    || message.startsWith(`${label} `)
    || message.startsWith(`${label},`)
    || message.startsWith(`${label}:`)
    || message.startsWith(`${label}.`)
}

function adopt(check: CheckLike): PerformanceAssessment | null {
  const details = check?.details && typeof check.details === 'object' ? check.details : {}
  const values = [details.grade, check?.grade, check?.status, check?.severity, reportedGrade(check?.message)]
  const real = firstRealGrade(values)
  if (real) return { severity: real, scored: true }
  if (values.some(isInformational)) return { severity: 'informational', scored: false }
  return null
}

function matchingChecks(checks: readonly CheckLike[], categoryKey: string, metricKey: string): CheckLike[] {
  const wanted = metricToken(metricKey)
  const exact: CheckLike[] = []
  const byMessage: CheckLike[] = []
  for (const check of checks) {
    if (!check || typeof check !== 'object') continue
    if (!categoryOk(check, categoryKey)) continue
    if (wanted && identities(check).includes(wanted)) exact.push(check)
    else if (messageHits(check, metricKey)) byMessage.push(check)
  }
  return [...exact, ...byMessage]
}

/**
 * Badge for one Performance-tab metric.
 *
 * A stored `not_assessed` severity must not hide a real grade on the metric
 * (`grade` / `status`) or on the health check that graded it. `load_average_1m`
 * is not a prefix of `load_average_15m`: matching is exact, or the check
 * message starts with the full metric label.
 */
export function resolvePerformanceSeverity(
  metric: { severity?: unknown; grade?: unknown; status?: unknown; [key: string]: unknown } | null | undefined,
  checks: readonly CheckLike[] = [],
  categoryKey = '',
  metricKey = '',
): PerformanceAssessment {
  const own = [metric?.grade, metric?.status, metric?.severity]
  const real = firstRealGrade(own)
  if (real) return { severity: real, scored: true }
  if (own.some(isInformational)) return { severity: 'informational', scored: false }
  let informational: PerformanceAssessment | null = null
  for (const check of matchingChecks(checks, categoryKey, metricKey)) {
    const adopted = adopt(check)
    if (!adopted) continue
    if (adopted.scored) return adopted
    informational = informational || adopted
  }
  if (informational) return informational
  return { severity: 'not_assessed', scored: false }
}

export function asMetricRecord(raw: unknown): Record<string, unknown> {
  if (raw && typeof raw === 'object' && !Array.isArray(raw)) return raw as Record<string, unknown>
  return { value: raw }
}

/** Metric keys that can be ticked in or out of the health score. */
export function scoreableMetricKeys(
  metrics: Record<string, unknown> | null | undefined,
  checks: readonly CheckLike[],
  categoryKey: string,
): string[] {
  if (!metrics || typeof metrics !== 'object') return []
  return Object.entries(metrics).flatMap(([key, raw]) => {
    const assessment = resolvePerformanceSeverity(asMetricRecord(raw), checks, categoryKey, key)
    return assessment.scored ? [key] : []
  })
}

export function performanceStatusLabel(severity: string): string {
  if (isInformational(severity)) return 'Informational'
  return healthGradeLabel(severity)
}

/** Health checks plus category findings, so a grade survives either place it was stored. */
export function collectPerformanceChecks(parsed: {
  health_checks?: unknown
  categories?: Record<string, { findings?: unknown }>
} | null | undefined, extra?: unknown, mergedCategories?: Record<string, { findings?: unknown }> | null): CheckLike[] {
  const checks: CheckLike[] = []
  const add = (item: unknown, categoryKey?: string) => {
    if (!item || typeof item !== 'object') return
    const check = item as CheckLike
    if (categoryKey && check.category == null && !check.details?.category) {
      checks.push({ ...check, category: categoryKey })
      return
    }
    checks.push(check)
  }
  for (const list of [extra, parsed?.health_checks]) {
    if (Array.isArray(list)) list.forEach((item) => add(item))
  }
  for (const source of [parsed?.categories, mergedCategories]) {
    if (!source || typeof source !== 'object') continue
    for (const [key, category] of Object.entries(source)) {
      const findings = category?.findings
      if (Array.isArray(findings)) findings.forEach((item) => add(item, key))
    }
  }
  return checks
}

/**
 * Text that reads as a sentence, not a figure: an error log line such as
 * "192AC071 TEMP operator: ERROR LOGGING TURNED OFF". Numbers and short tokens
 * ("fail_over", "inoperative", "7200-05-11-2546") keep the large value type.
 */
export function isLongMetricText(value: unknown): boolean {
  if (value === null || value === undefined) return false
  if (typeof value === 'number' || typeof value === 'boolean') return false
  const text = String(value).trim()
  if (!text || Number.isFinite(Number(text))) return false
  return text.length > 18
}
