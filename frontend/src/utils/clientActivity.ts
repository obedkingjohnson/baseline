export type ActivityKind = 'client' | 'business_unit' | 'system_group' | 'asset'

export interface ActivityEvent {
  id: string
  kind: ActivityKind
  verb: string
  entityName: string
  entityHref?: string
  detail?: string
  actor: string
  timestamp: string
}

interface NamedRecord {
  id: string
  name?: string
  hostname?: string
  created_at?: string
  updated_at?: string
}

interface AnalysisRow {
  id: string
  assetId?: string
  hostname: string
  detail?: string
  timestamp?: string
  actor?: string
}

export interface ActivitySource {
  clientId: string
  clientName: string
  createdAt?: string
  businessUnits: NamedRecord[]
  systemGroups: NamedRecord[]
  assets: NamedRecord[]
  analysis: AnalysisRow[]
  auditLogs: any[]
}

const CLIENT_RESOURCES = new Set(['client', 'business_unit', 'system_group', 'asset', 'diagnostic_upload', 'asset_analysis'])
const PLACEHOLDER_ACTORS = new Set(['system', 'client administration', 'asset management', 'analysis engine'])

function detailsOf(log: any): Record<string, any> {
  if (log?.details && typeof log.details === 'object') return log.details
  if (typeof log?.details === 'string') {
    try { return JSON.parse(log.details) } catch { return {} }
  }
  return {}
}

function belongsToClient(log: any, clientId: string, clientName: string): boolean {
  const details = detailsOf(log)
  const haystack = `${log?.tenant_id || ''} ${log?.resource_id || ''} ${details.client_id || ''} ${details.client_name || ''} ${JSON.stringify(details)}`.toLowerCase()
  return haystack.includes(clientId.toLowerCase()) || haystack.includes(clientName.toLowerCase())
}

function kindOf(resourceType: string): ActivityKind {
  if (resourceType === 'business_unit') return 'business_unit'
  if (resourceType === 'system_group') return 'system_group'
  if (resourceType === 'client') return 'client'
  return 'asset'
}

function verbFor(action: string, resourceType: string): string {
  if (resourceType === 'asset_analysis') return 'recorded analysis on'
  if (resourceType === 'diagnostic_upload') return action === 'delete' ? 'removed a capture for' : 'uploaded a capture for'
  if (action === 'delete') return 'deleted'
  if (action === 'update') return 'updated'
  if (resourceType === 'asset') return 'registered'
  return 'created'
}

function changeDetail(details: Record<string, any>, action: string): string | undefined {
  if (action !== 'update' || !details.changes || typeof details.changes !== 'object') return undefined
  const fields = Object.keys(details.changes).filter((key) => details.changes[key] !== undefined)
  if (!fields.length) return undefined
  return fields.map((key) => key.replaceAll('_', ' ')).join(', ')
}

function hrefFor(kind: ActivityKind, clientId: string, resourceId?: string): string | undefined {
  if (kind === 'asset' && resourceId) return `/assets/${resourceId}`
  if (kind === 'client') return `/clients/${clientId}`
  return `/clients/${clientId}`
}

function fromAudit(log: any, clientId: string, clientName: string): ActivityEvent | null {
  const resourceType = String(log?.resource_type || '').toLowerCase()
  const action = String(log?.action || '').toLowerCase()
  if (!CLIENT_RESOURCES.has(resourceType)) return null
  if (!['create', 'update', 'delete'].includes(action)) return null
  if (!belongsToClient(log, clientId, clientName)) return null
  const details = detailsOf(log)
  const name = String(details.client_name || details.name || details.hostname || details.filename || clientName)
  const kind = kindOf(resourceType)
  const timestamp = log.created_at || log.timestamp
  if (!timestamp) return null
  return {
    id: `audit-${log.id}`,
    kind,
    verb: verbFor(action, resourceType),
    entityName: name,
    entityHref: hrefFor(kind, clientId, resourceType === 'asset' || resourceType === 'asset_analysis' ? String(log.resource_id || details.asset_id || '') : undefined),
    detail: changeDetail(details, action),
    actor: log.user_email || log.actor_email || 'System',
    timestamp,
  }
}

function domainEvent(id: string, kind: ActivityKind, verb: string, name: string, timestamp: string | undefined, clientId: string, resourceId: string): ActivityEvent | null {
  if (!timestamp) return null
  return {
    id,
    kind,
    verb,
    entityName: name,
    entityHref: hrefFor(kind, clientId, kind === 'asset' ? resourceId : undefined),
    actor: 'System',
    timestamp,
  }
}

function isPlaceholder(actor: string): boolean {
  return PLACEHOLDER_ACTORS.has(actor.trim().toLowerCase())
}

function sameMoment(a: string, b: string): boolean {
  const left = new Date(a).getTime()
  const right = new Date(b).getTime()
  if (Number.isNaN(left) || Number.isNaN(right)) return false
  return Math.abs(left - right) < 5 * 60 * 1000
}

/** One row per real change. A synthetic System row is dropped when the same change was already audited. */
export function buildClientActivity(source: ActivitySource): ActivityEvent[] {
  const auditEvents = source.auditLogs
    .map((log) => fromAudit(log, source.clientId, source.clientName))
    .filter((event): event is ActivityEvent => Boolean(event))

  const auditedIds = new Set(source.auditLogs.map((log) => String(log?.resource_id || '')))
  const hasClientCreate = auditEvents.some((event) => event.kind === 'client' && event.verb === 'created')

  const synthetic: ActivityEvent[] = []
  if (!hasClientCreate) {
    const created = domainEvent('client-created', 'client', 'created', source.clientName, source.createdAt, source.clientId, source.clientId)
    if (created) synthetic.push(created)
  }

  const fallback: ActivityEvent[] = []
  source.businessUnits.forEach((unit) => {
    if (auditedIds.has(unit.id)) return
    const created = domainEvent(`bu-created-${unit.id}`, 'business_unit', 'created', unit.name || 'Business unit', unit.created_at, source.clientId, unit.id)
    if (created) fallback.push(created)
    if (unit.updated_at && unit.created_at && new Date(unit.updated_at).getTime() - new Date(unit.created_at).getTime() > 1000) {
      const updated = domainEvent(`bu-updated-${unit.id}`, 'business_unit', 'updated', unit.name || 'Business unit', unit.updated_at, source.clientId, unit.id)
      if (updated) fallback.push(updated)
    }
  })
  source.systemGroups.forEach((group) => {
    if (auditedIds.has(group.id)) return
    const created = domainEvent(`sg-created-${group.id}`, 'system_group', 'created', group.name || 'System group', group.created_at, source.clientId, group.id)
    if (created) fallback.push(created)
    if (group.updated_at && group.created_at && new Date(group.updated_at).getTime() - new Date(group.created_at).getTime() > 1000) {
      const updated = domainEvent(`sg-updated-${group.id}`, 'system_group', 'updated', group.name || 'System group', group.updated_at, source.clientId, group.id)
      if (updated) fallback.push(updated)
    }
  })
  source.assets.forEach((asset) => {
    if (auditedIds.has(asset.id)) return
    const created = domainEvent(`asset-created-${asset.id}`, 'asset', 'registered', asset.hostname || 'Asset', asset.created_at, source.clientId, asset.id)
    if (created) fallback.push(created)
    if (asset.updated_at && asset.created_at && new Date(asset.updated_at).getTime() - new Date(asset.created_at).getTime() > 1000) {
      const updated = domainEvent(`asset-updated-${asset.id}`, 'asset', 'updated', asset.hostname || 'Asset', asset.updated_at, source.clientId, asset.id)
      if (updated) fallback.push(updated)
    }
  })

  const analysis: ActivityEvent[] = source.analysis.filter((row) => row.timestamp).map((row) => ({
    id: row.id,
    kind: 'asset' as const,
    verb: 'recorded analysis on',
    entityName: row.hostname,
    entityHref: row.assetId ? `/assets/${row.assetId}` : undefined,
    detail: row.detail,
    actor: row.actor || 'System',
    timestamp: row.timestamp as string,
  }))

  const merged = [...auditEvents, ...synthetic, ...fallback, ...analysis]
  const kept: ActivityEvent[] = []
  merged
    .sort((a, b) => new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime())
    .forEach((event) => {
      const duplicate = kept.find((existing) =>
        existing.kind === event.kind
        && existing.verb === event.verb
        && existing.entityName.trim().toLowerCase() === event.entityName.trim().toLowerCase()
        && sameMoment(existing.timestamp, event.timestamp),
      )
      if (!duplicate) {
        kept.push(event)
        return
      }
      if (isPlaceholder(duplicate.actor) && !isPlaceholder(event.actor)) {
        const index = kept.indexOf(duplicate)
        kept[index] = event
      }
    })

  return kept.sort((a, b) => new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime())
}

export function actorInitials(actor: string): string {
  const value = actor.trim()
  if (!value) return ''
  const source = value.includes('@') ? value.split('@')[0] : value
  const parts = source.split(/[._\s-]+/).filter(Boolean)
  if (parts.length >= 2) return `${parts[0][0]}${parts[1][0]}`.toUpperCase()
  return source.slice(0, 2).toUpperCase()
}

export function groupActivityByDay(events: ActivityEvent[], now = new Date()): { label: string; events: ActivityEvent[] }[] {
  const startOf = (date: Date) => new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime()
  const today = startOf(now)
  const yesterday = today - 86400000
  const groups: { label: string; events: ActivityEvent[] }[] = []
  events.forEach((event) => {
    const when = new Date(event.timestamp)
    const day = startOf(when)
    const label = day === today
      ? 'Today'
      : day === yesterday
        ? 'Yesterday'
        : when.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
    const current = groups[groups.length - 1]
    if (current && current.label === label) current.events.push(event)
    else groups.push({ label, events: [event] })
  })
  return groups
}

export function activityTime(timestamp: string): string {
  const when = new Date(timestamp)
  if (Number.isNaN(when.getTime())) return ''
  return when.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })
}
