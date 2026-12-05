import type { FC } from 'react'

/** Default lockup: the Baseline symbol, then the word in Plus Jakarta Sans. */
export const BrandLogo: FC<{ variant?: 'light' | 'dark'; className?: string; name?: string }> = ({ variant = 'light', className = '', name = 'Baseline' }) => (
  <span className={`inline-flex items-center gap-2.5 ${className}`}>
    <BrandSymbol className="w-8 h-auto shrink-0" alt="" />
    <BrandWordmark onDark={variant === 'dark'} name={name} />
  </span>
)

/** Default Baseline symbol. The stroke follows currentColor so it stays legible on a dark surface. The dot stays the brand sand. */
export const BrandSymbol: FC<{ variant?: 'light' | 'dark'; className?: string; alt?: string }> = ({ className = 'w-7 h-auto', alt = 'Baseline' }) => (
  <svg
    xmlns="http://www.w3.org/2000/svg"
    viewBox="-0.7 9.8 50.7 26.4"
    width="50.7"
    height="26.4"
    role={alt ? 'img' : undefined}
    aria-label={alt || undefined}
    aria-hidden={alt ? undefined : true}
    className={`brand-symbol text-[#111317] ${className}`}
  >
    <path d="M3.5 32 H9 C17 32 16.5 14 24 14 C31.5 14 31 32 39 32" fill="none" stroke="currentColor" strokeWidth="4.4" strokeLinecap="round" strokeLinejoin="round" />
    <circle cx="45" cy="32" r="3" fill="#B8AA92" />
  </svg>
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
