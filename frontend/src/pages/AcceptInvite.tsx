import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { apiFetch } from '@/utils/api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useBranding } from '@/contexts/BrandingContext'

export default function AcceptInvite() {
  const brand = useBranding()
  const [params] = useSearchParams()
  const token = params.get('token') || ''
  const [name, setName] = useState('')
  const [password, setPassword] = useState('')
  const [message, setMessage] = useState('')
  const [done, setDone] = useState(false)
  const [saving, setSaving] = useState(false)

  const submit = async () => {
    setSaving(true)
    setMessage('')
    try {
      await apiFetch('/api/v1/auth/invites/accept', {
        method: 'POST',
        body: JSON.stringify({ token, password, full_name: name }),
      })
      setDone(true)
    } catch (error: any) {
      setMessage(error?.message || 'The invite could not be accepted.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <main className="min-h-screen bg-background flex items-center justify-center p-6">
      <section className="w-full max-w-md">
        <h1 className="text-[28px] font-semibold tracking-tight text-foreground text-balance">{brand.product_name}</h1>
        <p className="mt-2 text-sm text-foreground">Choose a password to join this workspace.</p>
        {done ? (
          <p className="mt-6 text-sm">Your account is ready. <Link className="underline" to="/login">Sign in</Link></p>
        ) : (
          <form className="mt-6 space-y-4" onSubmit={(event) => { event.preventDefault(); submit() }}>
            <label className="block text-sm font-medium" htmlFor="invite-name">Name</label>
            <Input id="invite-name" value={name} onChange={(event) => setName(event.target.value)} />
            <label className="block text-sm font-medium" htmlFor="invite-password">Password</label>
            <Input id="invite-password" type="password" value={password} onChange={(event) => setPassword(event.target.value)} />
            {message && <p className="text-sm text-[#991B1B]">{message}</p>}
            <Button type="submit" disabled={saving || token.length < 20}>Accept invite</Button>
          </form>
        )}
      </section>
    </main>
  )
}
