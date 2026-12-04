import type { FC } from 'react'
import { healthGradeLabel } from '@/utils/healthSeverity'

interface HealthRingProps {
  score: number
  size?: number
  strokeWidth?: number
  className?: string
  severity?: 'healthy' | 'warning' | 'critical' | string | null
}

export function healthScoreExplanation(score: number, severity?: string | null): string {
  const shown = Math.round(Number(score) || 0)
  const normalizedSeverity = String(severity || '').trim().toLowerCase().replace(/[\s_-]+/g, '')
  const statusLabel = !normalizedSeverity
    ? 'Not assessed'
    : normalizedSeverity === 'online'
      ? 'Pass'
      : healthGradeLabel(normalizedSeverity)
  return `Health score ${shown}/100. Status: ${statusLabel}.`
}

const HealthRing: FC<HealthRingProps> = ({ score, size = 80, strokeWidth = 8, className = '', severity }) => {
  const shown = Math.round(Number(score) || 0)
  const radius = (size - strokeWidth) / 2
  const circumference = 2 * Math.PI * radius
  const offset = circumference - (shown / 100) * circumference

  const normalizedSeverity = String(severity || '').trim().toLowerCase().replace(/[\s_-]+/g, '')
  const explanation = healthScoreExplanation(shown, severity)
  const strokeColor = normalizedSeverity === 'critical' || normalizedSeverity === 'failed'
    ? '#A35D58'
    : normalizedSeverity === 'moderate' || normalizedSeverity === 'warning' || normalizedSeverity === 'high'
      ? '#A6854A'
      : normalizedSeverity === 'low'
        ? '#5C7394'
        : normalizedSeverity === 'pass' || normalizedSeverity === 'passed' || normalizedSeverity === 'healthy' || normalizedSeverity === 'online' || normalizedSeverity === 'success'
          ? '#4E8A66'
          : normalizedSeverity === 'notassessed' || normalizedSeverity === 'unknown' || normalizedSeverity === 'maintenance' || !normalizedSeverity
            ? '#C4BFB6'
            : score >= 70
              ? '#4E8A66'
              : score >= 40
                ? '#A6854A'
                : '#A35D58'

  return (
    <div
      className={`relative inline-flex aspect-square shrink-0 items-center justify-center ${className}`}
      style={{ width: size, height: size }}
      title={explanation}
      aria-label={explanation}
    >
      <svg
        width={size}
        height={size}
        viewBox={`0 0 ${size} ${size}`}
        preserveAspectRatio="xMidYMid meet"
        className="block h-full w-full -rotate-90"
      >
        {/* Track */}
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="#EFEBE4"
          strokeWidth={strokeWidth}
        />
        {/* Fill */}
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={strokeColor}
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={offset}
          style={{ transition: 'stroke-dashoffset 0.1s ease-out' }}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="text-[22px] font-bold text-[#1C1917]" style={{ lineHeight: 1.1 }}>
          {shown}
        </span>
        <span className="text-[11px] text-[#57534E]" style={{ lineHeight: 0.5 }}>
          Health
        </span>
      </div>
    </div>
  )
}

export default HealthRing
