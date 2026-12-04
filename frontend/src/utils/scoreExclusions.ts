export type InclusionState = 'on' | 'some' | 'off'

export function categoryInclusion(
  metricKeys: readonly string[],
  categoryExcluded: boolean,
  excludedChecks: readonly string[],
  categoryKey: string,
): InclusionState {
  const excludedHere = metricKeys.filter((metric) => excludedChecks.includes(`${categoryKey}:${metric}`))
  if (categoryExcluded || (metricKeys.length > 0 && excludedHere.length === metricKeys.length)) return 'off'
  if (excludedHere.length > 0) return 'some'
  return 'on'
}

export function groupInclusion(states: readonly InclusionState[]): InclusionState {
  if (!states.length || states.every((state) => state === 'off')) return 'off'
  if (states.every((state) => state === 'on')) return 'on'
  return 'some'
}

type CaptureAnalysis = {
  raw_sections?: { collection?: string } | null
  parsed_metrics?: {
    archive_contents?: string
    categories?: unknown
    assessment?: { input_kind?: string; score_model?: string }
  } | null
  parser_used?: string | null
} | null | undefined

/** A JSON collector archive is not a raw capture, even when the file is a .tar.gz. */
export function analysisHasRawCapture(analysis: CaptureAnalysis, filename = ''): boolean {
  const metrics = analysis?.parsed_metrics || {}
  if (metrics.archive_contents === 'json_only') return false
  const parser = String(analysis?.parser_used || '')
  if (parser.startsWith('json_schema')) return false
  if (metrics.categories && !metrics.assessment?.score_model) return false
  const collection = String(analysis?.raw_sections?.collection || '')
  if (collection.includes('##### [')) return true
  if (metrics.assessment?.input_kind === 'raw_command_output') return true
  const name = filename.toLowerCase()
  const archive = name.endsWith('.tar.gz') || name.endsWith('.tgz') || name.endsWith('.tar') || name.endsWith('.zip')
  if (!analysis && archive) return true
  return false
}
