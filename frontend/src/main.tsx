import { createRoot } from 'react-dom/client'
import { MotionConfig } from 'framer-motion'
import { HashRouter } from 'react-router-dom'
// Fonts are self-hosted: the CSP allows fonts from this origin only.
import '@fontsource/plus-jakarta-sans/400.css'
import '@fontsource/plus-jakarta-sans/500.css'
import '@fontsource/plus-jakarta-sans/600.css'
import '@fontsource/jetbrains-mono/400.css'
import './index.css'
import App from './App.tsx'
import { installDemo } from '@/demo/installDemo'
import { lockLightTheme } from '@/contexts/BrandingContext'

if (import.meta.env.VITE_DEMO === '1') installDemo()

// Surfaces are painted with fixed light colours. Do not follow the OS theme:
// that used to flip only the shadcn tokens and left black type on black buttons.
lockLightTheme()

createRoot(document.getElementById('root')!).render(
  <MotionConfig reducedMotion="user" transition={{ duration: 0.15 }}>
    <HashRouter>
      <App />
    </HashRouter>
  </MotionConfig>,
)
