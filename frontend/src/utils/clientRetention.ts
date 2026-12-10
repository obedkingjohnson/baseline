// Client data retention: a deactivated client is deleted for good once its
// purge_after date passes (60 days by default, set on the server).

const DAY_MS = 24 * 60 * 60 * 1000

export const DEFAULT_RETENTION_DAYS = 60

/** Whole days left before the client's data is deleted (0 once due). */
export function daysUntilPurge(purgeAfter: string | null | undefined, now: Date = new Date()): number | null {
  if (!purgeAfter) return null
  const at = new Date(purgeAfter).getTime()
  if (Number.isNaN(at)) return null
  return Math.max(0, Math.ceil((at - now.getTime()) / DAY_MS))
}

/** Short pill text, for example "Deletes in 12 days". */
export function purgeCountdownLabel(purgeAfter: string | null | undefined, now: Date = new Date()): string {
  const days = daysUntilPurge(purgeAfter, now)
  if (days === null) return 'Deactivated'
  if (days === 0) return 'Deletes today'
  return `Deletes in ${days} ${days === 1 ? 'day' : 'days'}`
}

/** Long date, for example "8 February 2027". */
export function formatPurgeDate(value: string | Date | null | undefined): string {
  if (!value) return ''
  const date = value instanceof Date ? value : new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })
}

/** The date a client deactivated now would be deleted. */
export function purgeDateFromNow(retentionDays: number = DEFAULT_RETENTION_DAYS, now: Date = new Date()): Date {
  return new Date(now.getTime() + retentionDays * DAY_MS)
}
