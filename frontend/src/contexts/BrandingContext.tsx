import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { apiFetch } from '@/utils/api'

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

function hexToHsl(hex: string): string | null {
  const match = /^#([0-9a-f]{6})$/i.exec(hex || '')
  if (!match) return null
  const num = parseInt(match[1], 16)
  const r = ((num >> 16) & 255) / 255
  const g = ((num >> 8) & 255) / 255
  const b = (num & 255) / 255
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

export function applyBrand(brand: PublicBrand) {
  const root = document.documentElement
  const primary = hexToHsl(brand.primary_color)
  const accent = hexToHsl(brand.accent_color)
  if (primary) root.style.setProperty('--primary', primary)
  if (accent) root.style.setProperty('--accent', accent)
  if (brand.product_name) document.title = brand.product_name
  if (brand.favicon_data_uri) {
    let icon = document.querySelector<HTMLLinkElement>("link[rel='icon']")
    if (!icon) {
      icon = document.createElement('link')
      icon.rel = 'icon'
      document.head.appendChild(icon)
    }
    icon.href = brand.favicon_data_uri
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
