import { useLayoutEffect, useRef, useState } from 'react'
import type { FC, ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { motion } from 'framer-motion'

// Row actions menu. Rendered in a portal with fixed coordinates so the table
// cannot clip it: its right edge lines up with the trigger's right edge (it
// opens leftward, into the page) and it flips above the trigger when there
// is not enough room below.
const MENU_GAP = 4
const VIEWPORT_MARGIN = 8

const RowActionsMenu: FC<{ anchor: HTMLElement; children: ReactNode }> = ({ anchor, children }) => {
  const ref = useRef<HTMLDivElement>(null)
  const [pos, setPos] = useState<{ top: number; left: number; origin: string } | null>(null)

  useLayoutEffect(() => {
    const place = () => {
      const menu = ref.current
      if (!menu) return
      const a = anchor.getBoundingClientRect()
      const w = menu.offsetWidth
      const h = menu.offsetHeight
      const vw = window.innerWidth
      const vh = window.innerHeight
      const left = Math.min(Math.max(VIEWPORT_MARGIN, a.right - w), vw - w - VIEWPORT_MARGIN)
      const below = a.bottom + MENU_GAP
      const fitsBelow = below + h <= vh - VIEWPORT_MARGIN
      const above = a.top - MENU_GAP - h
      const top = fitsBelow || above < VIEWPORT_MARGIN
        ? Math.max(VIEWPORT_MARGIN, Math.min(below, vh - h - VIEWPORT_MARGIN))
        : above
      setPos({ top, left, origin: fitsBelow ? 'top right' : 'bottom right' })
    }
    place()
    window.addEventListener('resize', place)
    window.addEventListener('scroll', place, true)
    return () => {
      window.removeEventListener('resize', place)
      window.removeEventListener('scroll', place, true)
    }
  }, [anchor])

  return createPortal(
    <motion.div ref={ref} role="menu" data-testid="row-actions-menu"
                initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: pos ? 1 : 0, scale: 1 }}
                exit={{ opacity: 0, scale: 0.96 }} transition={{ duration: 0.15 }}
                style={{ top: pos?.top ?? 0, left: pos?.left ?? 0, transformOrigin: pos?.origin ?? 'top right', visibility: pos ? 'visible' : 'hidden' }}
                className="fixed w-52 bg-white border border-[#E7E3DC] rounded-lg shadow-dropdown z-[9999] overflow-hidden">
      {children}
    </motion.div>,
    document.body,
  )
}

export default RowActionsMenu
