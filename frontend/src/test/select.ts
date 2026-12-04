import { fireEvent, screen, within } from '@testing-library/react'

/** Open an AppSelect (Radix) by aria-label and choose an option by its visible name. */
export async function chooseSelectOption(ariaLabel: string, optionName: string | RegExp) {
  const trigger = screen.getByLabelText(ariaLabel)
  // Radix opens on pointerdown; click alone is not enough in jsdom.
  fireEvent.pointerDown(trigger, { button: 0, ctrlId: 1 })
  fireEvent.keyDown(trigger, { key: 'ArrowDown' })
  const listbox = await screen.findByRole('listbox')
  const option = within(listbox).getByRole('option', { name: optionName })
  fireEvent.click(option)
}
