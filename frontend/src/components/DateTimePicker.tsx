import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import { Calendar, ChevronLeft, ChevronRight } from 'lucide-react'
import { Popover, PopoverAnchor, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import AppSelect from '@/components/AppSelect'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

export type DateTimePickerMode = 'datetime' | 'date' | 'time'

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const MONTHS_LONG = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
const WEEKDAYS = ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su']

function pad(n: number) {
  return String(n).padStart(2, '0')
}

function snapMinutes(date: Date) {
  date.setMinutes(Math.round(date.getMinutes() / 5) * 5, 0, 0)
}

export function parsePickerValue(value: string, mode: DateTimePickerMode): Date | null {
  if (!value) return null
  if (mode === 'time') {
    const match = /^(\d{2}):(\d{2})/.exec(value)
    if (!match) return null
    const date = new Date()
    date.setHours(Number(match[1]), Number(match[2]), 0, 0)
    return date
  }
  const match = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/.exec(value)
  if (!match) return null
  return new Date(
    Number(match[1]),
    Number(match[2]) - 1,
    Number(match[3]),
    match[4] ? Number(match[4]) : 0,
    match[5] ? Number(match[5]) : 0,
    0,
    0,
  )
}

export function formatPickerValue(date: Date, mode: DateTimePickerMode): string {
  if (mode === 'time') return `${pad(date.getHours())}:${pad(date.getMinutes())}`
  const day = `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
  if (mode === 'date') return day
  return `${day}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export function formatPickerLabel(date: Date, mode: DateTimePickerMode): string {
  if (mode === 'time') return `${pad(date.getHours())}:${pad(date.getMinutes())}`
  const datePart = `${date.getDate()} ${MONTHS[date.getMonth()]} ${date.getFullYear()}`
  if (mode === 'date') return datePart
  return `${datePart}, ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

function sameDay(a: Date, b: Date) {
  return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate()
}

function withTime(day: Date, time: Date) {
  const next = new Date(day)
  next.setHours(time.getHours(), time.getMinutes(), 0, 0)
  return next
}

function monthGrid(view: Date) {
  const first = new Date(view.getFullYear(), view.getMonth(), 1)
  const lead = (first.getDay() + 6) % 7
  const start = new Date(first)
  start.setDate(1 - lead)
  return Array.from({ length: 42 }, (_, index) => {
    const day = new Date(start)
    day.setDate(start.getDate() + index)
    return day
  })
}

interface DateTimePickerProps {
  value: string
  onChange: (value: string) => void
  mode?: DateTimePickerMode
  id?: string
  placeholder?: string
  /** Shown in front of a chosen date, for example "From" to read "From 6 Dec 2026". */
  valuePrefix?: string
  className?: string
  'aria-label'?: string
  disabled?: boolean
}

export function DateTimePicker({
  value,
  onChange,
  mode = 'datetime',
  id,
  placeholder,
  valuePrefix,
  className,
  'aria-label': ariaLabel,
  disabled,
}: DateTimePickerProps) {
  const anchorRef = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)
  const [panelWidth, setPanelWidth] = useState<number>()
  const parsed = parsePickerValue(value, mode)
  const [draft, setDraft] = useState<Date | null>(parsed)
  const [view, setView] = useState<Date>(() => parsed ?? new Date())

  useLayoutEffect(() => {
    if (!open) return
    const measure = () => {
      const width = anchorRef.current?.getBoundingClientRect().width
      if (width) setPanelWidth(Math.round(width))
    }
    measure()
    window.addEventListener('resize', measure)
    return () => window.removeEventListener('resize', measure)
  }, [open])

  const openPanel = (next: boolean) => {
    if (next) {
      const current = parsePickerValue(value, mode)
      const seed = current ?? new Date()
      if (!current && mode !== 'date') snapMinutes(seed)
      setDraft(current)
      setView(new Date(seed.getFullYear(), seed.getMonth(), 1))
    }
    setOpen(next)
  }

  const commit = (date: Date | null) => {
    onChange(date ? formatPickerValue(date, mode) : '')
    setOpen(false)
  }

  const days = useMemo(() => monthGrid(view), [view])
  const today = new Date()
  const hours = Array.from({ length: 24 }, (_, hour) => ({ value: pad(hour), label: pad(hour) }))
  const minuteSet = new Set([0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55])
  if (draft) minuteSet.add(draft.getMinutes())
  const minutes = [...minuteSet].sort((a, b) => a - b).map((minute) => ({ value: pad(minute), label: pad(minute) }))
  const emptyLabel = placeholder ?? (mode === 'time' ? 'Select a time' : mode === 'date' ? 'Select a date' : 'Select date and time')

  const moveDraft = (day: Date, event: KeyboardEvent<HTMLButtonElement>) => {
    const step = event.key === 'ArrowLeft' ? -1 : event.key === 'ArrowRight' ? 1 : event.key === 'ArrowUp' ? -7 : event.key === 'ArrowDown' ? 7 : 0
    if (!step) return
    event.preventDefault()
    const next = new Date(day)
    next.setDate(day.getDate() + step)
    const merged = draft ? withTime(next, draft) : next
    setDraft(merged)
    setView(new Date(next.getFullYear(), next.getMonth(), 1))
  }

  return (
    <Popover open={open} onOpenChange={openPanel}>
      <PopoverAnchor asChild>
        <div ref={anchorRef} className={cn('relative w-full min-w-0', className)}>
          <input
            id={id}
            aria-label={ariaLabel}
            disabled={disabled}
            value={value}
            placeholder={emptyLabel}
            autoComplete="off"
            onChange={(event) => onChange(event.target.value)}
            onClick={() => openPanel(true)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' || event.key === 'ArrowDown') {
                event.preventDefault()
                openPanel(true)
              }
            }}
            className="h-8 w-full cursor-pointer rounded-lg border border-[#E7E3DC] bg-white px-3 pr-9 text-left text-[13px] text-transparent shadow-none outline-none caret-transparent placeholder:text-[#6B6560] focus-visible:border-[#6B6560] disabled:cursor-not-allowed disabled:opacity-50"
          />
          <PopoverTrigger className="sr-only" tabIndex={-1} aria-hidden>Open calendar</PopoverTrigger>
          {parsed && (
            <span className="pointer-events-none absolute inset-y-0 left-3 right-9 flex items-center truncate text-[13px] text-[#1C1917]">
              {valuePrefix ? `${valuePrefix} ${formatPickerLabel(parsed, mode)}` : formatPickerLabel(parsed, mode)}
            </span>
          )}
          <Calendar size={16} strokeWidth={1.5} className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-[#6B6560]" />
        </div>
      </PopoverAnchor>
      <PopoverContent
        side="bottom"
        align="start"
        sideOffset={4}
        collisionPadding={8}
        onOpenAutoFocus={(event) => event.preventDefault()}
        onInteractOutside={(event) => {
          const target = event.target
          const element = target instanceof Element ? target : target instanceof Node ? target.parentElement : null
          if (element?.closest('[data-slot="select-content"]')) event.preventDefault()
        }}
        style={panelWidth ? { width: panelWidth, minWidth: panelWidth, maxWidth: panelWidth } : undefined}
        className="z-[9999] w-auto rounded-lg border border-[#E7E3DC] bg-white p-3 text-[#1C1917] shadow-none"
      >
        {mode !== 'time' && (
          <>
            <div className="mb-2 flex items-center justify-between gap-2">
              <div className="min-w-0 truncate text-[13px] font-medium text-[#1C1917]">
                {MONTHS_LONG[view.getMonth()]} {view.getFullYear()}
              </div>
              <div className="flex items-center gap-1">
                <button type="button" aria-label="Previous month" onClick={() => setView(new Date(view.getFullYear(), view.getMonth() - 1, 1))} className="inline-flex size-7 items-center justify-center rounded-md text-[#57534E] hover:bg-[#F7F5F2]">
                  <ChevronLeft size={16} />
                </button>
                <button type="button" aria-label="Next month" onClick={() => setView(new Date(view.getFullYear(), view.getMonth() + 1, 1))} className="inline-flex size-7 items-center justify-center rounded-md text-[#57534E] hover:bg-[#F7F5F2]">
                  <ChevronRight size={16} />
                </button>
              </div>
            </div>
            <div className="grid w-full grid-cols-7">
              {WEEKDAYS.map((label) => (
                <div key={label} className="flex h-7 items-center justify-center text-[11px] text-[#6B6560]">{label}</div>
              ))}
              {days.map((day) => {
                const inMonth = day.getMonth() === view.getMonth()
                const selected = draft ? sameDay(day, draft) : false
                const isToday = sameDay(day, today)
                return (
                  <button
                    key={`${day.getFullYear()}-${day.getMonth()}-${day.getDate()}`}
                    type="button"
                    aria-label={`${day.getDate()} ${MONTHS_LONG[day.getMonth()]} ${day.getFullYear()}`}
                    aria-pressed={selected}
                    onClick={() => setDraft(draft ? withTime(day, draft) : day)}
                    onKeyDown={(event) => moveDraft(day, event)}
                    className={cn(
                      'flex h-8 w-full items-center justify-center rounded-md bg-transparent text-[12px] outline-none focus:bg-transparent focus-visible:bg-transparent focus-visible:ring-[3px] focus-visible:ring-[rgba(23,23,23,0.16)]',
                      selected ? 'bg-[#171717] text-white focus:bg-[#171717] focus-visible:bg-[#171717]' : inMonth ? 'text-[#1C1917] hover:bg-[#F6F4EF]' : 'text-[#C4BFB8] hover:bg-[#F6F4EF]',
                      isToday && !selected && 'ring-1 ring-inset ring-[#E7E3DC]',
                    )}
                  >
                    {day.getDate()}
                  </button>
                )
              })}
            </div>
          </>
        )}
        {mode !== 'date' && (
          <div className={cn('grid grid-cols-2 gap-2', mode !== 'time' && 'mt-3')}>
            <label className="min-w-0 text-[12px] text-[#57534E]">Hour
              <AppSelect
                className="mt-1 w-full"
                triggerClassName="w-full"
                aria-label="Hour"
                value={pad(draft?.getHours() ?? 0)}
                onValueChange={(hour) => {
                  const base = draft ?? new Date()
                  const next = new Date(base)
                  next.setHours(Number(hour), base.getMinutes(), 0, 0)
                  setDraft(next)
                }}
                options={hours}
              />
            </label>
            <label className="min-w-0 text-[12px] text-[#57534E]">Minute
              <AppSelect
                className="mt-1 w-full"
                triggerClassName="w-full"
                aria-label="Minute"
                value={pad(draft?.getMinutes() ?? 0)}
                onValueChange={(minute) => {
                  const base = draft ?? new Date()
                  const next = new Date(base)
                  next.setHours(base.getHours(), Number(minute), 0, 0)
                  setDraft(next)
                }}
                options={minutes}
              />
            </label>
          </div>
        )}
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-[#E7E3DC] pt-3">
          <div className="flex items-center gap-1">
            <button type="button" className="h-8 rounded-lg px-2 text-[13px] text-[#57534E] hover:bg-[#F7F5F2] hover:text-[#1C1917]" onClick={() => commit(null)}>Clear</button>
            <button
              type="button"
              className="h-8 rounded-lg px-2 text-[13px] text-[#57534E] hover:bg-[#F7F5F2] hover:text-[#1C1917]"
              onClick={() => {
                const now = new Date()
                if (mode !== 'date') snapMinutes(now)
                else now.setHours(0, 0, 0, 0)
                setDraft(now)
                setView(new Date(now.getFullYear(), now.getMonth(), 1))
              }}
            >
              Today
            </button>
          </div>
          <Button type="button" className="h-8 rounded-lg" onClick={() => commit(draft ?? new Date())}>Done</Button>
        </div>
      </PopoverContent>
    </Popover>
  )
}
