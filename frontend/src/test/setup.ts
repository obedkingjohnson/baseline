// Node 22+ ships its own (file-backed, often disabled) localStorage global,
// which shadows jsdom's. Give every test a clean in-memory Storage.
class MemoryStorage implements Storage {
  private m = new Map<string, string>()
  get length() { return this.m.size }
  clear() { this.m.clear() }
  getItem(k: string) { return this.m.has(k) ? (this.m.get(k) as string) : null }
  key(i: number) { return Array.from(this.m.keys())[i] ?? null }
  removeItem(k: string) { this.m.delete(k) }
  setItem(k: string, v: string) { this.m.set(k, String(v)) }
}
for (const name of ['localStorage', 'sessionStorage'] as const) {
  Object.defineProperty(globalThis, name, { value: new MemoryStorage(), configurable: true, writable: true })
  if (typeof window !== 'undefined') {
    Object.defineProperty(window, name, { value: (globalThis as any)[name], configurable: true, writable: true })
  }
}

// jsdom has no IntersectionObserver; report every element as visible at once.
if (typeof (globalThis as any).IntersectionObserver === 'undefined') {
  class IO {
    cb: (entries: any[]) => void
    constructor(cb: (entries: any[]) => void) { this.cb = cb }
    observe(el: Element) { this.cb([{ isIntersecting: true, target: el, intersectionRatio: 1 }]) }
    unobserve() {}
    disconnect() {}
    takeRecords() { return [] }
  }
  ;(globalThis as any).IntersectionObserver = IO
}

// jsdom has no ResizeObserver (used by charts) or matchMedia.
if (typeof (globalThis as any).ResizeObserver === 'undefined') {
  ;(globalThis as any).ResizeObserver = class { observe() {} unobserve() {} disconnect() {} }
}
if (typeof window !== 'undefined' && !window.matchMedia) {
  window.matchMedia = ((q: string) => ({
    matches: false, media: q, onchange: null, addListener() {}, removeListener() {},
    addEventListener() {}, removeEventListener() {}, dispatchEvent() { return false },
  })) as any
}
if (typeof window !== 'undefined') window.scrollTo = (() => {}) as any

// Radix Select uses Pointer Capture and scrollIntoView, which jsdom lacks.
if (typeof Element !== 'undefined') {
  const proto = Element.prototype as any
  if (!proto.hasPointerCapture) proto.hasPointerCapture = () => false
  if (!proto.setPointerCapture) proto.setPointerCapture = () => {}
  if (!proto.releasePointerCapture) proto.releasePointerCapture = () => {}
  if (!proto.scrollIntoView) proto.scrollIntoView = () => {}
}
