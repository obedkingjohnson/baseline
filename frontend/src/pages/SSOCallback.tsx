import { useEffect, useState } from 'react'
import type { FC } from 'react'
import { useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'
import { useAuth } from '@/contexts/AuthContext'
import { BrandLogo } from '@/components/Brand'

const easeOutExpo = [0.16, 1, 0.3, 1] as [number, number, number, number]

const SSOCallback: FC = () => {
    const navigate = useNavigate()
    const { startSsoOnboarding, startSsoMfaVerify, logout } = useAuth()
    const [error, setError] = useState<string | null>(null)

    useEffect(() => {
        const params = new URLSearchParams(window.location.search)
        // Robust against any exact hash-prefix format, take everything
        // after the first '?' in the hash, whatever the path before it
        // looks like, rather than requiring an exact '#/sso-callback?'
        // match that could silently fail to parse and fall through to
        // the wrong branch below.
        const hashQueryString = window.location.hash.includes('?')
            ? window.location.hash.slice(window.location.hash.indexOf('?') + 1)
            : ''
        const hashParams = new URLSearchParams(hashQueryString)

        // The backend never puts tokens in the URL. It hands over a
        // short-lived one-time code that is exchanged here for the next
        // step (onboarding or MFA). A real session is only issued after TOTP.
        const code = params.get('code') || hashParams.get('code')
        const errorParam = params.get('error') || hashParams.get('error')

        // A Microsoft callback is a brand-new authentication attempt, so
        // clear any previous session first.
        logout()

        if (errorParam) {
            const errorMessages: Record<string, string> = {
                unauthorized: 'Your Microsoft account is not authorised to access Baseline. Please contact your administrator.',
                sso_token_exchange_failed: 'Authentication failed during token exchange. Please try again.',
                sso_profile_fetch_failed: 'Failed to retrieve your Microsoft profile. Please try again.',
                sso_no_email: 'No email address found on your Microsoft account. Please contact your administrator.',
                sso_invalid_state: 'The sign-in request could not be verified. Please start again from the login page.',
                sso_cancelled: 'Microsoft sign-in was cancelled.',
                sso_not_configured: 'Microsoft sign-in is not configured for this environment.',
            }
            setError(errorMessages[errorParam] || 'An unexpected error occurred. Please try again.')
            setTimeout(() => navigate('/login'), 4000)
            return
        }

        if (!code) {
            setError('No sign-in code received. Please try again.')
            setTimeout(() => navigate('/login'), 4000)
            return
        }

        const exchange = async () => {
            try {
                const response = await fetch(`${(import.meta.env.VITE_API_BASE_URL ?? '')}/api/v1/auth/sso/exchange`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ code }),
                })
                if (!response.ok) throw new Error('exchange failed')
                const data = await response.json()
                if (data.kind === 'mfa' && data.temp_token) {
                    startSsoMfaVerify(data.temp_token)
                    navigate('/login')
                    return
                }
                if (data.kind === 'onboarding' && data.onboarding_token && data.next_step) {
                    startSsoOnboarding(data.onboarding_token, data.next_step as 'set_password' | 'mfa_setup')
                    navigate('/login')
                    return
                }
                throw new Error('unexpected response')
            } catch {
                setError('This sign-in link has expired or is invalid. Please sign in again.')
                setTimeout(() => navigate('/login'), 4000)
            }
        }

        exchange()
    }, [navigate, startSsoOnboarding, startSsoMfaVerify, logout])

    return (
        <div className="min-h-[100dvh] w-screen flex items-center justify-center bg-white">
            <motion.div
                initial={{ opacity: 0, y: 20 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.4, ease: easeOutExpo }}
                className="flex flex-col items-center gap-6 max-w-sm text-center px-6"
            >
                {error ? (
                    <>
                        {/* Error icon */}
                        <motion.div
                            initial={{ opacity: 0, scale: 0.8 }}
                            animate={{ opacity: 1, scale: 1 }}
                            transition={{ duration: 0.4, delay: 0.1, ease: easeOutExpo }}
                            className="w-16 h-16 rounded-full bg-[#FEF2F2] border border-[#FECACA] flex items-center justify-center"
                        >
                            <svg className="w-8 h-8 text-[#EF4444]" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                            </svg>
                        </motion.div>

                        <div>
                            <h2 className="text-h2 text-[#1C1917] mb-2">Access Denied</h2>
                            <p className="text-body text-[#57534E]">{error}</p>
                            <p className="text-body-sm text-[#6B6560] mt-2">Redirecting you back to login...</p>
                        </div>
                    </>
                ) : (
                    <>
                        {/* Loading spinner */}
                        <motion.div
                            initial={{ opacity: 0, scale: 0.8 }}
                            animate={{ opacity: 1, scale: 1 }}
                            transition={{ duration: 0.4, delay: 0.1, ease: easeOutExpo }}
                            className="w-16 h-16 rounded-full bg-[#F0FDF9] border border-[#F3E4DA] flex items-center justify-center"
                        >
                            <span className="w-8 h-8 border-[3px] border-[#F3E4DA] border-t-[#9C4221] rounded-full animate-spin" />
                        </motion.div>

                        {/* Logo */}
                        <motion.div
                            initial={{ opacity: 0 }}
                            animate={{ opacity: 1 }}
                            transition={{ duration: 0.4, delay: 0.2, ease: easeOutExpo }}
                            className="flex items-center gap-2"
                        >
                            <BrandLogo className="h-9 w-auto" />
                        </motion.div>

                        <div>
                            <h2 className="text-h2 text-[#1C1917] mb-2">Signing you in</h2>
                            <p className="text-body text-[#57534E]">
                                Completing Microsoft authentication, please wait...
                            </p>
                        </div>

                        {/* Progress dots */}
                        <motion.div
                            initial={{ opacity: 0 }}
                            animate={{ opacity: 1 }}
                            transition={{ duration: 0.4, delay: 0.3 }}
                            className="flex gap-1.5"
                        >
                            {[0, 1, 2].map((i) => (
                                <motion.div
                                    key={i}
                                    className="w-2 h-2 rounded-full bg-[#9C4221]"
                                    animate={{ opacity: [0.3, 1, 0.3] }}
                                    transition={{
                                        duration: 1.2,
                                        repeat: Infinity,
                                        delay: i * 0.2,
                                    }}
                                />
                            ))}
                        </motion.div>
                    </>
                )}
            </motion.div>
        </div>
    )
}

export default SSOCallback