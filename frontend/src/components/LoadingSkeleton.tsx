import type { FC } from 'react'

interface LoadingSkeletonProps {
  variant?: 'text' | 'card' | 'table' | 'metric'
  rows?: number
  className?: string
}

const shimmerClass = 'bg-gradient-to-r from-[#F1F5F9] via-[#E2E8F0] to-[#F1F5F9] bg-[length:200%_100%] animate-shimmer rounded'

const LoadingSkeleton: FC<LoadingSkeletonProps> = ({ variant = 'text', rows = 4, className = '' }) => {
  if (variant === 'metric') {
    return (
      <div className={`bg-white rounded-card shadow-card p-6 ${className}`}>
        <div className={`${shimmerClass} h-10 w-10 rounded-full mb-4`} />
        <div className={`${shimmerClass} h-3 w-20 mb-3`} />
        <div className={`${shimmerClass} h-8 w-24 mb-2`} />
        <div className={`${shimmerClass} h-3 w-16`} />
      </div>
    )
  }

  if (variant === 'card') {
    return (
      <div className={`bg-white rounded-card shadow-card p-6 ${className}`}>
        <div className={`${shimmerClass} h-5 w-1/3 mb-4`} />
        <div className={`${shimmerClass} h-4 w-full mb-3`} />
        <div className={`${shimmerClass} h-4 w-2/3 mb-3`} />
        <div className={`${shimmerClass} h-4 w-3/4`} />
      </div>
    )
  }

  if (variant === 'table') {
    return (
      <div className={className}>
        <div className="flex h-10 items-center gap-4 border-b border-[#E2E8F0] bg-white px-3">
          {Array.from({ length: 5 }).map((_, i) => (
            <div key={`h-${i}`} className={`${shimmerClass} h-3 flex-1`} style={{ maxWidth: `${20 + (i % 3) * 15}%` }} />
          ))}
        </div>
        {Array.from({ length: rows }).map((_, r) => (
          <div key={`r-${r}`} className="flex items-center gap-4 border-b border-[#E2E8F0] px-3 py-2">
            {Array.from({ length: 5 }).map((_, c) => (
              <div key={`c-${r}-${c}`} className={`${shimmerClass} h-3 flex-1`} style={{ maxWidth: `${20 + (c % 3) * 15}%` }} />
            ))}
          </div>
        ))}
      </div>
    )
  }

  // Default text variant
  return (
    <div className={`space-y-3 ${className}`}>
      {Array.from({ length: rows }).map((_, i) => (
        <div
          key={i}
          className={`${shimmerClass} h-3`}
          style={{ width: `${60 + (i % 3) * 20}%` }}
        />
      ))}
    </div>
  )
}

export default LoadingSkeleton
