import { createRoot } from 'react-dom/client'
import { MotionConfig } from 'framer-motion'
import { HashRouter } from 'react-router-dom'
// Fonts are self-hosted: the CSP allows fonts from this origin only.
import '@fontsource/instrument-sans/400.css'
import '@fontsource/instrument-sans/500.css'
import '@fontsource/instrument-sans/600.css'
import '@fontsource/instrument-serif/400.css'
import '@fontsource/jetbrains-mono/400.css'
import './index.css'
import App from './App.tsx'
import { installDemo } from '@/demo/installDemo'

if (import.meta.env.VITE_DEMO === '1') installDemo()

const savedTheme = localStorage.getItem('baseline-theme')
if (savedTheme === 'dark' || (!savedTheme && window.matchMedia('(prefers-color-scheme: dark)').matches)) {
  document.documentElement.classList.add('dark')
}

createRoot(document.getElementById('root')!).render(
  <MotionConfig reducedMotion="user" transition={{ duration: 0.15 }}>
    <HashRouter>
      <App />
    </HashRouter>
  </MotionConfig>,
)
