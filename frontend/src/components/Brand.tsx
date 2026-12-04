import type { FC } from 'react'

/** Full Baseline logo. Use variant "dark" on navy backgrounds. */
export const BrandLogo: FC<{ variant?: 'light' | 'dark'; className?: string }> = ({ variant = 'light', className = 'h-8 w-auto' }) => (
  <img src={`/brand/logo-${variant}.svg`} alt="Baseline" className={className} />
)

/** The ring symbol on its own (min 16px). "dark" has a white core for navy backgrounds. */
export const BrandSymbol: FC<{ variant?: 'light' | 'dark'; className?: string; alt?: string }> = ({ variant = 'light', className = 'w-8 h-8', alt = 'Baseline' }) => (
  <img src={`/brand/symbol-${variant}.svg`} alt={alt} className={className} />
)

/** Product name. Organisation branding replaces the default. */
export const BrandWordmark: FC<{ onDark?: boolean; className?: string; name?: string }> = ({ onDark = false, className = 'text-base', name = 'Baseline' }) => (
  <span className={`whitespace-nowrap tracking-tight font-semibold ${className} ${onDark ? 'text-white' : 'text-[#171717]'}`}>{name}</span>
)

/** Full-screen branded loading state. */
export const BrandLoading: FC<{ label?: string }> = ({ label = 'Loading...' }) => (
  <div role="status" aria-live="polite" className="flex flex-col items-center justify-center gap-3 py-24 text-sm text-[#57534E]">
    <BrandSymbol className="w-10 h-10 animate-pulse" alt="" />
    <span>{label}</span>
  </div>
)
