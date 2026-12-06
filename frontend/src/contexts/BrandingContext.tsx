import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { apiFetch } from '@/utils/api'
import { documentColorScheme, ENABLE_DARK_MODE } from '@/theme'

export interface PublicBrand {
  product_name: string
  login_title: string
  login_text: string
  primary_color: string
  accent_color: string
  logo_light_data_uri?: string | null
  logo_dark_data_uri?: string | null
  favicon_data_uri?: string | null
}

const fallback: PublicBrand = {
  product_name: 'Baseline',
  login_title: 'Welcome back',
  login_text: 'Sign in to your account',
  primary_color: '#171717',
  accent_color: '#1F2937',
}

const BrandingContext = createContext<PublicBrand>(fallback)

function parseHex(hex: string): [number, number, number] | null {
  const match = /^#([0-9a-f]{6})$/i.exec((hex || '').trim())
  if (!match) return null
  const num = parseInt(match[1], 16)
  return [(num >> 16) & 255, (num >> 8) & 255, num & 255]
}

function channelLuminance(value: number): number {
  const s = value / 255
  return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
}

/** WCAG relative luminance for a #rrggbb colour. */
export function relativeLuminance(hex: string): number | null {
  const rgb = parseHex(hex)
  if (!rgb) return null
  return 0.2126 * channelLuminance(rgb[0]) + 0.7152 * channelLuminance(rgb[1]) + 0.0722 * channelLuminance(rgb[2])
}

/** Contrast ratio of two #rrggbb colours. 1 is no contrast. */
export function contrastRatio(foreground: string, background: string): number | null {
  const fg = relativeLuminance(foreground)
  const bg = relativeLuminance(background)
  if (fg === null || bg === null) return null
  const lighter = Math.max(fg, bg)
  const darker = Math.min(fg, bg)
  return (lighter + 0.05) / (darker + 0.05)
}

/**
 * Black or white, whichever is more readable on `background`.
 * Either choice meets WCAG AA for normal text. Dark and light brand
 * colours clear 7:1. A mid grey gets the higher of the two.
 */
export function readableOn(background: string): '#000000' | '#FFFFFF' | null {
  const white = contrastRatio('#FFFFFF', background)
  const black = contrastRatio('#000000', background)
  if (white === null || black === null) return null
  return white >= black ? '#FFFFFF' : '#000000'
}

function foregroundHsl(background: string): string | null {
  const ink = readableOn(background)
  if (!ink) return null
  return ink === '#FFFFFF' ? '0 0% 100%' : '0 0% 0%'
}

function hexToHsl(hex: string): string | null {
  const rgb = parseHex(hex)
  if (!rgb) return null
  const r = rgb[0] / 255
  const g = rgb[1] / 255
  const b = rgb[2] / 255
  const max = Math.max(r, g, b)
  const min = Math.min(r, g, b)
  const l = (max + min) / 2
  const d = max - min
  let h = 0
  let s = 0
  if (d !== 0) {
    s = d / (1 - Math.abs(2 * l - 1))
    switch (max) {
      case r: h = ((g - b) / d) % 6; break
      case g: h = (b - r) / d + 2; break
      default: h = (r - g) / d + 4
    }
    h = Math.round(h * 60)
    if (h < 0) h += 360
  }
  return `${h} ${Math.round(s * 100)}% ${Math.round(l * 100)}%`
}

function systemIsDark(): boolean {
  try {
    return window.matchMedia('(prefers-color-scheme: dark)').matches
  } catch {
    return false
  }
}

/** Keep the document light. ENABLE_DARK_MODE is the only way back to dark. */
export function lockLightTheme() {
  const root = document.documentElement
  // The old .dark class only recolored a few tokens. Never apply it.
  // A saved theme is not read. Dark CSS needs data-theme="dark", set only when the flag is on.
  root.classList.remove('dark')
  const scheme = documentColorScheme(ENABLE_DARK_MODE, systemIsDark())
  if (scheme === 'dark') root.setAttribute('data-theme', 'dark')
  else root.removeAttribute('data-theme')
  root.style.colorScheme = scheme
}

export function applyBrand(brand: PublicBrand) {
  lockLightTheme()
  const root = document.documentElement
  const primary = hexToHsl(brand.primary_color)
  const accent = hexToHsl(brand.accent_color)
  const primaryFg = foregroundHsl(brand.primary_color)
  const accentFg = foregroundHsl(brand.accent_color)
  if (primary) root.style.setProperty('--primary', primary)
  if (primaryFg) root.style.setProperty('--primary-foreground', primaryFg)
  if (accent) root.style.setProperty('--accent', accent)
  if (accentFg) root.style.setProperty('--accent-foreground', accentFg)
  if (brand.product_name) document.title = brand.product_name
  if (brand.favicon_data_uri) {
    const icons = [...document.querySelectorAll<HTMLLinkElement>("link[rel='icon']")]
    if (icons.length === 0) {
      const icon = document.createElement('link')
      icon.rel = 'icon'
      document.head.appendChild(icon)
      icons.push(icon)
    }
    for (const icon of icons) {
      icon.href = brand.favicon_data_uri
      icon.removeAttribute('type')
      icon.removeAttribute('sizes')
    }
  }
}

export function BrandingProvider({ children, authenticated }: { children: ReactNode; authenticated: boolean }) {
  const [brand, setBrand] = useState<PublicBrand>(fallback)
  useEffect(() => {
    const path = authenticated ? '/api/v1/settings/workspace' : '/api/v1/settings/workspace/public'
    apiFetch(path).then((data) => {
      const next = { ...fallback, ...data }
      setBrand(next)
      applyBrand(next)
    }).catch(() => applyBrand(fallback))
  }, [authenticated])
  return <BrandingContext.Provider value={brand}>{children}</BrandingContext.Provider>
}

export function useBranding() {
  return useContext(BrandingContext)
}
