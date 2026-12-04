import type { FC } from 'react'

/** Default lockup: the Baseline symbol, then the word in Plus Jakarta Sans. */
export const BrandLogo: FC<{ variant?: 'light' | 'dark'; className?: string; name?: string }> = ({ variant = 'light', className = '', name = 'Baseline' }) => (
  <span className={`inline-flex items-center gap-2.5 ${className}`}>
    <BrandSymbol className="w-8 h-auto shrink-0" alt="" />
    <BrandWordmark onDark={variant === 'dark'} name={name} />
  </span>
)

/** Default Baseline symbol. It is wide, so size it by width. */
export const BrandSymbol: FC<{ variant?: 'light' | 'dark'; className?: string; alt?: string }> = ({ className = 'w-7 h-auto', alt = 'Baseline' }) => (
  <img src="/brand/symbol.svg" alt={alt} className={className} />
)

/** Product name. Organisation branding replaces the default. */
export const BrandWordmark: FC<{ onDark?: boolean; className?: string; name?: string }> = ({ onDark = false, className = 'text-base', name = 'Baseline' }) => (
  <span className={`whitespace-nowrap tracking-tight font-semibold ${className} ${onDark ? 'text-white' : 'text-[#171717]'}`}>{name}</span>
)

/** Full-screen branded loading state. */
export const BrandLoading: FC<{ label?: string }> = ({ label = 'Loading...' }) => (
  <div role="status" aria-live="polite" className="flex flex-col items-center justify-center gap-3 py-24 text-sm text-[#57534E]">
    <BrandSymbol className="w-10 h-auto animate-pulse" alt="" />
    <span>{label}</span>
  </div>
)
