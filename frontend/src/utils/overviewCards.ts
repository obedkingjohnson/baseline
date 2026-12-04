import { healthGrade, healthGradeLabel } from '@/utils/healthSeverity'

export interface OverviewCard {
  id: string
  title: string
  grade: string
  reason: string
}

function plain(value: unknown): string {
  return String(value ?? '').replaceAll(' - ', ', ').replaceAll('-', ', ').replace(/\s+/g, ' ').trim()
}

function statusGrade(value: unknown): string {
  const text = String(value ?? '').trim().toLowerCase()
  if (text === 'critical' || text === 'failed') return 'Critical'
  if (text === 'warning' || text === 'moderate') return 'Moderate'
  if (text === 'low') return 'Low'
  if (text === 'healthy' || text === 'passed' || text === 'pass') return 'Pass'
  if (text === 'info') return 'Info'
  return ''
}

/** Unassessed categories stay off the detail cards. A missing grade is not a Warning. */
function unassessed(value: unknown): boolean {
  const text = String(value ?? '').trim().toLowerCase().replaceAll('_', ' ')
  return text === '' || text === 'not assessed' || text === 'unknown' || text === 'not collected'
}

function tidyReason(value: unknown): string {
  return plain(value)
    .replace(/\bwas reported warning\b/gi, 'is Moderate')
    .replace(/\bwas reported critical\b/gi, 'is Critical')
    .replace(/\bwas reported low\b/gi, 'is Low')
    .replace(/\bwarning threshold\b/gi, 'Moderate threshold')
    .replace(/\bcritical threshold\b/gi, 'Critical threshold')
}

function displayGrade(value: string): string {
  const key = value.trim().toLowerCase()
  if (key === 'warning') return 'Moderate'
  if (key === 'healthy' || key === 'ok' || key === 'passed') return 'Pass'
  return value
}

function metricLine(metric: any): string {
  const name = plain(metric?.name || metric?.metric_name || 'Value').replaceAll('_', ' ')
  const unit = metric?.unit ? ` ${metric.unit}` : ''
  const grade = healthGradeLabel(metric?.severity)
  return `${name} ${metric?.value}${unit}${grade === 'Not assessed' ? '' : ` (${grade})`}`
}

function categoryCards(categories: Record<string, any> | undefined, labels: Record<string, string>): OverviewCard[] {
  if (!categories) return []
  return Object.entries(categories).flatMap(([key, category]) => {
    const status = String(category?.status || 'not_assessed')
    if (unassessed(status)) return []
    const metrics = Array.isArray(category?.metrics) ? category.metrics : []
    const findings = Array.isArray(category?.findings) ? category.findings : []
    const flagged = metrics.filter((item: any) => {
      const grade = healthGrade(item?.severity)
      return grade === 'critical' || grade === 'moderate' || grade === 'low'
    })
    const findingLines = findings.map((item: any) => tidyReason(item?.message || item?.description || '')).filter(Boolean)
    const metricLines = flagged.map((item: any) => tidyReason(metricLine(item))).filter(Boolean)
    const lines = findingLines.length >= flagged.length && findingLines.length ? findingLines : metricLines.length ? metricLines : findingLines
    const fallbackMetric = metrics.find((item: any) => item && item.value !== undefined && item.value !== null && item.value !== '')
    const reason = lines.join(' ') || tidyReason(fallbackMetric ? metricLine(fallbackMetric) : '')
    const explicit = displayGrade(plain(category?.grade))
    const grade = explicit || statusGrade(status)
    if (!grade || unassessed(grade)) return []
    return [{ id: key, title: labels[key] || plain(category?.label) || key.replaceAll('_', ' '), grade, reason }]
  })
}

function findingCards(findings: any[] | undefined): OverviewCard[] {
  if (!Array.isArray(findings)) return []
  return findings.flatMap((finding, index) => {
    const title = plain(finding?.check_name || finding?.title || finding?.check_id || finding?.description)
    const reason = plain(finding?.message || finding?.description || finding?.interpretation)
    if (!title && !reason) return []
    const explicit = displayGrade(plain(finding?.details?.grade || finding?.grade))
    const status = finding?.status || finding?.severity
    if (!explicit && unassessed(status)) return []
    const grade = explicit || statusGrade(status)
    const shownReason = tidyReason(reason)
    if (!grade || unassessed(grade)) return []
    return [{ id: `${title || 'finding'}-${index}`, title: title || 'Check', grade, reason: shownReason }]
  })
}

/** Cards for the expanded health row. Older analyses have no per-check grade. */
export function overviewCards(input: {
  checks?: any[]
  categories?: Record<string, any>
  findings?: any[]
  labels?: Record<string, string>
}): OverviewCard[] {
  const labels = input.labels || {}
  const checks = (input.checks || []).filter((check) => {
    const grade = String(check?.grade || '')
    if (!grade || grade === 'Not collected') return false
    if (check?.collected === false || check?.enabled === false) return false
    return true
  })
  if (checks.length) {
    const rank: Record<string, number> = { Critical: 0, Moderate: 1, Low: 2, Pass: 3, Info: 4 }
    return checks
      .map((check) => ({
        id: String(check.check_id || check.title || check.reason),
        title: `${check.check_id ? `${check.check_id} ` : ''}${plain(check.title)}`.trim(),
        grade: displayGrade(plain(check.grade)),
        reason: tidyReason(check.reason),
      }))
      .sort((a, b) => (rank[a.grade] ?? 9) - (rank[b.grade] ?? 9))
  }
  const fromCategories = categoryCards(input.categories, labels)
  if (fromCategories.length) return fromCategories
  return findingCards(input.findings)
}
