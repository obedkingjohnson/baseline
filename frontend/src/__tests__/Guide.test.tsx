import { describe, expect, it } from 'vitest'
import { act, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import Guide from '@/pages/Guide'

function renderGuide(path = '/guide') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/guide" element={<Guide />} />
        <Route path="*" element={<p>Missing route</p>} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('Guide route', () => {
  it('renders the guide and deep links to a section', async () => {
    renderGuide('/guide#assets')
    expect(screen.queryByText('Missing route')).toBeNull()
    expect(screen.getByRole('heading', { level: 1, name: 'Guide' })).toBeTruthy()
    expect(screen.getByRole('heading', { name: 'How Baseline works' })).toBeTruthy()
    expect(document.getElementById('overview')?.closest('section')?.textContent || '').not.toContain('Keep a script')
    expect(document.getElementById('assets')?.tagName).toBe('H2')
    expect(screen.getByRole('link', { name: 'Assets' }).getAttribute('aria-current')).toBe('location')
    expect(screen.getByRole('link', { name: 'Assets' }).getAttribute('href') || '').toContain('#assets')

    fireEvent.click(screen.getByRole('link', { name: 'Grades' }))
    expect(screen.getByRole('link', { name: 'Grades' }).getAttribute('aria-current')).toBe('location')
    expect(document.getElementById('grades')).toBeTruthy()

    const legend = screen.getByRole('list', { name: 'Grades' })
    for (const grade of ['Critical', 'Moderate', 'Low', 'Pass']) {
      expect(legend.textContent).toContain(grade)
    }
    expect(legend.textContent).not.toMatch(/Info|Warning|Healthy/)
    expect(screen.queryByText(/How this page is organised/)).toBeNull()

    const previous = window.matchMedia
    window.matchMedia = ((query: string) => ({
      matches: query.includes('min-width'),
      media: query,
      onchange: null,
      addListener() {},
      removeListener() {},
      addEventListener() {},
      removeEventListener() {},
      dispatchEvent() { return false },
    })) as typeof window.matchMedia
    await act(async () => {
      fireEvent.scroll(document)
      await new Promise((resolve) => requestAnimationFrame(() => resolve(undefined)))
    })
    expect(screen.getByRole('navigation', { name: 'Guide contents' }).style.transform).toContain('translateY')
    window.matchMedia = previous
  })
})
