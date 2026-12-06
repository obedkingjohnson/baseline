import type { FC } from 'react'

interface ClearFiltersLinkProps {
  onClick: () => void
}

/** Plain text control. It must not pick up border, fill, or button chrome. */
const ClearFiltersLink: FC<ClearFiltersLinkProps> = ({ onClick }) => (
  <button
    type="button"
    onClick={onClick}
    className="cursor-pointer border-0 bg-transparent p-0 text-[13px] text-[#57534E] shadow-none hover:text-[#1C1917]"
  >
    Clear filters
  </button>
)

export default ClearFiltersLink
