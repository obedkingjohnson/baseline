import { describe, expect, it } from 'vitest'
import { applyBrand, contrastRatio, lockLightTheme, readableOn, type PublicBrand } from '@/contexts/BrandingContext'
import { documentColorScheme, ENABLE_DARK_MODE } from '@/theme'

const brand = (primary: string, accent: string): PublicBrand => ({
  product_name: 'Baseline',
  login_title: 'Welcome back',
  login_text: 'Sign in',
  primary_color: primary,
  accent_color: accent,
})

describe('brand contrast', () => {
  it('picks white on dark ink and black on a light brand colour', () => {
    expect(readableOn('#171717')).toBe('#FFFFFF')
    expect(readableOn('#1C1917')).toBe('#FFFFFF')
    expect(readableOn('#F5F5F4')).toBe('#000000')
    expect(readableOn('#FDE68A')).toBe('#000000')
    expect(readableOn('nope')).toBeNull()
    expect(contrastRatio('#FFFFFF', 'nope')).toBeNull()
  })

  it('meets AA on a mid grey and 7:1 on the default ink and a light brand', () => {
    const mid = readableOn('#767676')
    expect(mid).toBeTruthy()
    expect(contrastRatio(mid!, '#767676')!).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio('#FFFFFF', '#171717')!).toBeGreaterThanOrEqual(7)
    expect(contrastRatio('#000000', '#F5F5F4')!).toBeGreaterThanOrEqual(7)
  })

  it('writes a readable foreground and keeps the document in the light theme', () => {
    document.documentElement.classList.add('dark')
    applyBrand(brand('#172554', '#FDE68A'))
    const root = document.documentElement
    expect(root.classList.contains('dark')).toBe(false)
    expect(root.style.colorScheme).toBe('light')
    expect(root.style.getPropertyValue('--primary-foreground').trim()).toBe('0 0% 100%')
    expect(root.style.getPropertyValue('--accent-foreground').trim()).toBe('0 0% 0%')
    expect(root.style.getPropertyValue('--primary')).toContain('%')

    applyBrand(brand('bad', '#1D4ED8'))
    expect(root.style.getPropertyValue('--accent-foreground').trim()).toBe('0 0% 100%')

    lockLightTheme()
    root.classList.add('dark')
    root.setAttribute('data-theme', 'dark')
    localStorage.setItem('theme', 'dark')
    const previousMatch = window.matchMedia
    window.matchMedia = ((q: string) => ({
      matches: q.includes('dark'), media: q, onchange: null, addListener() {}, removeListener() {},
      addEventListener() {}, removeEventListener() {}, dispatchEvent() { return false },
    })) as typeof window.matchMedia
    lockLightTheme()
    window.matchMedia = previousMatch
    expect(ENABLE_DARK_MODE).toBe(false)
    expect(root.classList.contains('dark')).toBe(false)
    expect(root.getAttribute('data-theme')).toBeNull()
    expect(root.style.colorScheme).toBe('light')
    expect(localStorage.getItem('theme')).toBe('dark')
    expect(documentColorScheme(false, true)).toBe('light')
    expect(documentColorScheme(true, true)).toBe('dark')
    expect(documentColorScheme(true, false)).toBe('light')
  })
})
