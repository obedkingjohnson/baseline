import { useState, useRef, useEffect, useCallback } from 'react'
import MfaQrCode from '@/components/MfaQrCode';
import type { FC, FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import { Mail, Lock, Eye, EyeOff, Activity, FileCode2, Users } from 'lucide-react'
import { useAuth } from '@/contexts/AuthContext'
import { useBranding } from '@/contexts/BrandingContext'
import { BrandLogo } from '@/components/Brand'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'



const easeOutExpo = [0.16, 1, 0.3, 1] as [number, number, number, number]
const easeDefault = [0.4, 0, 0.2, 1] as [number, number, number, number]

const TOTPInput: FC<{
  value: string[]
  onChange: (value: string[]) => void
  error: boolean
}> = ({ value, onChange, error }) => {
  const inputRefs = useRef<(HTMLInputElement | null)[]>([])

  const handleChange = useCallback((index: number, digit: string) => {
    if (!/^\d?$/.test(digit)) return
    const next = [...value]
    next[index] = digit
    onChange(next)
    if (digit && index < 5) {
      inputRefs.current[index + 1]?.focus()
    }
  }, [value, onChange])

  const handleKeyDown = useCallback((index: number, e: React.KeyboardEvent) => {
    if (e.key === 'Backspace') {
      if (!value[index] && index > 0) {
        inputRefs.current[index - 1]?.focus()
        const next = [...value]
        next[index - 1] = ''
        onChange(next)
      } else {
        const next = [...value]
        next[index] = ''
        onChange(next)
      }
    }
    if (e.key === 'ArrowLeft' && index > 0) inputRefs.current[index - 1]?.focus()
    if (e.key === 'ArrowRight' && index < 5) inputRefs.current[index + 1]?.focus()
  }, [value, onChange])

  const handlePaste = useCallback((e: React.ClipboardEvent) => {
    e.preventDefault()
    const pasted = e.clipboardData.getData('text').replace(/\D/g, '').slice(0, 6)
    if (pasted.length === 6) onChange(pasted.split(''))
  }, [onChange])

  useEffect(() => {
    if (value.every((v) => !v)) inputRefs.current[0]?.focus()
  }, [])

  return (
      <div className="flex gap-3 justify-center" onPaste={handlePaste}>
        {value.map((digit, i) => (
            <motion.input
                key={i}
                ref={(el) => { inputRefs.current[i] = el }}
                type="text"
                inputMode="numeric"
                maxLength={1}
                value={digit}
                onChange={(e) => handleChange(i, e.target.value)}
                onKeyDown={(e) => handleKeyDown(i, e)}
                initial={{ opacity: 0, scale: 0.9 }}
                animate={{ opacity: 1, scale: digit ? [1.05, 1] : 1 }}
                transition={{
                  opacity: { duration: 0.2, delay: i * 0.04 },
                  scale: { duration: 0.15 },
                }}
                className={`w-14 h-16 text-center text-[28px] font-semibold text-[#1E293B] border-2 rounded-xl bg-white transition-all duration-150 outline-none ${
                    error
                        ? 'border-[#EF4444] focus:border-[#EF4444] focus:ring-[3px] focus:ring-[rgba(239,68,68,0.12)]'
                        : 'border-[#E2E8F0] focus:border-accent focus:ring-[3px] focus:ring-[rgba(13,148,136,0.12)]'
                }`}
            />
        ))}
      </div>
  )
}

const MicrosoftLogo: FC = () => (
    <svg width="20" height="20" viewBox="0 0 21 21" xmlns="http://www.w3.org/2000/svg">
      <rect x="1" y="1" width="9" height="9" fill="#F25022" />
      <rect x="11" y="1" width="9" height="9" fill="#7FBA00" />
      <rect x="1" y="11" width="9" height="9" fill="#00A4EF" />
      <rect x="11" y="11" width="9" height="9" fill="#FFB900" />
    </svg>
)

const Login: FC = () => {
  const navigate = useNavigate()
  const brand = useBranding()
  const { login, verifyMfa, onboardingStep, mfaRequired, passwordMinLength, setPassword, setupMfa, verifyMfaSetup } = useAuth()
  // The server enforces the full policy; this mirrors its minimum length.
  const minLength = passwordMinLength ?? 8
  const [step, setStep] = useState<'login' | 'mfa' | 'set-password' | 'mfa-setup'>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword_] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [totp, setTotp] = useState(['', '', '', '', '', ''])
  const [error, setError] = useState('')
  const [mfaError, setMfaError] = useState(false)
  const [loading, setLoading] = useState(false)
  const [ssoLoading, setSsoLoading] = useState(false)
  const [, setCountdown] = useState(30)
  const [, setCanResend] = useState(false)
  const formRef = useRef<HTMLFormElement>(null)

  // Forced onboarding, set password
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showNewPassword, setShowNewPassword] = useState(false)

  // Forced onboarding, MFA setup
  const [mfaSecret, setMfaSecret] = useState('')
  const [mfaQrUri, setMfaQrUri] = useState('')
  const [setupTotp, setSetupTotp] = useState(['', '', '', '', '', ''])
  const [setupTotpError, setSetupTotpError] = useState(false)
  const [secretCopied, setSecretCopied] = useState(false)

  // If we arrived here via SSO with onboarding already pending
  // (AuthContext's startSsoOnboarding was called from SSOCallback),
  // jump straight to the right step instead of showing the login form.
  // Same for SSO's MFA-verify handoff (startSsoMfaVerification), check
  // mfaRequired too, since that path skips the normal handleLogin submit
  // that would otherwise set step='mfa' itself.
  useEffect(() => {
    if (onboardingStep === 'set_password') {
      setStep('set-password')
      return
    }
    if (onboardingStep === 'mfa_setup') {
      void beginMfaSetup()
      return
    }
    if (mfaRequired) {
      setStep('mfa')
      setTotp(['', '', '', '', '', ''])
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [onboardingStep, mfaRequired])

  useEffect(() => {
    if (step !== 'mfa') return
    setCountdown(30)
    setCanResend(false)
    const interval = setInterval(() => {
      setCountdown((c) => {
        if (c <= 1) {
          clearInterval(interval)
          setCanResend(true)
          return 0
        }
        return c - 1
      })
    }, 1000)
    return () => clearInterval(interval)
  }, [step])

  const handleLogin = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    setLoading(true)
    const result = await login(email, password)
    setLoading(false)
    if (result.success && result.onboardingStep === 'set_password') {
      setStep('set-password')
    } else if (result.success && result.onboardingStep === 'mfa_setup') {
      await beginMfaSetup()
    } else if (result.success && result.mfaRequired) {
      setStep('mfa')
      setTotp(['', '', '', '', '', ''])
    } else {
      setError(result.error || 'Invalid email or password')
      if (formRef.current) {
        formRef.current.style.animation = 'none'
        void formRef.current.offsetHeight // force reflow so the animation restarts
        formRef.current.style.animation = 'shake 0.4s ease'
      }
    }
  }

  const beginMfaSetup = async () => {
    setError('')
    setLoading(true)
    const result = await setupMfa()
    setLoading(false)
    if (result.success) {
      setMfaSecret(result.secret || '')
      setMfaQrUri(result.qrUri || '')
      setStep('mfa-setup')
      setSetupTotp(['', '', '', '', '', ''])
    } else {
      setError(result.error || 'Failed to start MFA setup. Please try logging in again.')
    }
  }

  const handleSetPasswordSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setError('')
    if (newPassword.length < minLength) {
      setError(`Password must be at least ${minLength} characters`)
      return
    }
    if (newPassword !== confirmPassword) {
      setError('Passwords do not match')
      return
    }
    setLoading(true)
    const result = await setPassword(newPassword)
    setLoading(false)
    if (result.success && result.onboardingStep === 'mfa_setup') {
      await beginMfaSetup()
    } else if (result.success && result.mfaRequired) {
      setStep('mfa')
      setTotp(['', '', '', '', '', ''])
    } else if (result.success) {
      navigate('/')
    } else {
      setError(result.error || 'Failed to set password')
    }
  }

  const handleCopySecret = async () => {
    try {
      await navigator.clipboard.writeText(mfaSecret)
      setSecretCopied(true)
      setTimeout(() => setSecretCopied(false), 2000)
    } catch { /* clipboard access denied, non-critical, user can select text manually */ }
  }

  const handleVerifyMfaSetupSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setSetupTotpError(false)
    setError('')
    const code = setupTotp.join('')
    if (code.length !== 6) {
      setError('Please enter all 6 digits')
      setSetupTotpError(true)
      return
    }
    setLoading(true)
    const result = await verifyMfaSetup(code)
    setLoading(false)
    if (result.success) {
      navigate('/')
    } else {
      setError(result.error || 'Invalid verification code')
      setSetupTotpError(true)
      setSetupTotp(['', '', '', '', '', ''])
    }
  }

  const handleVerifyMfa = async (e: FormEvent) => {
    e.preventDefault()
    setMfaError(false)
    setError('')
    const code = totp.join('')
    if (code.length !== 6) {
      setError('Please enter all 6 digits')
      setMfaError(true)
      return
    }
    setLoading(true)
    const result = await verifyMfa(code)
    setLoading(false)
    if (result.success) {
      navigate('/')
    } else {
      setError(result.error || 'Invalid verification code')
      setMfaError(true)
      setTotp(['', '', '', '', '', ''])
    }
  }


  const handleMicrosoftSSO = () => {
    // Empty means same origin (the API is served behind the same nginx).
    const ssoBase = import.meta.env.VITE_SSO_BASE_URL ?? ''
    setSsoLoading(true)
    window.location.href = `${ssoBase}/api/v1/auth/microsoft/login`
  }

  const handleBackToLogin = () => {
    setStep('login')
    setTotp(['', '', '', '', '', ''])
    setError('')
    setMfaError(false)
  }

  return (
      <div className="min-h-[100dvh] w-screen flex">
        {/* LEFT PANEL */}
        <motion.div
            initial={{ opacity: 0, x: -30 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ duration: 0.5, delay: 0.1, ease: easeOutExpo }}
            className="w-full md:w-[55%] min-w-0 md:min-w-[480px] min-h-[100dvh] bg-white flex flex-col px-6 py-8 md:px-10 md:py-12 lg:px-20 lg:py-16"
        >
          <div className="max-w-[400px] mx-auto w-full">
            <BrandLogo className="h-9 w-auto" />
          </div>
          <div className="max-w-[400px] mx-auto w-full flex-1 flex flex-col justify-center py-10">

            <AnimatePresence mode="wait">

              {/* STEP: LOGIN */}
              {step === 'login' && (
                  <motion.div
                      key="login"
                      initial={{ opacity: 0, x: 0 }}
                      animate={{ opacity: 1, x: 0 }}
                      exit={{ opacity: 0, x: -20 }}
                      transition={{ duration: 0.2, ease: easeDefault }}
                  >
                    <motion.h1
                        initial={{ opacity: 0, y: 20 }}
                        animate={{ opacity: 1, y: 0 }}
                        transition={{ duration: 0.4, delay: 0.2, ease: easeOutExpo }}
                        className="text-h1 text-[#0F172A] mb-2"
                    >
                      {brand.login_title || 'Welcome back'}
                    </motion.h1>
                    <motion.p
                        initial={{ opacity: 0, y: 20 }}
                        animate={{ opacity: 1, y: 0 }}
                        transition={{ duration: 0.4, delay: 0.28, ease: easeOutExpo }}
                        className="text-body-lg text-[#64748B] mb-8"
                    >
                      {brand.login_text || 'Sign in to your account'}
                    </motion.p>

                    {/* Microsoft SSO Button */}
                    <motion.div
                        initial={{ opacity: 0, y: 20 }}
                        animate={{ opacity: 1, y: 0 }}
                        transition={{ duration: 0.4, delay: 0.32, ease: easeOutExpo }}
                        className="mb-6"
                    >
                      <button
                          type="button"
                          onClick={handleMicrosoftSSO}
                          disabled={ssoLoading || loading}
                          className="w-full h-12 flex items-center justify-center gap-3 border border-[#E2E8F0] rounded-xl bg-white hover:bg-[#F8FAFC] hover:border-[#CBD5E1] transition-all duration-150 font-semibold text-[#0F172A] text-sm disabled:opacity-60 disabled:cursor-not-allowed"
                      >
                        {ssoLoading ? (
                            <span className="w-5 h-5 border-2 border-[#CBD5E1] border-t-[#1E293B] rounded-full animate-spin-slow" />
                        ) : (
                            <>
                              <MicrosoftLogo />
                              Sign in with Microsoft
                            </>
                        )}
                      </button>
                    </motion.div>

                    {/* Divider */}
                    <motion.div
                        initial={{ opacity: 0 }}
                        animate={{ opacity: 1 }}
                        transition={{ duration: 0.4, delay: 0.36, ease: easeOutExpo }}
                        className="flex items-center gap-3 mb-6"
                    >
                      <div className="flex-1 h-px bg-[#E2E8F0]" />
                      <span className="text-xs text-[#94A3B8] font-medium">or sign in with credentials</span>
                      <div className="flex-1 h-px bg-[#E2E8F0]" />
                    </motion.div>

                    <form ref={formRef} onSubmit={handleLogin}>

                      {/* Error */}
                      <AnimatePresence>
                        {error && (
                            <motion.div
                                initial={{ opacity: 0, y: -8 }}
                                animate={{ opacity: 1, y: 0 }}
                                exit={{ opacity: 0 }}
                                className="mb-4 p-3 bg-[#FEF2F2] border border-[#FECACA] rounded-lg text-sm text-[#B91C1C]"
                            >
                              {error}
                            </motion.div>
                        )}
                      </AnimatePresence>

                      {/* Email */}
                      <motion.div
                          initial={{ opacity: 0, y: 20 }}
                          animate={{ opacity: 1, y: 0 }}
                          transition={{ duration: 0.4, delay: 0.4, ease: easeOutExpo }}
                          className="mb-5"
                      >
                        <div className="relative">
                          <Mail size={20} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#94A3B8]" />
                          <Input
                              type="email"
                              placeholder="you@company.com"
                              value={email}
                              onChange={(e) => setEmail(e.target.value)}
                              className="pl-10 w-full h-11"
                              required
                          />
                        </div>
                      </motion.div>

                      {/* Password */}
                      <motion.div
                          initial={{ opacity: 0, y: 20 }}
                          animate={{ opacity: 1, y: 0 }}
                          transition={{ duration: 0.4, delay: 0.48, ease: easeOutExpo }}
                          className="mb-6"
                      >
                        <div className="relative">
                          <Lock size={20} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#94A3B8]" />
                          <Input
                              type={showPassword ? 'text' : 'password'}
                              placeholder="Enter your password"
                              value={password}
                              onChange={(e) => setPassword_(e.target.value)}
                              className="pl-10 pr-10 w-full h-11"
                              required
                          />
                          <button
                              type="button"
                              onClick={() => setShowPassword((v) => !v)}
                              className="absolute right-3 top-1/2 -translate-y-1/2 text-[#94A3B8] hover:text-[#64748B]"
                          >
                            {showPassword ? <EyeOff size={20} /> : <Eye size={20} />}
                          </button>
                        </div>
                      </motion.div>

                      {/* Sign in button */}
                      <Button
                          type="submit"
                          disabled={loading || ssoLoading}
                          className="w-full h-12 text-base font-semibold disabled:opacity-60 disabled:cursor-not-allowed"
                      >
                        {loading ? (
                            <span className="w-5 h-5 border-2 border-white/30 border-t-white rounded-full animate-spin-slow" />
                        ) : (
                            'Sign in'
                        )}
                      </Button>

                    </form>
                  </motion.div>
              )}

              {/* STEP: MFA */}
              {step === 'mfa' && (
                  <motion.div
                      key="mfa"
                      initial={{ opacity: 0, x: 20 }}
                      animate={{ opacity: 1, x: 0 }}
                      exit={{ opacity: 0, x: 20 }}
                      transition={{ duration: 0.3, delay: 0.1, ease: easeOutExpo }}
                  >
                    <form onSubmit={handleVerifyMfa}>

                      {/* Back button */}
                      <motion.button
                          initial={{ opacity: 0 }}
                          animate={{ opacity: 1 }}
                          transition={{ duration: 0.3, delay: 0.1 }}
                          type="button"
                          onClick={handleBackToLogin}
                          className="flex items-center gap-1.5 text-sm text-[#64748B] hover:text-[#1E293B] mb-8 transition-colors"
                      >
                        <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
                        </svg>
                        Back to login
                      </motion.button>

                      {/* Icon */}
                      <motion.div
                          initial={{ opacity: 0, scale: 0.8 }}
                          animate={{ opacity: 1, scale: 1 }}
                          transition={{ duration: 0.4, delay: 0.15, ease: easeOutExpo }}
                          className="w-14 h-14 rounded-2xl bg-[#F0FDF9] border border-[#CCFBF1] flex items-center justify-center mb-6"
                      >
                        <svg className="w-7 h-7 text-[#0D9488]" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z" />
                        </svg>
                      </motion.div>

                      <motion.h1
                          initial={{ opacity: 0, y: 20 }}
                          animate={{ opacity: 1, y: 0 }}
                          transition={{ duration: 0.4, delay: 0.2, ease: easeOutExpo }}
                          className="text-h1 text-[#0F172A] mb-2"
                      >
                        Two-Factor Authentication
                      </motion.h1>

                      <motion.p
                          initial={{ opacity: 0, y: 20 }}
                          animate={{ opacity: 1, y: 0 }}
                          transition={{ duration: 0.4, delay: 0.28, ease: easeOutExpo }}
                          className="text-body-lg text-[#64748B] mb-1"
                      >
                        Open{' '}
                        <span className="font-semibold text-[#1E293B]">Microsoft Authenticator</span>
                        {' '}and enter the 6-digit code for Baseline
                      </motion.p>

                      <motion.p
                          initial={{ opacity: 0, y: 20 }}
                          animate={{ opacity: 1, y: 0 }}
                          transition={{ duration: 0.4, delay: 0.34, ease: easeOutExpo }}
                          className="text-body-sm text-[#94A3B8] mb-8"
                      >
                        Signing in as{' '}
                        <span className="font-medium text-[#64748B]">{email}</span>
                      </motion.p>

                      {/* Error */}
                      <AnimatePresence>
                        {error && (
                            <motion.div
                                initial={{ opacity: 0, y: -8 }}
                                animate={{ opacity: 1, y: 0 }}
                                exit={{ opacity: 0 }}
                                className="mb-4 p-3 bg-[#FEF2F2] border border-[#FECACA] rounded-lg text-sm text-[#B91C1C]"
                            >
                              {error}
                            </motion.div>
                        )}
                      </AnimatePresence>

                      {/* TOTP Input */}
                      <motion.div
                          initial={{ opacity: 0, y: 20 }}
                          animate={{ opacity: 1, y: 0 }}
                          transition={{ duration: 0.4, delay: 0.42, ease: easeOutExpo }}
                      >
                        <TOTPInput value={totp} onChange={setTotp} error={mfaError} />
                      </motion.div>

                      {/* Verify button */}
                      <Button
                          type="submit"
                          disabled={loading || totp.some((d) => !d)}
                          className="mt-6 w-full h-12 text-base font-semibold disabled:opacity-60 disabled:cursor-not-allowed"
                      >
                        {loading ? (
                            <span className="w-5 h-5 border-2 border-white/30 border-t-white rounded-full animate-spin-slow" />
                        ) : (
                            'Verify & Sign In'
                        )}
                      </Button>

                      {/* Help text */}
                      <motion.div
                          initial={{ opacity: 0 }}
                          animate={{ opacity: 1 }}
                          transition={{ duration: 0.4, delay: 0.6 }}
                          className="mt-4 text-center"
                      >
                        <p className="text-[12px] text-[#94A3B8]">
                          {"Don't have Microsoft Authenticator? "}

                          <a href="https://www.microsoft.com/en-us/security/mobile-authenticator-app"
                             target="_blank"
                             rel="noopener noreferrer"
                             className="text-accent hover:underline font-medium"
                          >
                            Download it here
                          </a>
                        </p>
                      </motion.div>

                    </form>
                  </motion.div>
              )}

              {/* STEP: SET PASSWORD (forced onboarding) */}
              {step === 'set-password' && (
                  <motion.div
                      key="set-password"
                      initial={{ opacity: 0, x: 20 }}
                      animate={{ opacity: 1, x: 0 }}
                      exit={{ opacity: 0, x: -20 }}
                      transition={{ duration: 0.2, ease: easeDefault }}
                  >
                    <h1 className="text-h1 text-[#0F172A] mb-2">Set Your Password</h1>
                    <p className="text-body-lg text-[#64748B] mb-8">
                      For security, please create a password for your account before continuing.
                    </p>

                    <form onSubmit={handleSetPasswordSubmit}>
                      {error && (
                          <div className="mb-4 p-3 bg-[#FEF2F2] border border-[#FECACA] rounded-lg text-sm text-[#B91C1C]">
                            {error}
                          </div>
                      )}

                      <div className="mb-5">
                        <div className="relative">
                          <Lock size={20} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#94A3B8]" />
                          <Input
                              type={showNewPassword ? 'text' : 'password'}
                              placeholder={`New password (min. ${minLength} characters)`}
                              value={newPassword}
                              onChange={(e) => setNewPassword(e.target.value)}
                              className="pl-10 pr-10 w-full h-11"
                              required
                              minLength={minLength}
                          />
                          <button type="button" onClick={() => setShowNewPassword(!showNewPassword)}
                                  className="absolute right-3 top-1/2 -translate-y-1/2 text-[#94A3B8] hover:text-[#64748B]">
                            {showNewPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                          </button>
                        </div>
                      </div>

                      <div className="mb-6">
                        <div className="relative">
                          <Lock size={20} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#94A3B8]" />
                          <Input
                              type={showNewPassword ? 'text' : 'password'}
                              placeholder="Confirm password"
                              value={confirmPassword}
                              onChange={(e) => setConfirmPassword(e.target.value)}
                              className="pl-10 w-full h-11"
                              required
                          />
                        </div>
                      </div>

                      <Button type="submit" disabled={loading}
                              className="w-full h-12 text-base font-semibold flex items-center justify-center disabled:opacity-60 disabled:cursor-not-allowed" variant="default">
                        {loading ? (
                            <span className="w-5 h-5 border-2 border-white/30 border-t-white rounded-full animate-spin-slow" />
                        ) : (
                            'Continue'
                        )}
                      </Button>
                    </form>
                  </motion.div>
              )}

              {/* STEP: MFA SETUP (forced onboarding) */}
              {step === 'mfa-setup' && (
                  <motion.div
                      key="mfa-setup"
                      initial={{ opacity: 0, x: 20 }}
                      animate={{ opacity: 1, x: 0 }}
                      exit={{ opacity: 0, x: -20 }}
                      transition={{ duration: 0.2, ease: easeDefault }}
                  >
                    <h1 className="text-h1 text-[#0F172A] mb-2">Set Up Two-Factor Authentication</h1>
                    <p className="text-body-lg text-[#64748B] mb-6">
                      Required before you can access Baseline. Open{' '}
                      <span className="font-semibold text-[#1E293B]">Microsoft Authenticator</span>{' '}
                      (or any TOTP app) and scan the QR code below, or enter the setup key manually.
                    </p>

                    {mfaQrUri && (
                        <div className="mb-6 flex justify-center">
                          <MfaQrCode uri={mfaQrUri} />
                        </div>
                    )}

                    <div className="mb-6 p-4 bg-[#F8FAFC] border border-[#E2E8F0] rounded-xl">
                      <p className="text-caption text-[#94A3B8] mb-1">Setup key</p>
                      <div className="flex items-center justify-between gap-3">
                        <span className="text-sm text-[#1E293B] break-all">{mfaSecret}</span>
                        <button type="button" onClick={handleCopySecret}
                                className="flex-shrink-0 text-xs font-medium text-accent hover:underline">
                          {secretCopied ? 'Copied!' : 'Copy'}
                        </button>
                      </div>
                    </div>

                    <form onSubmit={handleVerifyMfaSetupSubmit}>
                      {error && (
                          <div className="mb-4 p-3 bg-[#FEF2F2] border border-[#FECACA] rounded-lg text-sm text-[#B91C1C]">
                            {error}
                          </div>
                      )}

                      <p className="text-body-sm text-[#64748B] mb-3 text-center">Enter the 6-digit code from your app</p>
                      <TOTPInput value={setupTotp} onChange={setSetupTotp} error={setupTotpError} />

                      <Button type="submit" disabled={loading || setupTotp.some((d) => !d)}
                              className="w-full h-12 text-base font-semibold flex items-center justify-center mt-6 disabled:opacity-60 disabled:cursor-not-allowed" variant="default">
                        {loading ? (
                            <span className="w-5 h-5 border-2 border-white/30 border-t-white rounded-full animate-spin-slow" />
                        ) : (
                            'Verify & Continue'
                        )}
                      </Button>
                    </form>
                  </motion.div>
              )}

            </AnimatePresence>
          </div>
        </motion.div>

        {/* RIGHT PANEL: navy brand panel, hidden on small screens */}
        <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ duration: 0.6, delay: 0.2, ease: easeOutExpo }}
            className="hidden md:flex w-[45%] relative overflow-hidden flex-col justify-end bg-[#0F172A] px-10 lg:px-16 pb-16"
            aria-hidden={false}
        >
          {/* Decorative rings taken from the symbol (flat, no shadows) */}
          <svg
              className="absolute -top-[18%] -right-[30%] w-[115%] max-w-[760px] pointer-events-none"
              viewBox="0 0 64 64"
              aria-hidden="true"
          >
            <circle cx="32" cy="32" r="22" fill="none" stroke="#14B8A6" strokeOpacity="0.06" strokeWidth="9" />
            <path d="M32 10 A22 22 0 1 1 10.4 36.2" fill="none" stroke="#14B8A6" strokeOpacity="0.1" strokeWidth="9" strokeLinecap="round" />
            <circle cx="32" cy="32" r="7" fill="#FFFFFF" fillOpacity="0.06" />
          </svg>

          <div className="relative z-10 max-w-[420px]">
            <img src="/brand/symbol-dark.svg" alt="" className="w-14 h-14 mb-6" />
            <h2 className="text-[32px] leading-tight font-bold text-white mb-6">
              Server health checks
            </h2>
            <ul className="flex flex-col gap-3">
              {[
                { icon: Activity, text: 'Real time infrastructure monitoring' },
                { icon: FileCode2, text: 'Automated diagnostic scripting' },
                { icon: Users, text: 'Multi tenant client management' },
              ].map((item, i) => (
                  <motion.li
                      key={item.text}
                      initial={{ opacity: 0, y: 12 }}
                      animate={{ opacity: 1, y: 0 }}
                      transition={{ duration: 0.4, delay: 0.5 + i * 0.1, ease: easeOutExpo }}
                      className="flex items-center gap-3"
                  >
                    <item.icon size={18} className="text-[#14B8A6]" aria-hidden="true" />
                    <span className="text-body text-[#E2E8F0]">{item.text}</span>
                  </motion.li>
              ))}
            </ul>
          </div>
        </motion.div>

        <style>{`
        @keyframes shake {
          0%, 100% { transform: translateX(0); }
          10% { transform: translateX(-8px); }
          30% { transform: translateX(8px); }
          50% { transform: translateX(-6px); }
          70% { transform: translateX(6px); }
          90% { transform: translateX(-2px); }
        }
      `}</style>
      </div>
  )
}

export default Login