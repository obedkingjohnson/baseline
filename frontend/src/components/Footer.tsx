import type { FC } from 'react'

const Footer: FC = () => {
    return (
        <footer className="border-t border-[#E2E8F0] bg-white py-4 px-8">
            <div className="flex items-center justify-between text-caption text-[#94A3B8]">
                <span>&copy; {new Date().getFullYear()} Baseline. All rights reserved.</span>
                <span>Version 1.0.0</span>
            </div>
        </footer>
    )
}

export default Footer