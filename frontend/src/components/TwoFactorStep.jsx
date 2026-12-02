import { useState } from "react"
import { ArrowRight, ShieldCheck } from "lucide-react"
import Field from "./fx/Field"

// Second step of sign-in: 6-digit code from the authenticator app, or a one-time recovery code.
export default function TwoFactorStep({ onSubmit, onBack, loading, error }) {

  const [code, setCode] = useState("")
  const [recovery, setRecovery] = useState(false)

  const submit = (e) => { e.preventDefault(); if (code.trim()) onSubmit(code.trim()) }

  return (
    <>
      <h2 className="font-display text-3xl">Two-step verification</h2>
      <p className="mb-7 mt-1.5 flex items-start gap-2 text-[15px] text-[#4B5F55]">
        <ShieldCheck size={18} className="mt-0.5 shrink-0" />
        {recovery ? "Enter one of your saved recovery codes. Each one works only once." : "Open your authenticator app and enter the 6-digit code for AI Meeting Tracker."}
      </p>

      <form onSubmit={submit} className="space-y-5">
        <div>
          <label htmlFor="code" className="a-label">{recovery ? "Recovery code" : "6-digit code"}</label>
          <Field id="code" autoFocus autoComplete="one-time-code" inputMode={recovery ? "text" : "numeric"}
            maxLength={recovery ? 16 : 7} placeholder={recovery ? "xxxxx-xxxxx" : "123456"} value={code} onChange={(e) => setCode(e.target.value)} />
        </div>

        {error && <p role="alert" className="a-err">{error}</p>}

        <button type="submit" disabled={loading || !code.trim()} className="a-btn">
          {loading ? <><span className="a-spin" />Checking...</> : <>Verify and sign in <ArrowRight size={17} /></>}
        </button>
      </form>

      <p className="mt-7 flex items-center justify-between text-sm text-[#4B5F55]">
        <button type="button" className="a-link" onClick={() => { setRecovery(r => !r); setCode("") }}>
          {recovery ? "Use the authenticator app instead" : "Use a recovery code"}
        </button>
        <button type="button" className="a-link" onClick={onBack}>Back</button>
      </p>
    </>
  )
}
