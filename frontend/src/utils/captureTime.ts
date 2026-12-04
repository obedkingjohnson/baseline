/** Collection time from a capture. Rejects a misread epoch (1972) and falls back. */

const EARLIEST_YEAR = 1990

export function plausibleCaptureDate(value?: string | number | null): Date | null {
  if (value === null || value === undefined || value === '') return null
  const raw = String(value).trim()
  let date: Date
  if (/^\d+(\.\d+)?$/.test(raw)) {
    const number = Number(raw)
    date = new Date(number >= 100_000_000_000 ? number : number * 1000)
  } else {
    date = new Date(raw)
  }
  if (Number.isNaN(date.getTime())) return null
  const year = date.getUTCFullYear()
  if (year < EARLIEST_YEAR || year > new Date().getUTCFullYear() + 1) return null
  return date
}

/** "27 Nov 2026, 08:17". Falls back when the capture time cannot be trusted. */
export function formatCaptureStamp(value?: string | number | null, fallback?: string | number | null): string | null {
  const date = plausibleCaptureDate(value) || plausibleCaptureDate(fallback)
  if (!date) return null
  return date.toLocaleString('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
    timeZone: 'UTC',
  })
}
