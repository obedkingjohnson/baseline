/**
 * Turn a /upload/{id}/preview body into the string shown in the View modal.
 *
 * Archive and raw JSON responses are pretty-printed. Raw command output is
 * returned unchanged so newlines and spacing stay as they were captured.
 * A body with no format field is the previous archive response (the JSON
 * object itself) and is pretty-printed the same way.
 */
export function presentUploadPreview(payload: unknown): string {
  if (isPreviewEnvelope(payload)) {
    if (payload.format === 'text') {
      return typeof payload.content === 'string' ? payload.content : String(payload.content ?? '')
    }
    const content = payload.content
    return typeof content === 'string' ? content : JSON.stringify(content, null, 2)
  }
  return JSON.stringify(payload, null, 2)
}

function isPreviewEnvelope(payload: unknown): payload is { format: 'json' | 'text'; content: unknown } {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) return false
  const format = (payload as { format?: unknown }).format
  return (format === 'json' || format === 'text') && 'content' in (payload as object)
}
